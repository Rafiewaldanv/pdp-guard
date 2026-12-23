"""Hasilkan requirements-lock-hashed.txt dari requirements-lock.txt.

Mengambil digest SHA-256 seluruh file rilis (wheel dan sdist) tiap
versi terpin dari PyPI, sehingga pip --require-hashes tetap bekerja
lintas platform. Jalankan ulang setiap lock berubah, dari root repo.
"""

from __future__ import annotations

import concurrent.futures
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-+")


def fetch(line: str) -> tuple[str, list[str]]:
    name, version = line.split("==")
    if not (set(name) | set(version)) <= ALLOWED:
        raise ValueError(f"nama atau versi tidak aman: {line}")
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    if not url.startswith("https://pypi.org/"):
        raise ValueError("URL PyPI tidak valid")
    request = urllib.request.Request(
        url, headers={"Accept": "application/json"})
    # Skema dan host tetap, nama dan versi dibatasi charset di atas.
    with urllib.request.urlopen(request, timeout=30) as response:  # nosec B310
        data = json.load(response)
    hashes = sorted({item["digests"]["sha256"] for item in data["urls"]})
    return line, hashes


def main() -> None:
    lines = [
        line.strip()
        for line in (ROOT / "requirements-lock.txt").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(fetch, lines))
    out = [
        "# Lock dengan hash SHA-256 seluruh file rilis PyPI per versi,",
        "# dihasilkan scripts/generate_hashed_lock.py. Memuat hash semua",
        "# wheel dan sdist sehingga --require-hashes tetap lintas platform.",
        "# Pakai: pip install --require-hashes -r requirements-lock-hashed.txt",
        "",
    ]
    for line, hashes in results:
        out.append(line + " \\")
        for index, digest in enumerate(hashes):
            suffix = " \\" if index < len(hashes) - 1 else ""
            out.append(f"    --hash=sha256:{digest}{suffix}")
    (ROOT / "requirements-lock-hashed.txt").write_text("\n".join(out) + "\n")
    total = sum(len(hashes) for _, hashes in results)
    print(f"{len(results)} paket {total} hash")


if __name__ == "__main__":
    main()
