"""Health check tanpa membocorkan versi atau detail konfigurasi."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str


@router.get("/health/live", response_model=HealthResponse)
async def live() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=HealthResponse)
async def ready(request: Request) -> JSONResponse:
    state = request.app.state
    checks_ok = (
        getattr(state, "policy", None) is not None
        and getattr(state, "detector", None) is not None
        and state.settings.auth_configured
        and not state.audit.queue_full
    )
    if checks_ok and state.settings.database_url:
        checks_ok = getattr(state, "db_engine", None) is not None
    if checks_ok and state.settings.tokenize_vault_required:
        checks_ok = getattr(state, "token_vault", None) is not None
    if not checks_ok:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return JSONResponse(status_code=200, content={"status": "ready"})
