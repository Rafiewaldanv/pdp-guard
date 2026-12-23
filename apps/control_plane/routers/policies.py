"""Policy berversi: shadow, promote, rollback."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from apps.control_plane.routers.common import (
    CreatePolicyRequest,
    _engine,
    _error,
    _jsonable,
    _principal,
    _require_db,
    _require_role,
)
from apps.gateway.inspection.base import DetectorError
from apps.gateway.inspection.re2_engine import Re2Detector
from packages.db.session import tenant_session
from packages.domain.policy import Policy

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.post("/policies", status_code=201)
async def create_policy(
    payload: CreatePolicyRequest, request: Request
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(principal, frozenset({"owner", "admin"}))):
        return err
    try:
        policy = Policy.model_validate(payload.policy)
        Re2Detector(custom_rules=policy.custom_rules)
    except DetectorError:
        return _error(
            422, "policy_invalid", "Custom rule tidak kompatibel RE2."
        )
    except Exception:
        return _error(422, "policy_invalid", "Policy tidak valid.")
    policy_id = uuid.uuid4()
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        row = (
            await session.execute(
                text(
                    "SELECT coalesce(max(version), 0) + 1 AS next_version "
                    "FROM policies WHERE policy_key = :key"
                ),
                {"key": policy.policy_id},
            )
        ).mappings().first()
        version = int(row["next_version"]) if row else 1
        await session.execute(
            text(
                "INSERT INTO policies (id, tenant_id, policy_key, version, "
                "mode, status, rules_json) VALUES (:id, :tenant_id, :key, "
                ":version, :mode, 'shadow', CAST(:rules AS jsonb))"
            ),
            {
                "id": str(policy_id),
                "tenant_id": principal.tenant_id,
                "key": policy.policy_id,
                "version": version,
                "mode": policy.mode,
                "rules": policy.model_dump_json(),
            },
        )
    return JSONResponse(
        status_code=201,
        content={"id": str(policy_id), "policy_key": policy.policy_id,
                 "version": version, "status": "shadow"},
    )


@router.get("/policies")
async def list_policies(request: Request) -> JSONResponse:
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
                    "SELECT id, policy_key, version, mode, status, "
                    "created_at FROM policies ORDER BY created_at DESC"
                )
            )
        ).mappings().all()
    return JSONResponse(
        content={"policies": [_jsonable(dict(r)) for r in rows]}
    )


@router.post("/policies/{policy_id}/promote")
async def promote_policy(policy_id: str, request: Request) -> JSONResponse:
    return await _set_policy_status(request, policy_id, "active")


@router.post("/policies/{policy_id}/rollback")
async def rollback_policy(policy_id: str, request: Request) -> JSONResponse:
    """Aktifkan kembali versi ini sebagai rollback instan."""
    return await _set_policy_status(request, policy_id, "active")


async def _set_policy_status(
    request: Request, policy_id: str, status: str
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(principal, frozenset({"owner", "admin"}))):
        return err
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        row = (
            await session.execute(
                text("SELECT policy_key FROM policies WHERE id = :id"),
                {"id": policy_id},
            )
        ).mappings().first()
        if row is None:
            request.app.state.alerts.record(
                "bola_probe", tenant_id=principal.tenant_id
            )
            return _error(404, "not_found", "Policy tidak ditemukan.")
        await session.execute(
            text(
                "UPDATE policies SET status = 'retired' "
                "WHERE policy_key = :key AND status = 'active'"
            ),
            {"key": row["policy_key"]},
        )
        await session.execute(
            text(
                "UPDATE policies SET status = :status, "
                "approved_by = :approved_by WHERE id = :id"
            ),
            {
                "status": status,
                "approved_by": principal.user_id,
                "id": policy_id,
            },
        )
    return JSONResponse(content={"id": policy_id, "status": status})
