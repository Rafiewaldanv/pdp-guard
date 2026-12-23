"""POST /v1/chat/completions kompatibel OpenAI, non-stream dan SSE.

Alur: auth, policy, inspeksi semua role dan tool_calls, transformasi,
rate limit, cek ZDR dan SSRF, upstream, pindai response atau stream dengan
overlap buffer, audit metadata. Kegagalan keamanan berujung fail-closed.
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

router = APIRouter(tags=["chat"])


class ContentPart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(max_length=64)
    text: str | None = Field(default=None, max_length=1_000_000)


class ToolCallFunction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=256)
    arguments: str = Field(max_length=1_000_000)


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(max_length=256)
    type: Literal["function"] = "function"
    function: ToolCallFunction


class FunctionCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=256)
    arguments: str = Field(max_length=1_000_000)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str | list[ContentPart] | None = None
    name: str | None = Field(default=None, max_length=256)
    tool_calls: list[ToolCall] | None = Field(default=None, max_length=64)
    tool_call_id: str | None = Field(default=None, max_length=256)
    refusal: str | None = Field(default=None, max_length=100_000)
    function_call: FunctionCall | None = None


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=256)
    messages: list[Message] = Field(min_length=1, max_length=512)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    max_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    max_completion_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)
    frequency_penalty: float | None = Field(default=None, ge=-2, le=2)
    seed: int | None = None
    stop: str | list[str] | None = None
    tools: list[dict[str, Any]] | None = Field(default=None, max_length=128)
    tool_choice: str | dict[str, Any] | None = None
    response_format: dict[str, Any] | None = None
    user: str | None = Field(default=None, max_length=256)
    metadata: dict[str, Any] | None = None
    function_call: str | dict[str, Any] | None = None


def _begin_audit(request: Request) -> RequestAudit:
    audit = RequestAudit(request=request, started=time.perf_counter())
    request.scope.setdefault("state", {})["audit_ctx"] = audit
    return audit


@router.post("/v1/chat/completions", response_model=None)
async def chat_completions(
    payload: ChatCompletionRequest, request: Request
) -> JSONResponse | StreamingResponse:
    audit = _begin_audit(request)
    try:
        auth = await resolve_auth(request)
        for message in payload.messages:
            if isinstance(message.content, list):
                for part in message.content:
                    if part.type not in ("text", "input_text"):
                        raise GatewayError(
                            422, "content_type_unsupported",
                            "Bagian konten non-teks ditolak karena tidak "
                            "dapat diinspeksi PII.")
        raw_payload = payload.model_dump(exclude_none=True)
        estimated_tokens = max(1, len(json.dumps(raw_payload)) // 4)
        await enforce_rate_limits(request, auth, estimated_tokens)
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and (
            int(content_length) > auth.policy.max_request_bytes
        ):
            raise GatewayError(
                413, "payload_too_large",
                "Ukuran request melebihi batas policy.",
            )
        existing_tokens = await vault_load(request, auth)
        try:
            result = transform_request(raw_payload, auth.detector, auth.policy)
        except DetectorError as exc:
            request.app.state.alerts.record(
                "detector_fail_closed", tenant_id=auth.tenant_id,
                request_id=audit.request_id,
            )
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
        token_map = dict(existing_tokens)
        token_map.update(result.token_map)
        await vault_store(request, auth, result.token_map)
        await check_provider_and_ssrf(request, auth)
        if payload.stream:
            return _stream_response(
                request, auth, audit, result.payload, token_map
            )
        upstream_payload = await post_upstream_json(
            request, auth, "/chat/completions", result.payload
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
        action = (
            "shadow_forwarded" if auth.policy.mode == "shadow" else "forwarded"
        )
        audit.emit(action, 200)
        return JSONResponse(
            status_code=200, content=scanned.payload,
            headers=shadow_warning_headers(auth))
    except GatewayError as exc:
        action = "upstream_error" if exc.status == 502 else "rejected"
        audit.emit(action, exc.status)
        return error_response(
            exc.status, exc.code, exc.message, audit.request_id
        )


def _stream_response(
    request: Request,
    auth: AuthContext,
    audit: RequestAudit,
    payload: dict[str, Any],
    token_map: dict[str, str],
) -> StreamingResponse:
    queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=64)
    scanners: dict[str, StreamScanner] = {}
    counts: Counter[str] = Counter(audit.counts)

    def scanner_for(key: str) -> StreamScanner:
        if key not in scanners:
            scanners[key] = StreamScanner(
                auth.detector, auth.policy, token_map=token_map
            )
        return scanners[key]

    async def producer() -> None:
        try:
            async with upstream_stream_bytes(
                request, auth, "/chat/completions", payload
            ) as (status, chunks):
                if status != 200:
                    await queue.put(_sse_error(audit.request_id))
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
                        for frame in _process_block(block):
                            await queue.put(frame)
                buffer += decoder.decode(b"", final=True)
                if buffer.strip():
                    for frame in _process_block(buffer):
                        await queue.put(frame)
                for key, scanner in scanners.items():
                    tail = scanner.flush()
                    counts.update(scanner.counts)
                    if tail:
                        await queue.put(_sse_delta_frame(key, tail))
                audit.counts = counts
                action = (
                    "shadow_forwarded"
                    if auth.policy.mode == "shadow"
                    else "forwarded"
                )
                audit.emit(action, 200)
                await queue.put("data: [DONE]\n\n")
        except StreamLeakBlocked as exc:
            counts.update(exc.entity_counts)
            audit.counts = counts
            audit.emit("blocked", 422)
            await queue.put(_sse_error(audit.request_id, leak=True))
        except (httpx.HTTPError, DetectorError, ValueError, GatewayError,
                UnicodeDecodeError):
            audit.emit("upstream_error", 502)
            await queue.put(_sse_error(audit.request_id))
        finally:
            await queue.put(None)

    def _process_block(block: str) -> list[str]:
        frames: list[str] = []
        for line in block.splitlines():
            if line.startswith(":"):
                frames.append(": keepalive\n\n")
                continue
            if not line.startswith("data:"):
                continue
            data = line.removeprefix("data:").strip()
            if data == "[DONE]":
                continue
            chunk = json.loads(data)
            if isinstance(chunk, dict) and chunk.get("error"):
                raise GatewayError(502, "upstream_error",
                                   "Provider upstream mengembalikan "
                                   "kesalahan.")
            for choice in chunk.get("choices", []):
                delta = choice.get("delta") or choice.get("message") or {}
                index = choice.get("index", 0)
                for field_name in ("content", "reasoning_content",
                                   "thinking", "refusal"):
                    value = delta.get(field_name)
                    if isinstance(value, str) and value:
                        scanner = scanner_for(f"{field_name}:{index}")
                        delta[field_name] = scanner.feed(value)
                function_call = delta.get("function_call") or {}
                arguments = function_call.get("arguments")
                if isinstance(arguments, str) and arguments:
                    scanner = scanner_for(f"function_call:{index}")
                    function_call["arguments"] = scanner.feed(arguments)
                for tool_call in delta.get("tool_calls") or []:
                    function = tool_call.get("function") or {}
                    arguments = function.get("arguments")
                    if isinstance(arguments, str) and arguments:
                        scanner = scanner_for(
                            f"tool:{index}:{tool_call.get('index', 0)}")
                        function["arguments"] = scanner.feed(arguments)
            frames.append(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n")
        return frames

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


def _sse_error(request_id: str, *, leak: bool = False) -> str:
    code = "sensitive_data_blocked" if leak else "upstream_error"
    message = (
        "Stream dihentikan karena data sensitif terdeteksi."
        if leak
        else "Provider upstream mengembalikan kesalahan."
    )
    payload = {"error": {"code": code, "message": message,
                         "request_id": request_id}}
    return f"data: {json.dumps(payload)}\n\n"


def _sse_delta_frame(key: str, tail: str) -> str:
    kind, _, rest = key.partition(":")
    index = int(rest.split(":")[0]) if rest else 0
    if kind == "tool":
        tool_index = int(rest.split(":")[1]) if ":" in rest else 0
        delta: dict[str, Any] = {
            "tool_calls": [
                {"index": tool_index, "function": {"arguments": tail}}
            ]
        }
    elif kind == "function_call":
        delta = {"function_call": {"arguments": tail}}
    elif kind in ("reasoning_content", "thinking", "refusal"):
        delta = {kind: tail}
    else:
        delta = {"content": tail}
    chunk = {
        "id": "chatcmpl-pdp-guard",
        "object": "chat.completion.chunk",
        "choices": [{"index": index, "delta": delta, "finish_reason": None}],
    }
    return f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
