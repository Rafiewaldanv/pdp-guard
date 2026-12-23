"""API key gateway: buat, daftar, revoke."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from apps.control_plane.routers.common import (
    CreateApiKeyRequest,
    _engine,
    _error,
    _jsonable,
    _principal,
    _require_db,
    _require_role,
)
from packages.crypto.hmac_keys import generate_api_key
from packages.db.session import tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.post("/api-keys", status_code=201)
async def create_api_key(
    payload: CreateApiKeyRequest, request: Request
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "developer"})
    )):
        return err
    pepper = request.app.state.settings.api_key_pepper
    if not pepper:
        return _error(503, "pepper_unavailable", "Pepper API key belum ada.")
    if payload.policy_id:
        async with tenant_session(
            _engine(request), uuid.UUID(principal.tenant_id)
        ) as session:
            found = (
                await session.execute(
                    text("SELECT id FROM policies WHERE id = :id"),
                    {"id": payload.policy_id},
                )
            ).first()
        if found is None:
            return _error(404, "not_found", "Policy tidak ditemukan.")
    generated = generate_api_key(pepper)
    key_id = uuid.uuid4()
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        await session.execute(
            text(
                "INSERT INTO api_keys (id, tenant_id, key_prefix, key_hash, "
                "policy_id, scopes, rpm_limit, daily_token_cap) VALUES "
                "(:id, :tenant_id, :key_prefix, :key_hash, :policy_id, "
                "CAST(:scopes AS jsonb), :rpm_limit, :daily_token_cap)"
            ),
            {
                "id": str(key_id),
                "tenant_id": principal.tenant_id,
                "key_prefix": generated.key_prefix,
                "key_hash": generated.key_hash,
                "policy_id": payload.policy_id,
                "scopes": json.dumps(payload.scopes),
                "rpm_limit": payload.rpm_limit,
                "daily_token_cap": payload.daily_token_cap,
            },
        )
    return JSONResponse(
        status_code=201,
        content={
            "id": str(key_id),
            "key_prefix": generated.key_prefix,
            "api_key": generated.full_key,
            "notice": "API key hanya ditampilkan sekali ini.",
        },
    )


@router.get("/api-keys")
async def list_api_keys(request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, key_prefix, policy_id, scopes, rpm_limit, "
                    "daily_token_cap, revoked_at, created_at FROM api_keys "
                    "ORDER BY created_at DESC"
                )
            )
        ).mappings().all()
    return JSONResponse(
        content={"api_keys": [_jsonable(dict(r)) for r in rows]}
    )


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(key_id: str, request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "developer"})
    )):
        return err
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        result = await session.execute(
            text(
                "UPDATE api_keys SET revoked_at = now() "
                "WHERE id = :id AND revoked_at IS NULL"
            ),
            {"id": key_id},
        )
    if getattr(result, 'rowcount', 0) == 0:
        request.app.state.alerts.record(
            "bola_probe", tenant_id=principal.tenant_id
        )
        return _error(404, "not_found", "API key tidak ditemukan.")
    return JSONResponse(content={"status": "revoked"})
