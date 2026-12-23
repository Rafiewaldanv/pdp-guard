"""Benchmark lokal overhead detector dan scanner SSE.

Mengukur latensi pemindaian teks bisnis sintetis dan teks adversarial
1 MB. Hasil dicetak sebagai JSON metadata, tanpa isi teks.
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from apps.gateway.inspection.re2_engine import Re2Detector
from apps.gateway.streaming.sse_buffer import StreamScanner
from packages.domain.policy import load_policy

ROOT = Path(__file__).resolve().parents[1]


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(len(ordered) * pct))
    return ordered[index]


def main() -> None:
    detector = Re2Detector()
    policy = load_policy(ROOT / "packages" / "policies" / "id-standard-v1.yaml")
    text = (
        "Pelanggan menanyakan status pengajuan dan jadwal kunjungan "
        "teknisi besok pagi. " * 20
    )
    latencies = []
    for _ in range(200):
        started = time.perf_counter()
        detector.scan(text)
        latencies.append((time.perf_counter() - started) * 1000)

    adversarial = ("a" * 100 + "1234567890" * 10 + " ") * 5000
    started = time.perf_counter()
    detector.scan(adversarial[:1_000_000])
    adversarial_ms = (time.perf_counter() - started) * 1000

    stream_latencies = []
    for _ in range(50):
        scanner = StreamScanner(detector, policy)
        started = time.perf_counter()
        for index in range(0, len(text), 16):
            scanner.feed(text[index:index + 16])
        scanner.flush()
        stream_latencies.append((time.perf_counter() - started) * 1000)

    print(json.dumps({
        "scan_text_chars": len(text),
        "scan_p50_ms": round(statistics.median(latencies), 3),
        "scan_p95_ms": round(_percentile(latencies, 0.95), 3),
        "adversarial_1mb_ms": round(adversarial_ms, 1),
        "stream_scan_p95_ms": round(_percentile(stream_latencies, 0.95), 3),
    }, indent=2))


if __name__ == "__main__":
    main()
