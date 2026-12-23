"""Factory aplikasi PDP-Guard: gateway, control plane, dan dashboard."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from apps.control_plane import dashboard as dashboard_router
from apps.control_plane import routers as control_routers
from apps.control_plane.auth import JwtKeys
from apps.gateway.alerts import AlertManager
from apps.gateway.audit_emit import AuditChain
from apps.gateway.config import Settings
from apps.gateway.egress.ssrf_guard import Resolver, default_resolver
from apps.gateway.egress.upstream_client import build_upstream_client
from apps.gateway.inspection.base import Detector, DetectorError
from apps.gateway.inspection.re2_engine import Re2Detector
from apps.gateway.middleware.security import SecurityMiddleware
from apps.gateway.pipeline import kek_keyring
from apps.gateway.plugins import NerHttpInspector, OcrInspector
from apps.gateway.redis_services import (
    RedisRateLimiter,
    TokenVault,
    build_redis_client,
)
from apps.gateway.routers import chat, embeddings, health, messages
from packages.domain.policy import Policy, PolicyLoadError, load_policy


def _configure_logging() -> None:
    logger = logging.getLogger("pdp_guard.audit")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def _generic_error(request: Request, status: int, code: str,
                   message: str,
                   headers: dict[str, str] | None = None) -> JSONResponse:
    request_id = str(request.scope.get("state", {}).get("request_id", "unknown"))
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message,
                           "request_id": request_id}},
        headers=headers,
    )


def create_app(
    settings: Settings | None = None,
    detector: Detector | None = None,
    upstream_client: httpx.AsyncClient | None = None,
    resolver: Resolver | None = None,
    policy: Policy | None = None,
    db_engine: Any = None,
    redis_client: Any = None,
) -> FastAPI:
    _configure_logging()
    explicit = settings is not None or "PDP_ENV" in os.environ
    settings = settings or Settings.from_env()
    if explicit:
        # Fail-fast: konfigurasi produksi berbahaya menolak start.
        # Import modul tanpa environment operator tidak divalidasi agar
        # tooling dapat mengimpor factory; deployment wajib PDP_ENV.
        settings.validate_production()
    production = settings.is_production
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await app.state.audit.start_worker()
        try:
            yield
        finally:
            await app.state.audit.stop_worker()
            if app.state.db_engine is not None:
                await app.state.db_engine.dispose()

    app = FastAPI(
        title="PDP-Guard Gateway",
        docs_url="/docs" if settings.docs_enabled and not production else None,
        redoc_url=None,
        openapi_url=(
            "/openapi.json" if settings.docs_enabled and not production
            else None),
        lifespan=lifespan,
    )

    # Policy dan detector gagal dimuat berarti gateway tidak siap dan
    # semua request ditolak 503 (fail-closed), bukan diteruskan mentah.
    loaded_policy: Policy | None = policy
    loaded_detector: Detector | None = detector
    if loaded_policy is None:
        try:
            loaded_policy = load_policy(settings.policy_path)
        except PolicyLoadError:
            loaded_policy = None
    if loaded_detector is None and loaded_policy is not None:
        try:
            loaded_detector = Re2Detector(custom_rules=loaded_policy.custom_rules)
        except DetectorError:
            loaded_detector = None
            loaded_policy = None

    app.state.settings = settings
    app.state.policy = loaded_policy
    app.state.detector = loaded_detector
    app.state.upstream_injected = upstream_client is not None
    app.state.upstream_client = upstream_client or build_upstream_client()
    app.state.resolver = resolver or default_resolver
    engine = db_engine
    if engine is None and settings.database_url:
        from packages.db.session import build_engine

        engine = build_engine(settings.database_url)
    app.state.db_engine = engine
    app.state.audit = AuditChain(
        settings.audit_signing_key,
        engine=engine,
        queue_max=settings.audit_queue_max,
        strict_backpressure=settings.audit_strict_backpressure,
    )
    rate_buckets: dict[str, list[float]] = {}
    app.state.rate_buckets = rate_buckets
    detector_cache: dict[str, Detector] = {}
    app.state.detector_cache = detector_cache
    app.state.jwt_keys = JwtKeys.from_settings(settings)
    app.state.alerts = AlertManager(
        settings.alert_webhook_url,
        webhook_secret=settings.alert_webhook_secret,
    )
    client_redis = redis_client
    if client_redis is None and settings.redis_url:
        client_redis = build_redis_client(
            settings.redis_url, timeout_seconds=settings.redis_timeout_seconds)
    app.state.redis_client = client_redis
    app.state.redis_limiter = (
        RedisRateLimiter(client_redis) if client_redis is not None else None
    )
    ring = kek_keyring(settings)
    app.state.token_vault = (
        TokenVault(client_redis, ring, current_key_id=settings.kek_current_id)
        if client_redis is not None and settings.kek_current_id in ring
        else None
    )
    app.state.ner_inspector = (
        NerHttpInspector(
            settings.ner_endpoint_url,
            timeout_seconds=settings.ner_timeout_seconds,
        )
        if settings.ner_endpoint_url
        else None
    )
    app.state.ocr_inspector = OcrInspector(enabled=settings.ocr_enabled)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["authorization", "content-type"],
        )
    app.add_middleware(
        SecurityMiddleware, max_request_bytes=settings.max_request_bytes
    )

    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(embeddings.router)
    app.include_router(messages.router)
    app.include_router(control_routers.router)
    app.include_router(dashboard_router.router)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Detail validasi bawaan dapat menggemakan input user. Jangan kirim.
        return _generic_error(request, 400, "invalid_request",
                              "Format request tidak valid.")

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return _generic_error(
            request, exc.status_code, "http_error",
            "Request tidak dapat diproses.",
            headers=dict(getattr(exc, "headers", None) or {}),
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        return _generic_error(request, 500, "internal_error",
                              "Terjadi kesalahan internal.")

    return app


app = create_app()

__all__ = ["app", "create_app"]
