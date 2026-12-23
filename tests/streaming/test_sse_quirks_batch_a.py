"""SSE real-world quirks Batch A: keepalive, UTF-8, reasoning, error."""

from __future__ import annotations

import json
from typing import Any

import httpx

from tests.conftest import VALID_NIK, auth_headers, chat_body


def _sse_handler(frames: list[bytes], chunk_size: int = 7) -> Any:
    raw = b"".join(frames)

    def handler(request: httpx.Request) -> httpx.Response:
        async def gen() -> Any:
            for i in range(0, len(raw), chunk_size):
                yield raw[i:i + chunk_size]

        return httpx.Response(
            200, content=gen(),
            headers={"content-type": "text/event-stream"})

    return handler


def _frame(delta: dict[str, Any]) -> bytes:
    chunk = {"id": "x", "object": "chat.completion.chunk",
             "choices": [{"index": 0, "delta": delta,
                          "finish_reason": None}]}
    return f"data: {json.dumps(chunk)}\n\n".encode()


def test_sse_keepalive_utf8_reasoning_toolcall(make_gateway: Any) -> None:
    long_tail = " isi aman" * 80
    frames = [
        b": keepalive upstream\r\n\r\n",
        _frame({"reasoning_content": f"berpikir NIK {VALID_NIK[:8]}"}),
        _frame({"reasoning_content": VALID_NIK[8:] + long_tail}),
        _frame({"content": "Halo \U0001f600 dunia " + long_tail}),
        _frame({"tool_calls": [{"index": 0, "function": {
            "arguments": '{"nik": "' + VALID_NIK[:10]}}]}),
        _frame({"tool_calls": [{"index": 0, "function": {
            "arguments": VALID_NIK[10:] + '"}' + long_tail}}]}),
        b"data: [DONE]\n\n",
    ]
    client, key, _ = make_gateway(handler=_sse_handler(frames, 5))
    body = chat_body("halo", stream=True)
    with client.stream("POST", "/v1/chat/completions", json=body,
                       headers=auth_headers(key)) as response:
        text = "".join(response.iter_text())
    assert VALID_NIK not in text
    assert "keepalive" in text
    assert "\U0001f600" in text


def test_sse_error_frame_tengah_stream_fail_closed(
    make_gateway: Any,
) -> None:
    frames = [
        _frame({"content": "awal aman " + "x" * 600}),
        b'data: {"error": {"message": "bocor ' + VALID_NIK.encode()
        + b'"}}\n\n',
        _frame({"content": "tidak boleh keluar"}),
    ]
    client, key, _ = make_gateway(handler=_sse_handler(frames, 64))
    body = chat_body("halo", stream=True)
    with client.stream("POST", "/v1/chat/completions", json=body,
                       headers=auth_headers(key)) as response:
        text = "".join(response.iter_text())
    assert VALID_NIK not in text
    assert "upstream_error" in text
    assert "tidak boleh keluar" not in text


def test_anthropic_sse_thinking_dan_input_json(make_gateway: Any) -> None:
    long_tail = " aman" * 150

    def event(name: str, payload: dict[str, Any]) -> bytes:
        return f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode()

    frames = [
        b": ping\n\n",
        event("content_block_delta", {
            "type": "content_block_delta", "index": 0,
            "delta": {"type": "thinking_delta",
                      "thinking": f"NIK {VALID_NIK[:9]}"}}),
        event("content_block_delta", {
            "type": "content_block_delta", "index": 0,
            "delta": {"type": "thinking_delta",
                      "thinking": VALID_NIK[9:] + long_tail}}),
        event("content_block_delta", {
            "type": "content_block_delta", "index": 1,
            "delta": {"type": "input_json_delta",
                      "partial_json": '{"nik":"' + VALID_NIK[:11]}}),
        event("content_block_delta", {
            "type": "content_block_delta", "index": 1,
            "delta": {"type": "input_json_delta",
                      "partial_json": VALID_NIK[11:] + '"}' + long_tail}}),
        event("message_stop", {"type": "message_stop"}),
    ]
    client, key, _ = make_gateway(
        handler=_sse_handler(frames, 5), provider_id="anthropic_api")
    body = {"model": "m", "max_tokens": 100, "stream": True,
            "messages": [{"role": "user", "content": "halo"}]}
    with client.stream("POST", "/v1/messages", json=body,
                       headers=auth_headers(key)) as response:
        text = "".join(response.iter_text())
    assert VALID_NIK not in text
    assert "thinking_delta" in text
    assert "input_json_delta" in text
