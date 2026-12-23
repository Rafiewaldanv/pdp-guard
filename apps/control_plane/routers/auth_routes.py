"""Autentikasi control plane: register, login, refresh, MFA."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from apps.control_plane.auth import (
    Principal,
    hash_password,
    hash_refresh_token,
    new_totp_secret,
    totp_uri,
    verify_password,
    verify_totp,
)
from apps.control_plane.routers.common import (
    LoginRequest,
    MfaVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    _decrypt_mfa_secret,
    _encrypt_secret,
    _engine,
    _error,
    _issue_tokens,
    _principal,
    _require_db,
)
from packages.db.session import plain_session, tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.post("/auth/register", status_code=201)
async def register(
    payload: RegisterRequest, request: Request
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    if not request.app.state.settings.allow_registration:
        return _error(
            403, "registration_disabled",
            "Registrasi tenant baru dimatikan operator.",
        )
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    try:
        async with tenant_session(_engine(request), tenant_id) as session:
            await session.execute(
                text(
                    "INSERT INTO tenants (id, name) VALUES (:id, :name)"
                ),
                {"id": str(tenant_id), "name": payload.tenant_name},
            )
            await session.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, password_hash, "
                    "role) VALUES (:id, :tenant_id, :email, :password_hash, "
                    "'owner')"
                ),
                {
                    "id": str(user_id),
                    "tenant_id": str(tenant_id),
                    "email": payload.email.lower(),
                    "password_hash": hash_password(payload.password),
                },
            )
    except Exception:
        return _error(409, "register_failed", "Registrasi gagal.")
    principal = Principal(str(user_id), str(tenant_id), "owner", False)
    tokens = await _issue_tokens(request, principal)
    return JSONResponse(status_code=201, content=tokens)


async def _auth_failure_count(request: Request, key: str) -> int:
    """Hitung kegagalan auth. Redis bila ada agar multi-replika konsisten."""
    redis_client = getattr(request.app.state, "redis_client", None)
    if redis_client is not None:
        try:
            value = await redis_client.get(f"pdp:authfail:{key}")
            return int(value or 0)
        except Exception:
            return 999  # Redis gagal: fail-closed untuk login
    failures = getattr(request.app.state, "login_failures", {})
    import time as _time
    now = _time.monotonic()
    return len([t for t in failures.get(key, []) if now - t < 300])


async def _record_auth_failure(request: Request, key: str) -> None:
    redis_client = getattr(request.app.state, "redis_client", None)
    if redis_client is not None:
        try:
            pipe = redis_client.pipeline()
            pipe.incr(f"pdp:authfail:{key}")
            pipe.expire(f"pdp:authfail:{key}", 300)
            await pipe.execute()
            return
        except Exception:
            return
    import time as _time
    failures = getattr(request.app.state, "login_failures", None)
    if failures is None:
        failures = {}
        request.app.state.login_failures = failures
    now = _time.monotonic()
    recent = [t for t in failures.get(key, []) if now - t < 300]
    recent.append(now)
    failures[key] = recent


async def _clear_auth_failures(request: Request, key: str) -> None:
    redis_client = getattr(request.app.state, "redis_client", None)
    if redis_client is not None:
        try:
            await redis_client.delete(f"pdp:authfail:{key}")
        except Exception:
            # Kegagalan membersihkan hitungan tidak membuka akses:
            # hitungan lama tetap berlaku sampai kedaluwarsa.
            return
        return
    failures = getattr(request.app.state, "login_failures", {})
    failures.pop(key, None)


@router.post("/auth/login")
async def login(payload: LoginRequest, request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    async with plain_session(_engine(request)) as session:
        row = (
            await session.execute(
                text("SELECT * FROM pdp_lookup_user_by_email(:email)"),
                {"email": payload.email.lower()},
            )
        ).mappings().first()
    limiter_key = payload.email.lower()
    if await _auth_failure_count(request, limiter_key) >= 10:
        return _error(
            429, "rate_limited",
            "Terlalu banyak percobaan masuk. Coba lagi nanti.",
        )
    if row is None or not verify_password(
        payload.password, row["password_hash"]
    ):
        await _record_auth_failure(request, limiter_key)
        request.app.state.alerts.record("auth_failed")
        return _error(401, "unauthorized", "Kredensial tidak valid.")
    mfa_enabled = bool(row["mfa_enabled"])
    if mfa_enabled:
        secret = _decrypt_mfa_secret(
            request, row["mfa_secret_enc"],
            tenant_id=str(row["tenant_id"]), user_id=str(row["user_id"]))
        if secret is None or not payload.totp_code or not verify_totp(
            secret, payload.totp_code
        ):
            # Kegagalan MFA ikut dihitung: brute force TOTP dibatasi sama.
            await _record_auth_failure(request, limiter_key)
            request.app.state.alerts.record("auth_failed")
            return _error(401, "mfa_invalid", "Kode MFA tidak valid.")
    await _clear_auth_failures(request, limiter_key)
    principal = Principal(
        str(row["user_id"]), str(row["tenant_id"]), str(row["role"]),
        mfa_enabled,
    )
    return JSONResponse(content=await _issue_tokens(request, principal))


@router.post("/auth/refresh")
async def refresh(payload: RefreshRequest, request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    token_hash = hash_refresh_token(payload.refresh_token)
    async with plain_session(_engine(request)) as session:
        row = (
            await session.execute(
                text("SELECT * FROM pdp_lookup_refresh_token(:hash)"),
                {"hash": token_hash},
            )
        ).mappings().first()
    if (
        row is None
        or row["revoked_at"] is not None
        or row["expires_at"] < datetime.now(UTC)
    ):
        return _error(401, "unauthorized", "Refresh token tidak valid.")
    tenant_id = str(row["tenant_id"])
    user_id = str(row["user_id"])
    async with tenant_session(
        _engine(request), uuid.UUID(tenant_id)
    ) as session:
        await session.execute(
            text(
                "UPDATE refresh_tokens SET revoked_at = now() WHERE id = :id"
            ),
            {"id": str(row["token_id"])},
        )
        user = (
            await session.execute(
                text("SELECT role, mfa_enabled FROM users WHERE id = :id"),
                {"id": user_id},
            )
        ).mappings().first()
    if user is None:
        return _error(401, "unauthorized", "Refresh token tidak valid.")
    principal = Principal(
        user_id, tenant_id, str(user["role"]), bool(user["mfa_enabled"])
    )
    return JSONResponse(content=await _issue_tokens(request, principal))


@router.post("/auth/logout")
async def logout(payload: RefreshRequest, request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    token_hash = hash_refresh_token(payload.refresh_token)
    async with plain_session(_engine(request)) as session:
        row = (
            await session.execute(
                text("SELECT * FROM pdp_lookup_refresh_token(:hash)"),
                {"hash": token_hash},
            )
        ).mappings().first()
    if row is not None:
        async with tenant_session(
            _engine(request), uuid.UUID(str(row["tenant_id"]))
        ) as session:
            await session.execute(
                text(
                    "UPDATE refresh_tokens SET revoked_at = now() "
                    "WHERE id = :id"
                ),
                {"id": str(row["token_id"])},
            )
    return JSONResponse(content={"status": "logged_out"})


@router.get("/auth/me")
async def me(request: Request) -> JSONResponse:
    principal = _principal(request, allow_without_mfa=True)
    if isinstance(principal, JSONResponse):
        return principal
    return JSONResponse(
        content={
            "user_id": principal.user_id,
            "tenant_id": principal.tenant_id,
            "role": principal.role,
            "mfa_enabled": principal.mfa,
        }
    )


@router.post("/auth/mfa/setup")
async def mfa_setup(request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request, allow_without_mfa=True)
    if isinstance(principal, JSONResponse):
        return principal
    secret = new_totp_secret()
    encrypted = _encrypt_secret(
        request, secret.encode(), tenant_id=principal.tenant_id,
        context=f"users.mfa_secret_enc:{principal.user_id}")
    if encrypted is None:
        return _error(
            503, "kek_unavailable",
            "PDP_KEK_BASE64 32 byte wajib untuk MFA.",
        )
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        user = (
            await session.execute(
                text("SELECT email FROM users WHERE id = :id"),
                {"id": principal.user_id},
            )
        ).mappings().first()
        await session.execute(
            text(
                "UPDATE users SET mfa_secret_enc = :secret WHERE id = :id"
            ),
            {"secret": encrypted, "id": principal.user_id},
        )
    email = str(user["email"]) if user else principal.user_id
    return JSONResponse(
        content={
            "secret": secret,
            "otpauth_uri": totp_uri(secret, email),
            "notice": "Simpan secret ini di authenticator, lalu verifikasi.",
        }
    )


@router.post("/auth/mfa/verify")
async def mfa_verify(
    payload: MfaVerifyRequest, request: Request
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request, allow_without_mfa=True)
    if isinstance(principal, JSONResponse):
        return principal
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        user = (
            await session.execute(
                text(
                    "SELECT mfa_secret_enc FROM users WHERE id = :id"
                ),
                {"id": principal.user_id},
            )
        ).mappings().first()
    limiter_key = f"mfa:{principal.user_id}"
    if await _auth_failure_count(request, limiter_key) >= 10:
        return _error(429, "rate_limited",
                      "Terlalu banyak percobaan MFA. Coba lagi nanti.")
    secret = _decrypt_mfa_secret(
        request, user["mfa_secret_enc"] if user else None,
        tenant_id=principal.tenant_id, user_id=principal.user_id)
    if secret is None or not verify_totp(secret, payload.code):
        await _record_auth_failure(request, limiter_key)
        return _error(401, "mfa_invalid", "Kode MFA tidak valid.")
    await _clear_auth_failures(request, limiter_key)
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        await session.execute(
            text("UPDATE users SET mfa_enabled = true WHERE id = :id"),
            {"id": principal.user_id},
        )
    updated = Principal(
        principal.user_id, principal.tenant_id, principal.role, True
    )
    return JSONResponse(content=await _issue_tokens(request, updated))
