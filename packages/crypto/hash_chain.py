"""Audit hash-chain anti-tamper: HMAC-SHA256(prev_hash || canonical_json)."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping, Sequence

GENESIS_HASH = "0" * 64


def canonical_json(record: Mapping[str, object]) -> bytes:
    return json.dumps(
        record, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def compute_record_hash(
    signing_key: bytes, prev_hash: str, record_metadata: Mapping[str, object]
) -> str:
    if not signing_key:
        raise ValueError("audit signing key tidak boleh kosong")
    payload = prev_hash.encode("ascii") + b"||" + canonical_json(record_metadata)
    return hmac.new(signing_key, payload, hashlib.sha256).hexdigest()


def verify_chain(
    signing_key: bytes,
    records: Sequence[tuple[str, str, Mapping[str, object]]],
) -> bool:
    """Verifikasi urutan (prev_hash, record_hash, metadata).

    Mengembalikan False jika satu baris saja diubah, dihapus, atau disisipkan.
    """
    expected_prev = GENESIS_HASH
    for prev_hash, record_hash, metadata in records:
        if not hmac.compare_digest(prev_hash, expected_prev):
            return False
        computed = compute_record_hash(signing_key, prev_hash, metadata)
        if not hmac.compare_digest(computed, record_hash):
            return False
        expected_prev = record_hash
    return True


def daily_root_digest(
    signing_key: bytes, tenant_id: str, date_iso: str,
    record_hashes: Sequence[str],
) -> dict[str, object]:
    """Digest harian bertanda tangan HMAC untuk disalin ke WORM eksternal.

    Root adalah rantai hash atas record_hash hari itu. Tanda tangan memakai
    audit signing key yang sama; operator menyimpan hasil ekspor di luar
    database agar penulisan ulang seluruh rantai terdeteksi.
    """
    root = GENESIS_HASH
    for record_hash in record_hashes:
        root = hashlib.sha256(
            root.encode("ascii") + b"||" + record_hash.encode("ascii")
        ).hexdigest()
    payload: dict[str, object] = {
        "tenant_id": tenant_id,
        "date": date_iso,
        "record_count": len(record_hashes),
        "root_hash": root,
        "last_record_hash": record_hashes[-1] if record_hashes else GENESIS_HASH,
    }
    signature = hmac.new(
        signing_key, canonical_json(payload), hashlib.sha256
    ).hexdigest()
    return {**payload, "signature": signature, "algorithm": "HMAC-SHA256"}


def verify_daily_root_digest(
    signing_key: bytes, digest: Mapping[str, object],
    record_hashes: Sequence[str],
) -> bool:
    expected = daily_root_digest(
        signing_key, str(digest.get("tenant_id", "")),
        str(digest.get("date", "")), record_hashes)
    return all(
        hmac.compare_digest(str(expected[key]), str(digest.get(key, "")))
        for key in ("root_hash", "last_record_hash", "signature")
    ) and expected["record_count"] == digest.get("record_count")
