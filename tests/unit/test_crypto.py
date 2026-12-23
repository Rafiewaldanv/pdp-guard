"""Tes HMAC API key, envelope AES-256-GCM, dan hash-chain audit."""

from __future__ import annotations

import pytest
from cryptography.exceptions import InvalidTag

from packages.crypto.envelope import decrypt_value, encrypt_value
from packages.crypto.hash_chain import (
    GENESIS_HASH,
    compute_record_hash,
    verify_chain,
)
from packages.crypto.hmac_keys import extract_prefix, generate_api_key, verify_api_key

PEPPER = b"pepper-uji"
KEK = bytes(range(32))


def test_api_key_generate_dan_verify() -> None:
    generated = generate_api_key(PEPPER)
    assert generated.full_key.startswith("sk_pdp_live_")
    assert extract_prefix(generated.full_key) == generated.key_prefix
    assert generated.full_key not in generated.key_hash
    assert verify_api_key(generated.full_key, PEPPER, generated.key_hash)
    assert not verify_api_key(generated.full_key + "x", PEPPER, generated.key_hash)
    assert not verify_api_key(generated.full_key, b"pepper-lain",
                              generated.key_hash)


def test_envelope_roundtrip_dan_tamper() -> None:
    envelope = encrypt_value(b"kunci-upstream-rahasia", KEK,
                             tenant_id="tenant-a",
                             context="upstream_configs.api_key_enc:1")
    assert decrypt_value(envelope, KEK, tenant_id="tenant-a",
                         context="upstream_configs.api_key_enc:1") == \
        b"kunci-upstream-rahasia"
    tampered = envelope.__class__(
        dek_nonce=envelope.dek_nonce,
        dek_encrypted=envelope.dek_encrypted,
        value_nonce=envelope.value_nonce,
        value_ciphertext=bytes([envelope.value_ciphertext[0] ^ 1])
        + envelope.value_ciphertext[1:],
    )
    with pytest.raises(InvalidTag):
        decrypt_value(tampered, KEK, tenant_id="tenant-a",
                      context="upstream_configs.api_key_enc:1")
    with pytest.raises(ValueError):
        encrypt_value(b"x", b"terlalu-pendek", tenant_id="t", context="c")


def test_hash_chain_verifikasi_dan_tamper() -> None:
    key = b"kunci-audit-uji"
    records = []
    prev = GENESIS_HASH
    for index in range(3):
        metadata = {"request_id": f"req-{index}", "entity_counts": {"ID_NIK": 1}}
        record_hash = compute_record_hash(key, prev, metadata)
        records.append((prev, record_hash, metadata))
        prev = record_hash
    assert verify_chain(key, records)
    tampered = list(records)
    tampered[1] = (tampered[1][0], tampered[1][1],
                   {"request_id": "req-1", "entity_counts": {"ID_NIK": 0}})
    assert not verify_chain(key, tampered)
