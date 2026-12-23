"""Audit metadata: events, verify-chain, daily digest."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from apps.control_plane.routers.common import (
    _engine,
    _error,
    _jsonable,
    _principal,
    _require_db,
    _require_role,
)
from packages.crypto.hash_chain import daily_root_digest, verify_chain
from packages.db.session import tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.get("/audit/events")
async def audit_events(
    request: Request, cursor: str = "", limit: int = 50
) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "auditor_ppdp"})
    )):
        return err
    page_size = min(max(1, limit), 200)
    params: dict[str, Any] = {"limit": page_size + 1}
    if cursor:
        try:
            params["cursor"] = datetime.fromisoformat(cursor)
        except ValueError:
            return _error(400, "invalid_cursor", "Cursor tidak valid.")
        query = text(
            "SELECT id, occurred_at, request_id, key_prefix, "
            "policy_version, action, provider, zdr_flag, "
            "entity_counts_json, latency_ms, status_code, "
            "prev_hash, record_hash FROM audit_events "
            "WHERE occurred_at < :cursor "
            "ORDER BY occurred_at DESC LIMIT :limit"
        )
    else:
        query = text(
            "SELECT id, occurred_at, request_id, key_prefix, "
            "policy_version, action, provider, zdr_flag, "
            "entity_counts_json, latency_ms, status_code, "
            "prev_hash, record_hash FROM audit_events "
            "ORDER BY occurred_at DESC LIMIT :limit"
        )
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        rows = (await session.execute(query, params)).mappings().all()
    items = [_jsonable(dict(r)) for r in rows[:page_size]]
    next_cursor = (
        items[-1]["occurred_at"] if len(rows) > page_size and items else None
    )
    return JSONResponse(
        content={"events": items, "next_cursor": next_cursor}
    )


@router.post("/audit/verify-chain")
async def verify_audit_chain(request: Request) -> JSONResponse:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "auditor_ppdp"})
    )):
        return err
    result = await _verify_chain_db(request, principal.tenant_id)
    return JSONResponse(content=result)


class DailyDigestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.post("/audit/daily-digest")
async def audit_daily_digest(
    payload: DailyDigestRequest, request: Request
) -> JSONResponse:
    """Ekspor root digest harian bertanda tangan untuk storage WORM."""
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "auditor_ppdp"})
    )):
        return err
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT record_hash FROM audit_events "
                    "WHERE occurred_at >= CAST(:day AS date) "
                    "AND occurred_at < CAST(:day AS date) + interval '1 day' "
                    "ORDER BY chain_seq ASC, occurred_at ASC"
                ),
                {"day": datetime.strptime(payload.date, "%Y-%m-%d").date()},
            )
        ).mappings().all()
    digest = daily_root_digest(
        request.app.state.audit.signing_key, principal.tenant_id,
        payload.date, [str(r["record_hash"]) for r in rows])
    return JSONResponse(content=digest)


async def _verify_chain_db(
    request: Request, tenant_id: str
) -> dict[str, Any]:
    async with tenant_session(
        _engine(request), uuid.UUID(tenant_id)
    ) as session:
        rows = (
            await session.execute(
                text(
                    "SELECT tenant_id, occurred_at, request_id, key_prefix, "
                    "key_id, policy_version, action, provider, zdr_flag, "
                    "entity_counts_json, latency_ms, tokens_in, tokens_out, "
                    "status_code, prev_hash, record_hash FROM audit_events "
                    "ORDER BY chain_seq ASC, occurred_at ASC"
                )
            )
        ).mappings().all()
    records = []
    for row in rows:
        metadata = {
            "tenant_id": str(row["tenant_id"]),
            "occurred_at": row["occurred_at"].isoformat().replace(
                "+00:00", "Z"
            ),
            "request_id": row["request_id"],
            "key_prefix": row["key_prefix"],
            "key_id": str(row["key_id"]) if row["key_id"] else None,
            "policy_id": row["policy_version"],
            "action": row["action"],
            "provider": row["provider"],
            "zdr_flag": bool(row["zdr_flag"]),
            "entity_counts": row["entity_counts_json"],
            "latency_ms": row["latency_ms"],
            "tokens_in": row["tokens_in"],
            "tokens_out": row["tokens_out"],
            "status_code": row["status_code"],
        }
        records.append((row["prev_hash"], row["record_hash"], metadata))
    valid = verify_chain(
        request.app.state.audit.signing_key, records
    )
    return {"valid": valid, "records_checked": len(records)}
