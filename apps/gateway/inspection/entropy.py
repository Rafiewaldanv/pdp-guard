"""Shannon entropy O(N) untuk menangkap secret acak tanpa pola prefix."""

from __future__ import annotations

import math
from collections import Counter


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def looks_like_random_secret(token: str) -> bool:
    """Heuristik konservatif agar SKU/resi/hash hex tidak ikut terflag.

    Syarat: panjang >= 24, entropi >= 4.3 bit/karakter, dan campuran
    minimal tiga kelas karakter termasuk digit. String hex murni
    entropinya maksimal 4.0 sehingga hash/UUID tidak terflag.
    """
    if len(token) < 24 or len(token) > 512:
        # Token secret realistis jauh di bawah 512 karakter. Batas ini
        # juga menjaga biaya entropi tetap kecil pada payload adversarial.
        return False
    if token.isascii():
        # Jalur cepat C: token dari pola entropi selalu ASCII. Empat
        # pemindaian any() per karakter Python adalah biaya dominan
        # pada payload adversarial 1 MB (profil Batch B: 145 ms dari
        # 220 ms). Semantik identik untuk ASCII: upper() berubah hanya
        # bila ada huruf kecil a-z, lower() hanya bila ada A-Z.
        has_lower = token.upper() != token
        has_upper = token.lower() != token
        has_digit = any(digit in token for digit in "0123456789")
        has_symbol = any(symbol in token for symbol in "_-+/=")
    else:
        has_lower = any("a" <= ch <= "z" for ch in token)
        has_upper = any("A" <= ch <= "Z" for ch in token)
        has_digit = any("0" <= ch <= "9" for ch in token)
        has_symbol = any(ch in "_-+/=" for ch in token)
    classes = sum((has_lower, has_upper, has_digit, has_symbol))
    if classes < 3 or not has_digit:
        return False
    if not (has_lower and has_upper):
        return False
    return shannon_entropy(token) >= 4.3
