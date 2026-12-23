"""API key klien: CSPRNG 256-bit, disimpan hanya sebagai HMAC-SHA256."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass

KEY_PREFIX_LABEL = "sk_pdp_live_"


@dataclass(frozen=True, slots=True)
class GeneratedApiKey:
    """Kunci mentah hanya ditampilkan sekali saat dibuat, jangan disimpan."""

    full_key: str
    key_prefix: str
    key_hash: str


def hash_api_key(full_key: str, pepper: bytes) -> str:
    if not pepper:
        raise ValueError("pepper tidak boleh kosong")
    return hmac.new(pepper, full_key.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_api_key(pepper: bytes) -> GeneratedApiKey:
    prefix = secrets.token_hex(4)  # 8 karakter hex untuk lookup
    secret_part = secrets.token_urlsafe(32)  # 256-bit CSPRNG
    full_key = f"{KEY_PREFIX_LABEL}{prefix}_{secret_part}"
    return GeneratedApiKey(
        full_key=full_key,
        key_prefix=prefix,
        key_hash=hash_api_key(full_key, pepper),
    )


def extract_prefix(full_key: str) -> str | None:
    if not full_key.startswith(KEY_PREFIX_LABEL):
        return None
    rest = full_key.removeprefix(KEY_PREFIX_LABEL)
    prefix, sep, _ = rest.partition("_")
    if not sep or len(prefix) != 8:
        return None
    return prefix


def verify_api_key(full_key: str, pepper: bytes, expected_hash_hex: str) -> bool:
    """Verifikasi constant-time terhadap hash tersimpan."""
    if not full_key or not expected_hash_hex:
        return False
    candidate = hash_api_key(full_key, pepper)
    return hmac.compare_digest(candidate, expected_hash_hex)
