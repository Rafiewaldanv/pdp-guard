"""POST /v1/embeddings lewat pipeline redaksi yang sama."""

from __future__ import annotations

import json
import time
from collections import Counter

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.gateway.inspection.base import DetectorError
from apps.gateway.pipeline import (
    GatewayError,
    RequestAudit,
    apply_ner_inspection,
    check_provider_and_ssrf,
    enforce_rate_limits,
    error_response,
    post_upstream_json,
    resolve_auth,
    shadow_warning_headers,
    vault_load,
    vault_store,
)
from apps.gateway.transform import transform_request, transform_response

router = APIRouter(tags=["embeddings"])


class EmbeddingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=256)
    input: str | list[str] = Field(max_length=512)
    encoding_format: str | None = Field(default=None, max_length=32)
    dimensions: int | None = Field(default=None, ge=1, le=100_000)
    user: str | None = Field(default=None, max_length=256)


@router.post("/v1/embeddings")
async def embeddings(
    payload: EmbeddingsRequest, request: Request
) -> JSONResponse:
    audit = RequestAudit(request=request, started=time.perf_counter())
    request.scope.setdefault("state", {})["audit_ctx"] = audit
    try:
        auth = await resolve_auth(request)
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
        upstream_payload = await post_upstream_json(
            request, auth, "/embeddings", result.payload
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
