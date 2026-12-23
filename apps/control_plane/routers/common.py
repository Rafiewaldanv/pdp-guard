"""Model request dan helper bersama sub-router control plane.

Semua endpoint selain register, login, dan refresh wajib JWT EdDSA.
Role privileged wajib MFA aktif sebelum memakai endpoint admin selain
setup MFA dan profil sendiri. Akses data selalu dalam konteks tenant
principal, diperkuat RLS di database.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt as pyjwt
from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from apps.control_plane.auth import (
    PRIVILEGED_ROLES,
    Principal,
    decode_access_token,
    generate_refresh_token,
    issue_access_token,
)
from apps.gateway.pipeline import kek_keyring
from packages.crypto.envelope import (
    decrypt_value,
    encrypt_value,
    pack_envelope,
    unpack_envelope,
)
from packages.db.session import tenant_session


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_name: str = Field(min_length=1, max_length=256)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)
    totp_code: str | None = Field(default=None, max_length=16)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(max_length=512)


class MfaVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=16)


class CreateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["owner", "admin", "auditor_ppdp", "developer"]


class CreateApiKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rpm_limit: int = Field(default=600, ge=0, le=1_000_000)
    daily_token_cap: int = Field(default=0, ge=0)
    policy_id: str | None = None
    scopes: list[str] = Field(default_factory=list, max_length=32)


class CreatePolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy: dict[str, Any]


class CreateUpstreamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(max_length=64)
    base_url: str = Field(max_length=512)
    api_key: str | None = Field(default=None, max_length=4096)
    zdr_verified: bool = False
    dpa_ref: str | None = Field(default=None, max_length=256)
    data_residency: str = Field(default="unknown", max_length=64)


class CreateIncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: Literal["low", "medium", "high", "critical"] = "high"
    summary_meta: dict[str, Any] = Field(default_factory=dict)


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["json", "csv", "pdf"] = "json"


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"error": {"code": code, "message": message}}
    )


def _engine(request: Request) -> Any:
    return getattr(request.app.state, "db_engine", None)


def _require_db(request: Request) -> JSONResponse | None:
    if _engine(request) is None:
        return _error(
            503, "control_plane_unavailable",
            "Control plane membutuhkan DATABASE_URL PostgreSQL.",
        )
    return None


def _principal(
    request: Request, *, allow_without_mfa: bool = False
) -> Principal | JSONResponse:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ").strip() if header.startswith(
        "Bearer "
    ) else ""
    if not token:
        return _error(401, "unauthorized", "Token tidak valid.")
    try:
        principal = decode_access_token(request.app.state.jwt_keys, token)
    except pyjwt.PyJWTError:
        return _error(401, "unauthorized", "Token tidak valid.")
    if (
        not allow_without_mfa
        and principal.role in PRIVILEGED_ROLES
        and not principal.mfa
    ):
        return _error(
            403, "mfa_required",
            "MFA wajib aktif untuk role ini sebelum memakai control plane.",
        )
    return principal


def _require_role(
    principal: Principal, roles: frozenset[str]
) -> JSONResponse | None:
    if principal.role not in roles:
        return _error(403, "forbidden", "Role tidak diizinkan.")
    return None


async def _issue_tokens(
    request: Request, principal: Principal
) -> dict[str, Any]:
    refresh_token, refresh_hash = generate_refresh_token()
    expires = datetime.now(UTC) + timedelta(days=7)
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        await session.execute(
            text(
                "INSERT INTO refresh_tokens (id, tenant_id, user_id, "
                "token_hash, expires_at) VALUES (:id, :tenant_id, :user_id, "
                ":token_hash, :expires_at)"
            ),
            {
                "id": str(uuid.uuid4()),
                "tenant_id": principal.tenant_id,
                "user_id": principal.user_id,
                "token_hash": refresh_hash,
                "expires_at": expires,
            },
        )
    return {
        "access_token": issue_access_token(
            request.app.state.jwt_keys, principal
        ),
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": 900,
        "mfa_enabled": principal.mfa,
        "role": principal.role,
        "tenant_id": principal.tenant_id,
    }


def _encrypt_secret(
    request: Request, plaintext: bytes, *, tenant_id: str, context: str
) -> bytes | None:
    settings = request.app.state.settings
    ring = kek_keyring(settings)
    current = ring.get(settings.kek_current_id)
    if current is None:
        return None
    envelope = encrypt_value(
        plaintext, current, tenant_id=tenant_id, context=context,
        key_id=settings.kek_current_id)
    return json.dumps(pack_envelope(envelope)).encode()


def _decrypt_secret(
    request: Request, packed_bytes: Any, *, tenant_id: str, context: str
) -> bytes | None:
    ring = kek_keyring(request.app.state.settings)
    if not ring or not packed_bytes:
        return None
    try:
        envelope = unpack_envelope(json.loads(bytes(packed_bytes)))
        return decrypt_value(
            envelope, ring, tenant_id=tenant_id, context=context)
    except Exception:
        return None


def _decrypt_mfa_secret(
    request: Request, packed_bytes: Any, *, tenant_id: str, user_id: str
) -> str | None:
    raw = _decrypt_secret(
        request, packed_bytes, tenant_id=tenant_id,
        context=f"users.mfa_secret_enc:{user_id}")
    return raw.decode() if raw else None


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, (uuid.UUID, datetime)):
        return value.isoformat() if isinstance(value, datetime) else str(value)
    return value


async def _upstream_rows(
    request: Request, tenant_id: str
) -> list[dict[str, Any]]:
    async with tenant_session(
        _engine(request), uuid.UUID(tenant_id)
    ) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, provider, base_url_allowlisted, "
                    "zdr_verified, dpa_ref, data_residency, created_at "
                    "FROM upstream_configs ORDER BY created_at DESC"
                )
            )
        ).mappings().all()
    return [_jsonable(dict(r)) for r in rows]


async def _audit_summary(
    request: Request, tenant_id: str
) -> dict[str, Any]:
    async with tenant_session(
        _engine(request), uuid.UUID(tenant_id)
    ) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT action, count(*) AS total FROM audit_events "
                    "GROUP BY action"
                )
            )
        ).mappings().all()
    return {str(r["action"]): int(r["total"]) for r in rows}
