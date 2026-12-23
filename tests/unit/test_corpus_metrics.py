"""Recall dan false positive golden corpus sintetis."""

from __future__ import annotations

import json
from pathlib import Path

from apps.gateway.inspection.re2_engine import Re2Detector

CORPUS = Path(__file__).resolve().parents[1] / "corpus" / "golden.jsonl"


def test_golden_corpus_recall_dan_false_positive() -> None:
    rows = [json.loads(line) for line in CORPUS.read_text().splitlines() if line]
    assert len(rows) >= 500
    detector = Re2Detector()
    expected_total = 0
    hit_total = 0
    clean_total = 0
    false_positive = 0
    for row in rows:
        found = {finding.entity_type for finding in detector.scan(row["text"])}
        for entity in row["expected_entities"]:
            expected_total += 1
            hit_total += int(entity in found)
        if not row["expected_entities"]:
            clean_total += 1
            false_positive += int(bool(found))
    recall = hit_total / expected_total
    fp_rate = false_positive / clean_total
    print(f"corpus={len(rows)} recall={recall:.4f} fp_rate={fp_rate:.4f}")
    assert recall >= 0.98
    assert fp_rate <= 0.03


def test_adversarial_corpus_metrics_terpisah() -> None:
    """Metrik adversarial dilaporkan apa adanya, tidak dipaksa 100%.

    Batas desain yang diketahui: NIK dalam Base64, URL-encoded per
    digit, dan JSON unicode escape per digit belum terdeteksi. Kasus
    itu tetap dihitung sebagai miss agar recall jujur.
    """
    path = CORPUS.with_name("adversarial_id.jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines() if line]
    assert len(rows) >= 200
    detector = Re2Detector()
    expected_total = hit_total = clean_total = false_positive = 0
    for row in rows:
        found = {finding.entity_type for finding in detector.scan(row["text"])}
        for entity in row["expected_entities"]:
            expected_total += 1
            hit_total += int(entity in found)
        if not row["expected_entities"]:
            clean_total += 1
            false_positive += int(bool(found))
    recall = hit_total / expected_total
    fp_rate = false_positive / clean_total
    print(f"adversarial={len(rows)} recall={recall:.4f} fp_rate={fp_rate:.4f}")
    assert recall >= 0.75
    assert fp_rate <= 0.03
