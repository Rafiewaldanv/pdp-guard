"""Tes split-position SSE: entitas terpotong di setiap posisi chunk."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from apps.gateway.inspection.re2_engine import Re2Detector
from apps.gateway.streaming.sse_buffer import StreamLeakBlocked, StreamScanner
from packages.domain.policy import load_policy
from tests.conftest import VALID_NIK, auth_headers, chat_body

ROOT = Path(__file__).resolve().parents[2]
FILLER = " kata pengisi yang aman" * 40

CASES = [
    (f"NIK pelanggan {VALID_NIK} selesai", VALID_NIK, "[NIK_1]"),
    ("NPWP 01.234.567.8-901.234 selesai", "01.234.567.8-901.234", "[NPWP_1]"),
    ("no peserta BPJS 0001234567890 selesai", "0001234567890", "[BPJS_1]"),
    ("paspor C1234567A selesai", "C1234567A", "[PASPOR_1]"),
    ("telepon +62 812-3456-7890 selesai", "+62 812-3456-7890", "[TELEPON_1]"),
    ("email budi.santoso@contoh.id selesai", "budi.santoso@contoh.id", "[EMAIL_1]"),
    ("rekening BCA 1234567890 selesai", "1234567890", "[REKENING_1]"),
]

BLOCK_CASES = [
    "kartu 4111-1111-1111-1111 selesai",
    "kartu 4111 1111 1111 1111 selesai",
    "kunci sk-1234567890abcdefghij selesai",
]


_POLICY = load_policy(ROOT / "packages" / "policies" / "id-standard-v1.yaml")
_DETECTOR = Re2Detector()


def _scanner() -> StreamScanner:
    return StreamScanner(_DETECTOR, _POLICY)


@pytest.mark.parametrize("text,raw,placeholder", CASES)
def test_split_setiap_posisi(text: str, raw: str, placeholder: str) -> None:
    full = text + FILLER
    for split in range(len(full) + 1):
        scanner = _scanner()
        output = scanner.feed(full[:split])
        output += scanner.feed(full[split:])
        output += scanner.flush()
        assert raw not in output, f"bocor pada split {split}"
        assert placeholder in output, f"placeholder hilang split {split}"


@pytest.mark.parametrize("text,raw,placeholder", CASES)
def test_split_per_karakter(text: str, raw: str, placeholder: str) -> None:
    scanner = _scanner()
    output = "".join(scanner.feed(ch) for ch in text + FILLER)
    output += scanner.flush()
    assert raw not in output
    assert placeholder in output


@pytest.mark.parametrize("text", BLOCK_CASES)
def test_split_entitas_block_membatalkan(text: str) -> None:
    full = text + FILLER
    for split in range(0, len(full) + 1, 3):
        scanner = _scanner()
        with pytest.raises(StreamLeakBlocked):
            scanner.feed(full[:split])
            scanner.feed(full[split:])
            scanner.flush()


def test_gateway_sse_redaksi_lintas_chunk(make_gateway) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert VALID_NIK not in json.dumps(payload)
        chunks = []
        pieces = [f"NIK Anda {VALID_NIK[:7]}", f"{VALID_NIK[7:]} sudah dicatat."]
        for piece in pieces:
            chunk = {
                "id": "chatcmpl-uji",
                "object": "chat.completion.chunk",
                "choices": [
                    {"index": 0, "delta": {"content": piece},
                     "finish_reason": None}
                ],
            }
            chunks.append(f"data: {json.dumps(chunk)}\n\n")
        chunks.append("data: [DONE]\n\n")
        return httpx.Response(
            200,
            content="".join(chunks).encode(),
            headers={"content-type": "text/event-stream"},
        )

    client, api_key, _ = make_gateway(handler=handler)
    with client.stream(
        "POST", "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}", stream=True),
        headers=auth_headers(api_key),
    ) as response:
        body = "".join(response.iter_text())
    assert response.status_code == 200
    assert response.headers["x-accel-buffering"] == "no"
    assert VALID_NIK not in body
    assert "[NIK_1]" in body
    assert "[DONE]" in body


def test_gateway_sse_secret_bocor_dihentikan(make_gateway) -> None:
    secret = "sk-1234567890abcdefghij"

    def handler(request: httpx.Request) -> httpx.Response:
        chunk = {
            "id": "chatcmpl-uji",
            "object": "chat.completion.chunk",
            "choices": [
                {"index": 0, "delta": {"content": f"kunci {secret}"},
                 "finish_reason": None}
            ],
        }
        body = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
        return httpx.Response(
            200, content=body.encode(),
            headers={"content-type": "text/event-stream"},
        )

    client, api_key, _ = make_gateway(handler=handler)
    response = client.post(
        "/v1/chat/completions",
        json=chat_body("halo", stream=True),
        headers=auth_headers(api_key),
    )
    assert secret not in response.text
    assert "sensitive_data_blocked" in response.text
