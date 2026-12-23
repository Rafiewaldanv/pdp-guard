"""Insiden dan paket ekspor 3 x 24 jam."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from apps.control_plane.reporting import (
    incident_bundle,
)
from apps.control_plane.routers.common import (
    CreateIncidentRequest,
    _audit_summary,
    _engine,
    _error,
    _jsonable,
    _principal,
    _require_db,
    _require_role,
)
from packages.db.session import tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])


@router.post("/incidents", status_code=201)
async def create_incident(
    payload: CreateIncidentRequest, request: Request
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
    incident_id = uuid.uuid4()
    detected = datetime.now(UTC)
    deadline = detected + timedelta(hours=72)
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        await session.execute(
            text(
                "INSERT INTO incident_reports (id, tenant_id, detected_at, "
                "deadline_at, severity, summary_meta, status) VALUES "
                "(:id, :tenant_id, :detected_at, :deadline_at, :severity, "
                "CAST(:summary AS jsonb), 'open')"
            ),
            {
                "id": str(incident_id),
                "tenant_id": principal.tenant_id,
                "detected_at": detected,
                "deadline_at": deadline,
                "severity": payload.severity,
                "summary": json.dumps(payload.summary_meta),
            },
        )
    return JSONResponse(
        status_code=201,
        content={
            "id": str(incident_id),
            "detected_at": detected.isoformat(),
            "deadline_at": deadline.isoformat(),
            "severity": payload.severity,
            "status": "open",
        },
    )


@router.get("/incidents")
async def list_incidents(request: Request) -> JSONResponse:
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
                    "SELECT id, detected_at, deadline_at, severity, "
                    "summary_meta, status FROM incident_reports "
                    "ORDER BY detected_at DESC"
                )
            )
        ).mappings().all()
    return JSONResponse(
        content={"incidents": [_jsonable(dict(r)) for r in rows]}
    )


@router.post("/incidents/{incident_id}/export-bundle")
async def incident_export(
    incident_id: str, request: Request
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
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, detected_at, deadline_at, severity, "
                    "summary_meta, status FROM incident_reports "
                    "WHERE id = :id"
                ),
                {"id": incident_id},
            )
        ).mappings().first()
    if row is None:
        request.app.state.alerts.record(
            "bola_probe", tenant_id=principal.tenant_id
        )
        return _error(404, "not_found", "Insiden tidak ditemukan.")
    bundle = incident_bundle(
        _jsonable(dict(row)),
        await _audit_summary(request, principal.tenant_id),
    )
    return JSONResponse(content=bundle)
