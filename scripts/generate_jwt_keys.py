"""Buat pasangan kunci EdDSA untuk JWT control plane.

Keluaran dicetak sekali untuk disimpan operator di secret manager atau
.env lokal. Jangan commit kunci privat ke repo.
"""

from __future__ import annotations

import base64
import secrets

from apps.control_plane.auth import generate_jwt_keypair


def main() -> None:
    private_pem, public_pem = generate_jwt_keypair()
    print("PDP_JWT_PRIVATE_KEY_PEM=" + private_pem.replace("\n", "\\n"))
    print("PDP_JWT_PUBLIC_KEY_PEM=" + public_pem.replace("\n", "\\n"))
    print(
        "PDP_KEK_BASE64="
        + base64.b64encode(secrets.token_bytes(32)).decode()
    )


if __name__ == "__main__":
    main()
