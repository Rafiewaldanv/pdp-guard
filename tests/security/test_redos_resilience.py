"""Ketahanan ReDoS google-re2 dan audit larangan modul re Python."""

from __future__ import annotations

import statistics
import time
from pathlib import Path

from apps.gateway.inspection.re2_engine import Re2Detector

ROOT = Path(__file__).resolve().parents[2]


def test_payload_adversarial_1mb_cepat() -> None:
    detector = Re2Detector()
    payload = ("(a+)+$ " * 20_000) + ("a" * 400_000) + "!" \
        + ("budi@" * 20_000) + ("1234567890 " * 30_000)
    payload = (payload + "x" * 1_000_000)[:1_000_000]
    assert len(payload) == 1_000_000
    detector.scan(payload)  # pemanasan
    samples = []
    for _ in range(3):
        started = time.perf_counter()
        detector.scan(payload)
        samples.append((time.perf_counter() - started) * 1000)
    median_ms = statistics.median(samples)
    print(f"scan adversarial 1MB median: {median_ms:.1f} ms dari {samples}")
    # Target desain di bawah 200 ms di mesin pembuat (terukur sekitar
    # 80 ms). Ambang tes 1000 ms median agar jitter CPU mesin lambat
    # atau WSL2 tidak membuat tes flaky, tetap menangkap backtracking
    # katastrofik yang ordenya detik sampai menit.
    assert median_ms < 1000


def test_tidak_ada_modul_re_python_di_jalur_produksi() -> None:
    offenders: list[str] = []
    for base in (ROOT / "apps", ROOT / "packages"):
        for path in base.rglob("*.py"):
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped == "import re" or stripped.startswith("from re "):
                    offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []
