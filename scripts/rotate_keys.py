"""Rotasi KEK envelope dengan key_id versioning dan rewrap DEK.

Prosedur transisi tanpa lumpuh: pasang keyring berisi KEK lama dan baru
(PDP_KEK_KEYRING=k2:<baru>,k1:<lama>, PDP_KEK_CURRENT_ID=k2) ke semua
instance. Instance membaca envelope lama dan baru, menulis hanya baru.
Lalu bungkus ulang DEK record lama ke key_id baru dengan script ini,
dan terakhir cabut KEK lama dari keyring.

Rewrap hanya membuka DEK, bukan plaintext nilai. AAD tenant dan konteks
wajib sama dengan saat enkripsi.
"""

from __future__ import annotations

import argparse
import base64
import json

from packages.crypto.envelope import (
    pack_envelope,
    rewrap_dek,
    unpack_envelope,
)


def parse_keyring(spec: str) -> dict[str, bytes]:
    ring: dict[str, bytes] = {}
    for part in spec.split(","):
        key_id, _, encoded = part.strip().partition(":")
        ring[key_id.strip()] = base64.b64decode(encoded.strip())
    return ring


def rotate_envelope(
    packed: bytes, keyring: dict[str, bytes], *, tenant_id: str,
    context: str, new_key_id: str,
) -> bytes:
    envelope = unpack_envelope(json.loads(packed))
    rotated = rewrap_dek(
        envelope, keyring, tenant_id=tenant_id, context=context,
        new_key_id=new_key_id)
    return json.dumps(pack_envelope(rotated), sort_keys=True).encode()


def main() -> None:
    parser = argparse.ArgumentParser(description="Rotasi KEK envelope")
    parser.add_argument("--keyring", required=True,
                        help="format k2:<base64>,k1:<base64>")
    parser.add_argument("--new-key-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--packed-base64", required=True)
    args = parser.parse_args()
    rotated = rotate_envelope(
        base64.b64decode(args.packed_base64),
        parse_keyring(args.keyring),
        tenant_id=args.tenant_id, context=args.context,
        new_key_id=args.new_key_id,
    )
    print(base64.b64encode(rotated).decode())


if __name__ == "__main__":
    main()
