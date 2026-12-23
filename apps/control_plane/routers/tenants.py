"""Pengguna dalam tenant control plane."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from apps.control_plane.auth import (
    hash_password,
)
from apps.control_plane.routers.common import (
    CreateUserRequest,
    _engine,
    _error,
    _jsonable,
    _principal,
    _require_db,
    _require_role,
)
from packages.db.session import tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.post("/users", status_code=201)
async def create_user(
    payload: CreateUserRequest, request: Request
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(principal, frozenset({"owner", "admin"}))):
        return err
    user_id = uuid.uuid4()
    try:
        async with tenant_session(
            _engine(request), uuid.UUID(principal.tenant_id)
        ) as session:
            await session.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, password_hash, "
                    "role) VALUES (:id, :tenant_id, :email, :password_hash, "
                    ":role)"
                ),
                {
                    "id": str(user_id),
                    "tenant_id": principal.tenant_id,
                    "email": payload.email.lower(),
                    "password_hash": hash_password(payload.password),
                    "role": payload.role,
                },
            )
    except Exception:
        return _error(409, "create_user_failed", "User gagal dibuat.")
    return JSONResponse(
        status_code=201,
        content={"id": str(user_id), "email": payload.email.lower(),
                 "role": payload.role},
    )


@router.get("/users")
async def list_users(request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "auditor_ppdp"})
    )):
        return err
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, email, role, mfa_enabled, created_at "
                    "FROM users ORDER BY created_at"
                )
            )
        ).mappings().all()
    return JSONResponse(content={"users": [_jsonable(dict(r)) for r in rows]})
