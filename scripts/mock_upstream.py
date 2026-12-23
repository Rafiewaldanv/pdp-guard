"""Alat demo lokal: upstream palsu OpenAI dan Anthropic compatible.

BUKAN backend produksi dan bukan bagian gateway. Fungsinya menggemakan
isi pesan terakhir yang diterima, termasuk lewat SSE terpotong, supaya
operator dapat membuktikan PII sudah diredaksi gateway sebelum sampai
upstream, tanpa API key berbayar.

Jalankan: uvicorn scripts.mock_upstream:app --port 9000
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

app = FastAPI(title="Mock Upstream Demo PDP-Guard")


@app.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


def _last_content(payload: dict[str, Any]) -> str:
    for message in reversed(payload.get("messages", [])):
        content = message.get("content")
        if isinstance(content, str):
            return content
    return ""


@app.post("/v1/chat/completions", response_model=None)
async def chat_completions(request: Request) -> Any:
    payload = await request.json()
    text = f"Upstream demo menerima: {_last_content(payload)}"
    if payload.get("stream"):
        async def generate() -> Any:
            # Potong tiap 7 karakter untuk membuktikan overlap buffer.
            for index in range(0, len(text), 7):
                chunk = {
                    "id": "chatcmpl-demo",
                    "object": "chat.completion.chunk",
                    "model": payload.get("model", "model-demo"),
                    "choices": [{
                        "index": 0,
                        "delta": {"content": text[index:index + 7]},
                        "finish_reason": None,
                    }],
                }
                yield f"data: {json.dumps(chunk)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            generate(), media_type="text/event-stream"
        )
    return {
        "id": "chatcmpl-demo",
        "object": "chat.completion",
        "model": payload.get("model", "model-demo"),
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop",
        }],
    }


@app.post("/v1/embeddings")
async def embeddings(request: Request) -> dict[str, Any]:
    payload = await request.json()
    inputs = payload.get("input", "")
    count = len(inputs) if isinstance(inputs, list) else 1
    return {
        "object": "list",
        "model": payload.get("model", "model-demo"),
        "data": [
            {"object": "embedding", "index": i, "embedding": [0.1, 0.2, 0.3]}
            for i in range(count)
        ],
    }


@app.post("/v1/messages", response_model=None)
async def messages(request: Request) -> Any:
    payload = await request.json()
    text = f"Upstream demo menerima: {_last_content(payload)}"
    if payload.get("stream"):
        async def generate() -> Any:
            start = {"type": "message_start", "message": {"id": "msg_demo"}}
            yield f"event: message_start\ndata: {json.dumps(start)}\n\n"
            for index in range(0, len(text), 7):
                event = {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {
                        "type": "text_delta",
                        "text": text[index:index + 7],
                    },
                }
                yield (
                    "event: content_block_delta\n"
                    f"data: {json.dumps(event)}\n\n"
                )
            stop = {"type": "message_stop"}
            yield f"event: message_stop\ndata: {json.dumps(stop)}\n\n"

        return StreamingResponse(
            generate(), media_type="text/event-stream"
        )
    return {
        "id": "msg_demo",
        "type": "message",
        "role": "assistant",
        "model": payload.get("model", "model-demo"),
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
    }
