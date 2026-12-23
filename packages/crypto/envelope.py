"""Envelope encryption AES-256-GCM v2 dengan AAD dan key_id versioning.

DEK unik per nilai dienkripsi KEK. Nilai dan DEK diikat AAD berisi
tenant_id dan konteks kolom/record, sehingga ciphertext yang dipindah
antar tenant atau antar baris gagal didekripsi. Format v1 lama tanpa AAD
hanya dibuka bila pemanggil eksplisit allow_legacy=True untuk migrasi.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12
_KEY_BYTES = 32
ENVELOPE_VERSION = 2


@dataclass(frozen=True, slots=True)
class EnvelopeCiphertext:
    dek_nonce: bytes
    dek_encrypted: bytes
    value_nonce: bytes
    value_ciphertext: bytes
    version: int = ENVELOPE_VERSION
    key_id: str = "k1"


def _check_kek(kek: bytes) -> None:
    if len(kek) != _KEY_BYTES:
        raise ValueError("KEK harus tepat 32 byte (AES-256)")


def aad_for(tenant_id: str, context: str) -> bytes:
    if not tenant_id or not context:
        raise ValueError("AAD wajib memuat tenant_id dan konteks")
    return f"pdp-guard:v2:{tenant_id}:{context}".encode()


def encrypt_value(
    plaintext: bytes, kek: bytes, *, tenant_id: str = "",
    context: str = "", key_id: str = "k1",
) -> EnvelopeCiphertext:
    _check_kek(kek)
    aad = aad_for(tenant_id, context)
    dek = AESGCM.generate_key(bit_length=256)
    value_nonce = os.urandom(_NONCE_BYTES)
    value_ciphertext = AESGCM(dek).encrypt(value_nonce, plaintext, aad)
    dek_nonce = os.urandom(_NONCE_BYTES)
    dek_encrypted = AESGCM(kek).encrypt(
        dek_nonce, dek, aad + f":dek:{key_id}".encode())
    return EnvelopeCiphertext(dek_nonce, dek_encrypted, value_nonce,
                              value_ciphertext, ENVELOPE_VERSION, key_id)


def _select_kek(envelope: EnvelopeCiphertext,
                kek: bytes | dict[str, bytes]) -> bytes:
    if isinstance(kek, dict):
        selected = kek.get(envelope.key_id)
        if selected is None:
            raise ValueError("KEK key_id envelope tidak ada di keyring")
    else:
        selected = kek
    _check_kek(selected)
    return selected


def decrypt_value(
    envelope: EnvelopeCiphertext, kek: bytes | dict[str, bytes], *,
    tenant_id: str = "", context: str = "", allow_legacy: bool = False,
) -> bytes:
    selected = _select_kek(envelope, kek)
    if envelope.version == 1:
        if not allow_legacy:
            raise ValueError("envelope v1 tanpa AAD ditolak, migrasi dulu")
        dek = AESGCM(selected).decrypt(
            envelope.dek_nonce, envelope.dek_encrypted, None)
        return AESGCM(dek).decrypt(
            envelope.value_nonce, envelope.value_ciphertext, None)
    if envelope.version != ENVELOPE_VERSION:
        raise ValueError("versi envelope tidak dikenal")
    aad = aad_for(tenant_id, context)
    dek = AESGCM(selected).decrypt(
        envelope.dek_nonce, envelope.dek_encrypted,
        aad + f":dek:{envelope.key_id}".encode())
    return AESGCM(dek).decrypt(
        envelope.value_nonce, envelope.value_ciphertext, aad)


def rewrap_dek(
    envelope: EnvelopeCiphertext, keyring: dict[str, bytes], *,
    tenant_id: str, context: str, new_key_id: str,
) -> EnvelopeCiphertext:
    """Bungkus ulang DEK ke KEK baru tanpa membuka plaintext nilai."""
    old_kek = keyring.get(envelope.key_id)
    new_kek = keyring.get(new_key_id)
    if old_kek is None or new_kek is None:
        raise ValueError("key_id lama atau baru tidak ada di keyring")
    _check_kek(old_kek)
    _check_kek(new_kek)
    aad = aad_for(tenant_id, context)
    dek = AESGCM(old_kek).decrypt(
        envelope.dek_nonce, envelope.dek_encrypted,
        aad + f":dek:{envelope.key_id}".encode())
    dek_nonce = os.urandom(_NONCE_BYTES)
    dek_encrypted = AESGCM(new_kek).encrypt(
        dek_nonce, dek, aad + f":dek:{new_key_id}".encode())
    return EnvelopeCiphertext(dek_nonce, dek_encrypted, envelope.value_nonce,
                              envelope.value_ciphertext, ENVELOPE_VERSION,
                              new_key_id)


def pack_envelope(envelope: EnvelopeCiphertext) -> dict[str, Any]:
    return {
        "version": envelope.version,
        "key_id": envelope.key_id,
        "dek_nonce": base64.b64encode(envelope.dek_nonce).decode(),
        "dek_encrypted": base64.b64encode(envelope.dek_encrypted).decode(),
        "value_nonce": base64.b64encode(envelope.value_nonce).decode(),
        "value_ciphertext": base64.b64encode(
            envelope.value_ciphertext).decode(),
    }


def unpack_envelope(data: dict[str, Any]) -> EnvelopeCiphertext:
    return EnvelopeCiphertext(
        dek_nonce=base64.b64decode(data["dek_nonce"]),
        dek_encrypted=base64.b64decode(data["dek_encrypted"]),
        value_nonce=base64.b64decode(data["value_nonce"]),
        value_ciphertext=base64.b64decode(data["value_ciphertext"]),
        version=int(data.get("version", 1)),
        key_id=str(data.get("key_id", "k1")),
    )


def pack_envelope_bytes(envelope: EnvelopeCiphertext) -> bytes:
    return json.dumps(pack_envelope(envelope), sort_keys=True).encode()


def unpack_envelope_bytes(raw: bytes) -> EnvelopeCiphertext:
    return unpack_envelope(json.loads(raw))
