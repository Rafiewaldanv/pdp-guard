"""Konfigurasi upstream BYOK dan ZDR."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from apps.control_plane.routers.common import (
    CreateUpstreamRequest,
    _engine,
    _error,
    _principal,
    _require_db,
    _require_role,
    _upstream_rows,
)
from apps.gateway.pipeline import kek_keyring
from packages.crypto.envelope import (
    encrypt_value,
    pack_envelope,
)
from packages.db.session import tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.post("/upstream-configs", status_code=201)
async def create_upstream(
    payload: CreateUpstreamRequest, request: Request
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(principal, frozenset({"owner", "admin"}))):
        return err
    from apps.gateway.egress.zdr_registry import PROVIDERS

    if payload.provider not in PROVIDERS:
        return _error(422, "provider_unknown", "Provider tidak dikenal.")
    if not payload.base_url.startswith("https://"):
        return _error(
            422, "upstream_invalid", "Base URL upstream wajib HTTPS."
        )
    config_id = uuid.uuid4()
    api_key_enc: bytes | None = None
    dek_enc: bytes | None = None
    if payload.api_key:
        settings = request.app.state.settings
        ring = kek_keyring(settings)
        current = ring.get(settings.kek_current_id)
        if current is None:
            return _error(
                503, "kek_unavailable",
                "KEK 32 byte wajib untuk BYOK.",
            )
        envelope = encrypt_value(
            payload.api_key.encode(), current,
            tenant_id=principal.tenant_id,
            context=f"upstream_configs.api_key_enc:{config_id}",
            key_id=settings.kek_current_id)
        packed = pack_envelope(envelope)
        dek_enc = envelope.dek_encrypted
        packed.pop("dek_encrypted")
        api_key_enc = json.dumps(packed).encode()
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        await session.execute(
            text(
                "INSERT INTO upstream_configs (id, tenant_id, provider, "
                "base_url_allowlisted, api_key_enc, dek_enc, zdr_verified, "
                "dpa_ref, data_residency) VALUES (:id, :tenant_id, "
                ":provider, :base_url, :api_key_enc, :dek_enc, "
                ":zdr_verified, :dpa_ref, :data_residency)"
            ),
            {
                "id": str(config_id),
                "tenant_id": principal.tenant_id,
                "provider": payload.provider,
                "base_url": payload.base_url,
                "api_key_enc": api_key_enc,
                "dek_enc": dek_enc,
                "zdr_verified": payload.zdr_verified,
                "dpa_ref": payload.dpa_ref,
                "data_residency": payload.data_residency,
            },
        )
    return JSONResponse(
        status_code=201,
        content={"id": str(config_id), "provider": payload.provider},
    )


@router.get("/upstream-configs")
async def list_upstreams(request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    rows = await _upstream_rows(request, principal.tenant_id)
    return JSONResponse(content={"upstream_configs": rows})
