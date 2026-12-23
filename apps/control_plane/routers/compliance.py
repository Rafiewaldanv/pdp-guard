"""Ekspor bukti DPIA dan ROPA."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy import text

from apps.control_plane.reporting import (
    dpia_bundle,
    dpia_pdf,
    ropa_rows,
    rows_to_csv,
)
from apps.control_plane.routers.common import (
    ExportRequest,
    _audit_summary,
    _engine,
    _jsonable,
    _principal,
    _require_db,
    _require_role,
    _upstream_rows,
)
from packages.db.session import tenant_session

router = APIRouter(prefix="/admin/v1", tags=["control-plane"])




async def _tenant_dict(
    request: Request, tenant_id: str
) -> dict[str, Any]:
    async with tenant_session(
        _engine(request), uuid.UUID(tenant_id)
    ) as session:
        row = (
            await session.execute(
                text(
                    "SELECT id, name, region_policy, status FROM tenants "
                    "WHERE id = :id"
                ),
                {"id": tenant_id},
            )
        ).mappings().first()
    return _jsonable(dict(row)) if row else {"id": tenant_id}


@router.post("/compliance/dpia-export", response_model=None)
async def dpia_export(
    payload: ExportRequest, request: Request
) -> Response:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "auditor_ppdp"})
    )):
        return err
    tenant = await _tenant_dict(request, principal.tenant_id)
    upstreams = await _upstream_rows(request, principal.tenant_id)
    async with tenant_session(
        _engine(request), uuid.UUID(principal.tenant_id)
    ) as session:
        policy_rows = (
            await session.execute(
                text(
                    "SELECT policy_key, version, mode, status FROM policies "
                    "ORDER BY version DESC"
                )
            )
        ).mappings().all()
    bundle = dpia_bundle(
        tenant,
        [_jsonable(dict(r)) for r in policy_rows],
        upstreams,
        await _audit_summary(request, principal.tenant_id),
    )
    if payload.format == "pdf":
        return Response(
            content=dpia_pdf(bundle), media_type="application/pdf",
            headers={
                "content-disposition": "attachment; filename=dpia-bundle.pdf"
            },
        )
    if payload.format == "csv":
        return PlainTextResponse(
            rows_to_csv(ropa_rows(tenant, upstreams)),
            media_type="text/csv",
        )
    return JSONResponse(content=bundle)


@router.post("/compliance/ropa-export", response_model=None)
async def ropa_export(
    payload: ExportRequest, request: Request
) -> Response:
    if (err := _require_db(request)) is not None:
        return err
    principal = _principal(request)
    if isinstance(principal, JSONResponse):
        return principal
    if (err := _require_role(
        principal, frozenset({"owner", "admin", "auditor_ppdp"})
    )):
        return err
    tenant = await _tenant_dict(request, principal.tenant_id)
    upstreams = await _upstream_rows(request, principal.tenant_id)
    rows = ropa_rows(tenant, upstreams)
    if payload.format == "csv":
        return PlainTextResponse(rows_to_csv(rows), media_type="text/csv")
    return JSONResponse(content={"ropa": rows})
