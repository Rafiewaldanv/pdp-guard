"""POST /v1/messages kompatibel Anthropic, non-stream dan SSE.

Semua blok teks system, user, assistant, dan tool_result dipindai pipeline
yang sama. Streaming memakai overlap buffer yang sama dengan chat.
"""

from __future__ import annotations

import asyncio
import codecs
import json
import time
from collections import Counter
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.gateway.inspection.base import DetectorError
from apps.gateway.pipeline import (
    AuthContext,
    GatewayError,
    RequestAudit,
    apply_ner_inspection,
    check_provider_and_ssrf,
    enforce_rate_limits,
    error_response,
    post_upstream_json,
    resolve_auth,
    shadow_warning_headers,
    upstream_stream_bytes,
    vault_load,
    vault_store,
)
from apps.gateway.streaming.sse_buffer import StreamLeakBlocked, StreamScanner
from apps.gateway.transform import transform_request, transform_response

router = APIRouter(tags=["messages"])


class ContentBlock(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str = Field(max_length=64)
    text: str | None = Field(default=None, max_length=1_000_000)


class AnthropicMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str | list[ContentBlock]


class MessagesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=256)
    max_tokens: int = Field(ge=1, le=1_000_000)
    messages: list[AnthropicMessage] = Field(min_length=1, max_length=512)
    system: str | list[ContentBlock] | None = None
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0, le=1)
    top_p: float | None = Field(default=None, ge=0, le=1)
    tools: list[dict[str, Any]] | None = Field(default=None, max_length=128)
    metadata: dict[str, Any] | None = None


@router.post("/v1/messages", response_model=None)
async def messages(
    payload: MessagesRequest, request: Request
) -> JSONResponse | StreamingResponse:
    audit = RequestAudit(request=request, started=time.perf_counter())
    request.scope.setdefault("state", {})["audit_ctx"] = audit
    try:
        auth = await resolve_auth(request)
        blocks: list[ContentBlock] = []
        if isinstance(payload.system, list):
            blocks.extend(payload.system)
        for message in payload.messages:
            if isinstance(message.content, list):
                blocks.extend(message.content)
        for block in blocks:
            if block.type in ("image", "document"):
                raise GatewayError(
                    422, "content_type_unsupported",
                    "Blok gambar/dokumen ditolak karena tidak dapat "
                    "diinspeksi PII.")
        raw = payload.model_dump(exclude_none=True)
        await enforce_rate_limits(
            request, auth, max(1, len(json.dumps(raw)) // 4)
        )
        existing = await vault_load(request, auth)
        try:
            result = transform_request(raw, auth.detector, auth.policy)
        except DetectorError as exc:
            raise GatewayError(
                503, "detector_unavailable",
                "Mesin deteksi gagal. Request ditolak demi keamanan.",
            ) from exc
        audit.counts = Counter(result.entity_counts)
        try:
            ner_payload, ner_counts = await apply_ner_inspection(
                request, result.payload
            )
        except DetectorError as exc:
            raise GatewayError(
                503, "detector_unavailable",
                "Mesin deteksi gagal. Request ditolak demi keamanan.",
            ) from exc
        result.payload = ner_payload
        audit.counts.update(ner_counts)
        if result.blocked_entities:
            audit.emit("blocked", 422)
            return error_response(
                422, "sensitive_data_blocked",
                "Request mengandung data sensitif yang dilarang policy.",
                audit.request_id,
                extra={"entity_counts": dict(result.blocked_entities)},
            )
        token_map = dict(existing)
        token_map.update(result.token_map)
        await vault_store(request, auth, result.token_map)
        await check_provider_and_ssrf(request, auth)
        if payload.stream:
            return _stream_messages(request, auth, audit, result.payload, token_map)
        upstream_payload = await post_upstream_json(
            request, auth, "/messages", result.payload, anthropic=True
        )
        try:
            scanned = transform_response(
                upstream_payload, auth.detector, auth.policy, token_map
            )
        except DetectorError as exc:
            raise GatewayError(
                503, "detector_unavailable",
                "Mesin deteksi gagal. Response ditahan.",
            ) from exc
        audit.counts = result.entity_counts + scanned.entity_counts
        audit.emit(
            "shadow_forwarded" if auth.policy.mode == "shadow"
            else "forwarded", 200)
        return JSONResponse(
            status_code=200, content=scanned.payload,
            headers=shadow_warning_headers(auth))
    except GatewayError as exc:
        audit.emit(
            "upstream_error" if exc.status == 502 else "rejected", exc.status
        )
        return error_response(exc.status, exc.code, exc.message, audit.request_id)


def _stream_messages(
    request: Request,
    auth: AuthContext,
    audit: RequestAudit,
    payload: dict[str, Any],
    token_map: dict[str, str],
) -> StreamingResponse:
    queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=64)
    scanners: dict[str, StreamScanner] = {}
    counts: Counter[str] = Counter(audit.counts)

    async def producer() -> None:
        try:
            async with upstream_stream_bytes(
                request, auth, "/messages", payload, anthropic=True
            ) as (status, chunks):
                if status != 200:
                    await queue.put(_error_event(audit.request_id))
                    audit.emit("upstream_error", 502)
                    return
                decoder = codecs.getincrementaldecoder("utf-8")("strict")
                buffer = ""
                async for raw in chunks:
                    if await request.is_disconnected():
                        return
                    buffer += decoder.decode(raw)
                    buffer = buffer.replace("\r\n", "\n")
                    while "\n\n" in buffer:
                        block, buffer = buffer.split("\n\n", 1)
                        frame = _process_block(block)
                        if frame:
                            await queue.put(frame)
                buffer += decoder.decode(b"", final=True)
                if buffer.strip():
                    frame = _process_block(buffer)
                    if frame:
                        await queue.put(frame)
                for key, scanner in scanners.items():
                    tail = scanner.flush()
                    counts.update(scanner.counts)
                    if tail:
                        kind, _, index_text = key.partition(":")
                        delta_type = {
                            "text": "text_delta",
                            "thinking": "thinking_delta",
                            "input_json": "input_json_delta",
                        }[kind]
                        field_name = {
                            "text": "text", "thinking": "thinking",
                            "input_json": "partial_json",
                        }[kind]
                        event = {
                            "type": "content_block_delta",
                            "index": int(index_text),
                            "delta": {"type": delta_type, field_name: tail},
                        }
                        await queue.put(
                            "event: content_block_delta\n"
                            f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                        )
                audit.counts = counts
                audit.emit(
                    "shadow_forwarded" if auth.policy.mode == "shadow"
                    else "forwarded", 200)
        except StreamLeakBlocked as exc:
            counts.update(exc.entity_counts)
            audit.counts = counts
            audit.emit("blocked", 422)
            await queue.put(_error_event(audit.request_id, leak=True))
        except (httpx.HTTPError, DetectorError, ValueError, GatewayError,
                UnicodeDecodeError):
            audit.emit("upstream_error", 502)
            await queue.put(_error_event(audit.request_id))
        finally:
            await queue.put(None)

    def _process_block(block: str) -> str:
        event_name = "message"
        data = ""
        for line in block.splitlines():
            if line.startswith(":"):
                return ": keepalive\n\n"
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data += line.removeprefix("data:").strip()
        if not data:
            return ""
        parsed = json.loads(data)
        if parsed.get("type") == "error":
            raise GatewayError(502, "upstream_error",
                               "Provider upstream mengembalikan kesalahan.")
        index = int(parsed.get("index", 0))
        if parsed.get("type") == "content_block_delta":
            delta = parsed.get("delta") or {}
            field_by_type = {
                "text_delta": ("text", "text"),
                "thinking_delta": ("thinking", "thinking"),
                "input_json_delta": ("input_json", "partial_json"),
            }
            mapping = field_by_type.get(str(delta.get("type")))
            if mapping and delta.get(mapping[1]):
                kind, field_name = mapping
                scanner = scanners.setdefault(
                    f"{kind}:{index}",
                    StreamScanner(auth.detector, auth.policy,
                                  token_map=token_map),
                )
                delta[field_name] = scanner.feed(str(delta[field_name]))
        if parsed.get("type") == "content_block_start":
            block_data = parsed.get("content_block") or {}
            for kind, field_name in (("text", "text"),
                                     ("thinking", "thinking")):
                if block_data.get(field_name):
                    scanner = scanners.setdefault(
                        f"{kind}:{index}",
                        StreamScanner(auth.detector, auth.policy,
                                      token_map=token_map),
                    )
                    block_data[field_name] = scanner.feed(
                        str(block_data[field_name]))
        data_text = json.dumps(parsed, ensure_ascii=False)
        return f"event: {event_name}\ndata: {data_text}\n\n"

    async def consumer() -> Any:
        task = asyncio.create_task(producer())
        try:
            while True:
                if await request.is_disconnected():
                    task.cancel()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=30.0)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield item
        finally:
            if not task.done():
                task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    return StreamingResponse(
        consumer(),
        media_type="text/event-stream",
        headers={
            "cache-control": "no-store",
            "x-accel-buffering": "no",
            "x-request-id": audit.request_id,
            **shadow_warning_headers(auth),
        },
    )


def _error_event(request_id: str, *, leak: bool = False) -> str:
    payload = {
        "type": "error",
        "error": {
            "type": "sensitive_data_blocked" if leak else "upstream_error",
            "message": (
                "Stream dihentikan karena data sensitif terdeteksi."
                if leak
                else "Provider upstream mengembalikan kesalahan."
            ),
            "request_id": request_id,
        },
    }
    return f"event: error\ndata: {json.dumps(payload)}\n\n"
