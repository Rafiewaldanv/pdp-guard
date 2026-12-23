"""Plugin NER/OCR fail-closed, alert SIEM, dan fuzz detector."""

from __future__ import annotations

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apps.gateway.alerts import AlertManager
from apps.gateway.inspection.base import DetectorError
from apps.gateway.inspection.re2_engine import Re2Detector
from apps.gateway.plugins import NerHttpInspector, OcrInspector


@pytest.mark.asyncio
async def test_ner_adapter_nyata_dan_fail_closed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"findings": [
                {"entity_type": "PERSON", "start": 0, "end": 4}
            ]},
        )

    inspector = NerHttpInspector(
        "http://ner.internal/inspect",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    findings = await inspector.inspect("Budi pergi")
    assert findings[0].entity_type == "NER_PERSON"
    assert findings[0].text == "Budi"

    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={})

    broken = NerHttpInspector(
        "http://ner.internal/inspect",
        client=httpx.AsyncClient(transport=httpx.MockTransport(failing)),
    )
    with pytest.raises(DetectorError):
        await broken.inspect("Budi pergi")


@pytest.mark.asyncio
async def test_ocr_mati_atau_tool_absen_fail_closed() -> None:
    with pytest.raises(DetectorError):
        await OcrInspector(enabled=False).inspect_bytes(b"x", "image/png")
    with pytest.raises(DetectorError):
        await OcrInspector(enabled=True).inspect_bytes(
            b"bukan pdf", "application/pdf"
        )


def test_alert_ambang_dan_payload_metadata() -> None:
    manager = AlertManager(
        thresholds={"auth_failed": (3, 300.0)}
    )
    assert not manager.record("auth_failed", tenant_id="t1")
    assert not manager.record("auth_failed", tenant_id="t1")
    assert manager.record("auth_failed", tenant_id="t1")
    assert manager.sent[0]["alert_type"] == "auth_failed"
    assert "prompt" not in manager.sent[0]


@settings(max_examples=200, deadline=2000)
@given(st.text(max_size=500))
def test_fuzz_detector_tidak_crash_dan_span_valid(text: str) -> None:
    detector = Re2Detector()
    findings = detector.scan(text)
    for finding in findings:
        assert 0 <= finding.start < finding.end <= len(text)
        assert finding.text == text[finding.start:finding.end]
    starts = [f.start for f in findings]
    assert starts == sorted(starts)


@settings(max_examples=100, deadline=2000)
@given(st.text(alphabet="0123456789 .-+@", max_size=200))
def test_fuzz_angka_detector_tidak_crash(text: str) -> None:
    findings = Re2Detector().scan(text)
    for finding in findings:
        assert finding.text == text[finding.start:finding.end]
