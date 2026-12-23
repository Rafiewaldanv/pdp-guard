"""Pipeline bersama gateway: auth, policy, rate limit, egress, audit.

Auth dari tabel api_keys PostgreSQL bila DATABASE_URL terpasang. Bila tidak,
fallback demo satu tenant dari hash environment, terdokumentasi di README.
Policy dari versi aktif database bila ada, selain itu policy YAML operator.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse

from apps.gateway.audit_emit import AuditBackpressure
from apps.gateway.egress.ssrf_guard import (
    DEFAULT_ALLOWLIST,
    PinnedTarget,
    SsrfBlocked,
    resolve_and_validate_upstream,
)
from apps.gateway.egress.upstream_client import (
    UpstreamError,
    UpstreamTimeouts,
    decode_body,
    pinned_request,
    pinned_stream,
)
from apps.gateway.egress.zdr_registry import PROVIDERS
from apps.gateway.inspection.base import Detector
from apps.gateway.inspection.re2_engine import Re2Detector
from apps.gateway.redis_services import RedisUnavailable
from packages.crypto.envelope import decrypt_value, unpack_envelope
from packages.crypto.hmac_keys import extract_prefix, verify_api_key
from packages.domain.policy import Policy


class GatewayError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class UpstreamTarget:
    base_url: str
    api_key: str
    provider_id: str
    zdr_verified: bool


@dataclass
class AuthContext:
    tenant_id: str
    key_prefix: str
    key_id: str | None
    rpm_limit: int
    daily_token_cap: int
    policy: Policy
    detector: Detector
    upstream: UpstreamTarget
    pinned_target: PinnedTarget | None = None


@dataclass
class RequestAudit:
    request: Request
    started: float
    tenant_id: str = ""
    key_prefix: str = ""
    key_id: str | None = None
    policy_id: str = "unavailable"
    provider: str = ""
    zdr_flag: bool = False
    counts: Counter[str] = field(default_factory=Counter)

    @property
    def request_id(self) -> str:
        return str(self.request.scope.get("state", {}).get("request_id", "unknown"))

    def emit(self, action: str, status: int) -> None:
        settings = self.request.app.state.settings
        try:
            self.request.app.state.audit.emit(
                tenant_id=self.tenant_id or settings.tenant_id,
                request_id=self.request_id,
                key_prefix=self.key_prefix,
                key_id=self.key_id,
                policy_id=self.policy_id,
                action=action,
                provider=self.provider or settings.provider_id,
                zdr_flag=self.zdr_flag,
                entity_counts=self.counts,
                latency_ms=int((time.perf_counter() - self.started) * 1000),
                status_code=status,
                persist=bool(self.tenant_id),
            )
        except AuditBackpressure:
            # Record sudah masuk rantai memori. Antrean penuh ditangani
            # backpressure sebelum upstream pada request berikutnya.
            self.request.app.state.alerts.record(
                "audit_persist_error",
                tenant_id=self.tenant_id,
                request_id=self.request_id,
            )


def error_response(
    status: int, code: str, message: str, request_id: str,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id,
    }
    if extra:
        error.update(extra)
    return JSONResponse(status_code=status, content={"error": error})


def kek_bytes(settings: Any) -> bytes:
    ring = settings.kek_keyring_bytes()
    return ring.get(settings.kek_current_id, b"")


def kek_keyring(settings: Any) -> dict[str, bytes]:
    return settings.kek_keyring_bytes()


def shadow_warning_headers(auth: AuthContext) -> dict[str, str]:
    if auth.policy.mode != "shadow":
        return {}
    warning = "shadow mode: PII diteruskan apa adanya untuk observasi"
    if not auth.upstream.zdr_verified:
        warning += "; upstream belum terverifikasi ZDR"
    return {"x-pdp-shadow-warning": warning}


def _detector_for_policy(request: Request, policy: Policy) -> Detector:
    cache: dict[str, Detector] = request.app.state.detector_cache
    key = hashlib.sha256(
        policy.model_dump_json().encode("utf-8")
    ).hexdigest()
    if key not in cache:
        cache[key] = Re2Detector(custom_rules=policy.custom_rules)
    return cache[key]


async def resolve_auth(request: Request) -> AuthContext:
    state = request.app.state
    settings = state.settings
    audit: RequestAudit = request.scope["state"]["audit_ctx"]
    if getattr(state, "policy", None) is None or getattr(
        state, "detector", None
    ) is None:
        raise GatewayError(503, "gateway_not_ready", "Gateway belum siap.")
    if not settings.auth_configured:
        raise GatewayError(503, "gateway_not_ready", "Gateway belum siap.")
    try:
        state.audit.check_capacity()
    except AuditBackpressure as exc:
        raise GatewayError(
            503, "audit_backpressure",
            "Antrean audit penuh. Request ditolak demi keamanan.",
        ) from exc

    header = request.headers.get("authorization", "")
    presented = header.removeprefix("Bearer ").strip() if header.startswith(
        "Bearer "
    ) else ""
    key_prefix = extract_prefix(presented) or ""
    audit.key_prefix = key_prefix
    if not presented or not key_prefix:
        state.alerts.record("auth_failed", request_id=audit.request_id)
        raise GatewayError(401, "unauthorized", "API key tidak valid.")

    if settings.database_url and state.db_engine is not None:
        return await _resolve_auth_db(request, presented, key_prefix)
    return _resolve_auth_env(request, presented, key_prefix)


def _resolve_auth_env(
    request: Request, presented: str, key_prefix: str
) -> AuthContext:
    state = request.app.state
    settings = state.settings
    audit: RequestAudit = request.scope["state"]["audit_ctx"]
    if (
        settings.api_key_prefix and key_prefix != settings.api_key_prefix
    ) or not verify_api_key(
        presented, settings.api_key_pepper, settings.api_key_hash
    ):
        state.alerts.record("auth_failed", request_id=audit.request_id)
        raise GatewayError(401, "unauthorized", "API key tidak valid.")
    audit.tenant_id = settings.tenant_id
    audit.policy_id = state.policy.policy_id
    audit.provider = settings.provider_id
    audit.zdr_flag = settings.upstream_zdr_verified
    return AuthContext(
        tenant_id=settings.tenant_id,
        key_prefix=key_prefix,
        key_id=None,
        rpm_limit=settings.rate_limit_rpm,
        daily_token_cap=settings.daily_token_cap,
        policy=state.policy,
        detector=state.detector,
        upstream=UpstreamTarget(
            base_url=settings.upstream_base_url,
            api_key=settings.upstream_api_key,
            provider_id=settings.provider_id,
            zdr_verified=settings.upstream_zdr_verified,
        ),
    )


async def _resolve_auth_db(
    request: Request, presented: str, key_prefix: str
) -> AuthContext:
    from sqlalchemy import text

    from packages.db.session import plain_session, tenant_session

    state = request.app.state
    settings = state.settings
    audit: RequestAudit = request.scope["state"]["audit_ctx"]
    try:
        async with plain_session(state.db_engine) as session:
            row = (
                await session.execute(
                    text("SELECT * FROM pdp_lookup_api_key(:prefix)"),
                    {"prefix": key_prefix},
                )
            ).mappings().first()
    except Exception as exc:
        raise GatewayError(
            503, "auth_unavailable", "Layanan auth tidak tersedia."
        ) from exc
    if (
        row is None
        or row["revoked_at"] is not None
        or not verify_api_key(presented, settings.api_key_pepper, row["key_hash"])
    ):
        state.alerts.record("auth_failed", request_id=audit.request_id)
        raise GatewayError(401, "unauthorized", "API key tidak valid.")

    tenant_id = str(row["tenant_id"])
    audit.tenant_id = tenant_id
    audit.key_id = str(row["key_id"])
    policy = state.policy
    upstream = UpstreamTarget(
        base_url=settings.upstream_base_url,
        api_key=settings.upstream_api_key,
        provider_id=settings.provider_id,
        zdr_verified=settings.upstream_zdr_verified,
    )
    try:
        async with tenant_session(
            state.db_engine, uuid.UUID(tenant_id)
        ) as session:
            if row["policy_id"] is not None:
                policy_row = (
                    await session.execute(
                        text(
                            "SELECT rules_json FROM policies WHERE id = :id"
                        ),
                        {"id": str(row["policy_id"])},
                    )
                ).mappings().first()
            else:
                policy_row = (
                    await session.execute(
                        text(
                            "SELECT rules_json FROM policies "
                            "WHERE status = 'active' "
                            "ORDER BY version DESC LIMIT 1"
                        )
                    )
                ).mappings().first()
            if policy_row is not None:
                rules = policy_row["rules_json"]
                if isinstance(rules, str):
                    rules = json.loads(rules)
                policy = Policy.model_validate(rules)
            upstream_row = (
                await session.execute(
                    text(
                        "SELECT id, provider, base_url_allowlisted, "
                        "api_key_enc, dek_enc, zdr_verified "
                        "FROM upstream_configs "
                        "WHERE provider = :provider "
                        "ORDER BY created_at DESC LIMIT 1"
                    ),
                    {"provider": settings.provider_id},
                )
            ).mappings().first()
            if upstream_row is not None:
                api_key = ""
                if upstream_row["api_key_enc"] and upstream_row["dek_enc"]:
                    ring = kek_keyring(settings)
                    if not ring:
                        raise GatewayError(
                            503, "upstream_key_unavailable",
                            "Kunci upstream tidak dapat dibuka.",
                        )
                    packed = json.loads(bytes(upstream_row["api_key_enc"]))
                    packed["dek_encrypted"] = base64.b64encode(
                        bytes(upstream_row["dek_enc"])).decode()
                    envelope = unpack_envelope(packed)
                    api_key = decrypt_value(
                        envelope, ring, tenant_id=tenant_id,
                        context=(
                            "upstream_configs.api_key_enc:"
                            f"{upstream_row['id']}"),
                    ).decode("utf-8")
                upstream = UpstreamTarget(
                    base_url=upstream_row["base_url_allowlisted"],
                    api_key=api_key,
                    provider_id=upstream_row["provider"],
                    zdr_verified=bool(upstream_row["zdr_verified"]),
                )
    except GatewayError:
        raise
    except Exception as exc:
        raise GatewayError(
            503, "policy_unavailable", "Policy tenant tidak tersedia."
        ) from exc

    audit.policy_id = policy.policy_id
    audit.provider = upstream.provider_id
    audit.zdr_flag = upstream.zdr_verified
    return AuthContext(
        tenant_id=tenant_id,
        key_prefix=key_prefix,
        key_id=str(row["key_id"]),
        rpm_limit=int(row["rpm_limit"]),
        daily_token_cap=int(row["daily_token_cap"]),
        policy=policy,
        detector=_detector_for_policy(request, policy),
        upstream=upstream,
    )


async def enforce_rate_limits(
    request: Request, auth: AuthContext, estimated_tokens: int
) -> None:
    state = request.app.state
    audit: RequestAudit = request.scope["state"]["audit_ctx"]
    limiter = getattr(state, "redis_limiter", None)
    if limiter is not None:
        try:
            allowed = await limiter.allow_request(
                auth.tenant_id, auth.key_prefix, auth.rpm_limit
            )
            if allowed:
                allowed = await limiter.consume_daily_tokens(
                    auth.tenant_id, auth.key_prefix, estimated_tokens,
                    auth.daily_token_cap,
                )
        except RedisUnavailable as exc:
            raise GatewayError(
                503, "rate_limit_unavailable",
                "Rate limiter tidak tersedia. Request ditolak.",
            ) from exc
        if not allowed:
            state.alerts.record(
                "rate_limited", tenant_id=auth.tenant_id,
                request_id=audit.request_id,
            )
            raise GatewayError(
                429, "rate_limited", "Batas request terlampaui."
            )
        return
    # Tanpa Redis: token bucket memori satu instance, terdokumentasi.
    limit = auth.rpm_limit
    if limit > 0:
        now = time.monotonic()
        buckets: dict[str, list[float]] = state.rate_buckets
        bucket_key = f"{auth.tenant_id}:{auth.key_prefix}"
        hits = [t for t in buckets.get(bucket_key, []) if now - t < 60.0]
        if len(hits) >= limit:
            buckets[bucket_key] = hits
            state.alerts.record(
                "rate_limited", tenant_id=auth.tenant_id,
                request_id=audit.request_id,
            )
            raise GatewayError(
                429, "rate_limited", "Batas request per menit terlampaui."
            )
        hits.append(now)
        buckets[bucket_key] = hits


async def check_provider_and_ssrf(
    request: Request, auth: AuthContext
) -> PinnedTarget:
    state = request.app.state
    settings = state.settings
    audit: RequestAudit = request.scope["state"]["audit_ctx"]
    provider = PROVIDERS.get(auth.upstream.provider_id)
    if provider is None or auth.upstream.provider_id not in (
        auth.policy.allowed_providers
    ):
        raise GatewayError(
            503, "provider_not_allowed",
            "Provider upstream tidak diizinkan policy.",
        )
    if auth.policy.require_upstream_zdr and not auth.upstream.zdr_verified:
        raise GatewayError(
            503, "zdr_not_verified",
            "Zero Data Retention upstream belum terverifikasi.",
        )
    allowlist = set(DEFAULT_ALLOWLIST) | set(settings.upstream_allowlist_extra)
    try:
        target = await resolve_and_validate_upstream(
            auth.upstream.base_url,
            allowlist,
            resolver=state.resolver,
            allow_http=settings.allow_http_upstream,
            allow_loopback_demo=settings.allow_loopback_upstream_demo,
        )
        auth.pinned_target = target
        return target
    except SsrfBlocked as exc:
        state.alerts.record(
            "egress_blocked", tenant_id=auth.tenant_id,
            request_id=audit.request_id,
        )
        raise GatewayError(
            503, "upstream_blocked",
            "Tujuan upstream ditolak kebijakan egress.",
        ) from exc


def upstream_headers(
    request: Request, auth: AuthContext, *, anthropic: bool = False
) -> dict[str, str]:
    audit: RequestAudit = request.scope["state"]["audit_ctx"]
    headers = {
        "content-type": "application/json",
        "x-request-id": audit.request_id,
    }
    if auth.upstream.api_key:
        if anthropic:
            headers["x-api-key"] = auth.upstream.api_key
            headers["anthropic-version"] = "2023-06-01"
        else:
            headers["authorization"] = f"Bearer {auth.upstream.api_key}"
    return headers


async def vault_load(
    request: Request, auth: AuthContext
) -> dict[str, str]:
    """Muat peta token multi-turn bila vault wajib. Fail-closed."""
    state = request.app.state
    settings = state.settings
    if not settings.tokenize_vault_required:
        return {}
    vault = getattr(state, "token_vault", None)
    session_id = request.headers.get("x-pdp-session", "")
    if vault is None or not session_id:
        raise GatewayError(
            503, "tokenize_vault_unavailable",
            "Vault tokenisasi tidak tersedia. Request ditolak.",
        )
    try:
        return await vault.load(auth.tenant_id, session_id)
    except RedisUnavailable as exc:
        raise GatewayError(
            503, "tokenize_vault_unavailable",
            "Vault tokenisasi tidak tersedia. Request ditolak.",
        ) from exc


async def vault_store(
    request: Request, auth: AuthContext, token_map: dict[str, str]
) -> None:
    state = request.app.state
    settings = state.settings
    if not settings.tokenize_vault_required or not token_map:
        return
    vault = getattr(state, "token_vault", None)
    session_id = request.headers.get("x-pdp-session", "")
    if vault is None or not session_id:
        raise GatewayError(
            503, "tokenize_vault_unavailable",
            "Vault tokenisasi tidak tersedia. Request ditolak.",
        )
    try:
        existing = await vault.load(auth.tenant_id, session_id)
        existing.update(token_map)
        await vault.store(auth.tenant_id, session_id, existing)
    except RedisUnavailable as exc:
        raise GatewayError(
            503, "tokenize_vault_unavailable",
            "Vault tokenisasi tidak tersedia. Request ditolak.",
        ) from exc


def _timeouts(settings: Any) -> UpstreamTimeouts:
    return UpstreamTimeouts(
        connect=settings.upstream_connect_timeout,
        read=settings.upstream_read_timeout,
        write=settings.upstream_write_timeout,
        pool=settings.upstream_pool_timeout,
    )


@asynccontextmanager
async def upstream_stream_bytes(
    request: Request, auth: AuthContext, path: str,
    payload: dict[str, Any], *, anthropic: bool = False,
) -> AsyncIterator[tuple[int, AsyncIterator[bytes]]]:
    """Stream body upstream terdekode dengan batas total dan tanpa redirect.

    Jalur produksi koneksi ke IP terpin. Transport httpx hanya dipakai
    bila disuntikkan eksplisit saat pembuatan app (tes), dengan batas
    dan penolakan redirect yang sama.
    """
    state = request.app.state
    settings = state.settings
    max_bytes = settings.max_upstream_response_bytes
    headers = upstream_headers(request, auth, anthropic=anthropic)
    body = json.dumps(payload).encode("utf-8")
    if getattr(state, "upstream_injected", False):
        client: httpx.AsyncClient = state.upstream_client
        url = auth.upstream.base_url.rstrip("/") + path
        try:
            async with client.stream(
                "POST", url, content=body,
                headers={**headers, "accept-encoding": "identity"},
                follow_redirects=False,
            ) as upstream:
                encoding = upstream.headers.get("content-encoding", "")
                if encoding.strip().lower() not in ("", "identity"):
                    raise GatewayError(
                        502, "upstream_error",
                        "Encoding response upstream tidak diterima.")
                total = 0

                async def gen() -> AsyncIterator[bytes]:
                    nonlocal total
                    if upstream.is_stream_consumed:
                        if len(upstream.content) > max_bytes:
                            raise UpstreamError(
                                "response upstream melebihi batas ukuran")
                        yield upstream.content
                        return
                    async for chunk in upstream.aiter_raw():
                        total += len(chunk)
                        if total > max_bytes:
                            raise UpstreamError(
                                "response upstream melebihi batas ukuran")
                        yield chunk

                yield upstream.status_code, gen()
        except GatewayError:
            raise
        except (httpx.HTTPError, UpstreamError) as exc:
            raise GatewayError(
                502, "upstream_error",
                "Provider upstream tidak dapat dihubungi.") from exc
        return
    if auth.pinned_target is None:
        raise GatewayError(503, "upstream_blocked",
                           "Target upstream belum tervalidasi.")
    try:
        async with pinned_stream(
            auth.pinned_target, "POST", path, headers, body,
            _timeouts(settings), max_bytes,
        ) as (status, hdrs, chunks):
            encoding = hdrs.get("content-encoding", "")
            if encoding.strip().lower() not in ("", "identity"):
                raise GatewayError(
                    502, "upstream_error",
                    "Encoding response upstream tidak diterima.")
            yield status, chunks
    except GatewayError:
        raise
    except UpstreamError as exc:
        raise GatewayError(
            502, "upstream_error",
            "Provider upstream tidak dapat dihubungi.") from exc


async def post_upstream_json(
    request: Request, auth: AuthContext, path: str,
    payload: dict[str, Any], *, anthropic: bool = False,
) -> dict[str, Any]:
    state = request.app.state
    settings = state.settings
    max_bytes = settings.max_upstream_response_bytes
    headers = upstream_headers(request, auth, anthropic=anthropic)
    body = json.dumps(payload).encode("utf-8")
    try:
        if getattr(state, "upstream_injected", False):
            client: httpx.AsyncClient = state.upstream_client
            url = auth.upstream.base_url.rstrip("/") + path
            async with client.stream(
                "POST", url, content=body,
                headers={**headers, "accept-encoding": "identity"},
                follow_redirects=False,
            ) as upstream:
                status = upstream.status_code
                encoding = upstream.headers.get("content-encoding", "")
                raw_parts: list[bytes] = []
                total = 0
                if upstream.is_stream_consumed:
                    if len(upstream.content) > max_bytes:
                        raise UpstreamError(
                            "response upstream melebihi batas ukuran")
                    raw_parts.append(upstream.content)
                    raw = decode_body(
                        b"".join(raw_parts), encoding, max_bytes)
                    status = upstream.status_code
                    # lanjut ke pemeriksaan status di bawah
                    return await _finish_upstream_json(status, raw)
                async for chunk in upstream.aiter_raw():
                    total += len(chunk)
                    if total > max_bytes:
                        raise UpstreamError(
                            "response upstream melebihi batas ukuran")
                    raw_parts.append(chunk)
                raw = decode_body(b"".join(raw_parts), encoding, max_bytes)
        else:
            if auth.pinned_target is None:
                raise GatewayError(503, "upstream_blocked",
                                   "Target upstream belum tervalidasi.")
            response = await pinned_request(
                auth.pinned_target, "POST", path, headers, body,
                _timeouts(settings), max_bytes)
            status = response.status_code
            raw = response.body
    except GatewayError:
        raise
    except (httpx.HTTPError, UpstreamError) as exc:
        raise GatewayError(
            502, "upstream_error",
            "Provider upstream tidak dapat dihubungi.") from exc
    return await _finish_upstream_json(status, raw)


async def _finish_upstream_json(status: int, raw: bytes) -> dict[str, Any]:
    if 300 <= status < 400:
        raise GatewayError(
            502, "upstream_redirect_rejected",
            "Redirect upstream ditolak kebijakan egress.")
    if status != 200:
        raise GatewayError(
            502, "upstream_error",
            "Provider upstream mengembalikan kesalahan.")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise GatewayError(
            502, "upstream_error", "Response upstream tidak valid.") from exc
    if not isinstance(data, dict):
        raise GatewayError(
            502, "upstream_error", "Response upstream tidak valid.")
    return data


async def apply_ner_inspection(
    request: Request, payload: Any
) -> tuple[Any, Counter[str]]:
    """Jalankan plugin NER opsional pada semua string payload.

    Default mati. Bila aktif dan layanan gagal, DetectorError diteruskan
    agar pemanggil fail-closed. Temuan NER selalu diredaksi.
    """
    inspector = getattr(request.app.state, "ner_inspector", None)
    if inspector is None:
        return payload, Counter()
    counts: Counter[str] = Counter()

    async def walk(value: Any) -> Any:
        if isinstance(value, str):
            findings = await inspector.inspect(value)
            if not findings:
                return value
            pieces: list[str] = []
            cursor = 0
            for finding in sorted(findings, key=lambda f: f.start):
                if finding.start < cursor:
                    continue
                counts[finding.entity_type] += 1
                pieces.append(value[cursor:finding.start])
                pieces.append(f"[{finding.entity_type}]")
                cursor = finding.end
            pieces.append(value[cursor:])
            return "".join(pieces)
        if isinstance(value, list):
            return [await walk(item) for item in value]
        if isinstance(value, dict):
            return {key: await walk(item) for key, item in value.items()}
        return value

    return await walk(payload), counts
