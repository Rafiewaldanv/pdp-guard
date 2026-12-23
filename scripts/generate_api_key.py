"""CLI operator: buat API key klien dan baris .env untuk hash-nya.

Kunci mentah hanya dicetak sekali di terminal operator. Yang masuk
.env hanya HMAC-SHA256 hash, prefix, dan pepper. Jalankan dari root
repo:

    python scripts/generate_api_key.py

Jika PDP_API_KEY_PEPPER sudah ada di environment, pepper itu dipakai.
Jika belum, pepper acak baru dibuat dan dicetak untuk disimpan di
.env atau secret manager operator.
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from packages.crypto.hmac_keys import generate_api_key  # noqa: E402


def main() -> None:
    pepper_text = os.environ.get("PDP_API_KEY_PEPPER", "")
    generated_pepper = False
    if not pepper_text:
        pepper_text = secrets.token_urlsafe(32)
        generated_pepper = True
    generated = generate_api_key(pepper_text.encode())
    print("API key klien (simpan sekarang, hanya tampil sekali):")
    print(generated.full_key)
    print()
    print("Baris berikut masuk ke .env operator:")
    print(f"PDP_API_KEY_HASH={generated.key_hash}")
    print(f"PDP_API_KEY_PREFIX={generated.key_prefix}")
    if generated_pepper:
        print(f"PDP_API_KEY_PEPPER={pepper_text}")
    else:
        print("# PDP_API_KEY_PEPPER memakai nilai environment yang sudah ada")


if __name__ == "__main__":
    main()
