"""Auth control plane: Argon2id, JWT EdDSA, refresh revocable, MFA TOTP."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ACCESS_TOKEN_MINUTES = 15
REFRESH_TOKEN_DAYS = 7
ROLES = ("owner", "admin", "auditor_ppdp", "developer")
PRIVILEGED_ROLES = frozenset({"owner", "admin", "auditor_ppdp"})

_hasher = PasswordHasher()  # Argon2id bawaan argon2-cffi


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def generate_jwt_keypair() -> tuple[str, str]:
    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return private_pem, public_pem


@dataclass
class JwtKeys:
    private_pem: str
    public_pem: str
    ephemeral: bool = False

    @classmethod
    def from_settings(cls, settings: Any) -> JwtKeys:
        if settings.jwt_private_key_pem and settings.jwt_public_key_pem:
            return cls(
                settings.jwt_private_key_pem.replace("\\n", "\n"),
                settings.jwt_public_key_pem.replace("\\n", "\n"),
            )
        private_pem, public_pem = generate_jwt_keypair()
        return cls(private_pem, public_pem, ephemeral=True)


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: str
    mfa: bool


def issue_access_token(keys: JwtKeys, principal: Principal) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": principal.user_id,
        "tenant_id": principal.tenant_id,
        "role": principal.role,
        "mfa": principal.mfa,
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_MINUTES),
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(payload, keys.private_pem, algorithm="EdDSA")


def decode_access_token(keys: JwtKeys, token: str) -> Principal:
    # Algorithm pinning: hanya EdDSA. alg none dan HS256 ditolak PyJWT.
    payload = jwt.decode(
        token,
        keys.public_pem,
        algorithms=["EdDSA"],
        options={"require": ["sub", "tenant_id", "role", "exp", "iat"]},
    )
    return Principal(
        user_id=str(payload["sub"]),
        tenant_id=str(payload["tenant_id"]),
        role=str(payload["role"]),
        mfa=bool(payload.get("mfa", False)),
    )


def generate_refresh_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(48)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(
        name=email, issuer_name="PDP-Guard"
    )


def verify_totp(secret: str, code: str) -> bool:
    return bool(pyotp.TOTP(secret).verify(code, valid_window=1))
