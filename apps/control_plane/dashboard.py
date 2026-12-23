"""Dashboard Control Plane: SPA modular Vanilla ES Modules, tanpa CDN.

Aset statis disajikan dari apps/control_plane/static lewat allowlist
ekstensi dan pemeriksaan resolve path ketat anti traversal. HTML dan
aset memakai cache-control no-store dari middleware keamanan. Data
tenant tidak pernah dirender server-side; JS menampilkan hasil API
lewat textContent. CSP ketat tanpa unsafe-inline tetap berlaku.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse, HTMLResponse, Response

router = APIRouter(tags=["dashboard"])

_STATIC = Path(__file__).resolve().parent / "static"
_MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
}


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard() -> FileResponse:
    return FileResponse(
        _STATIC / "index.html", media_type=_MEDIA_TYPES[".html"]
    )


@router.get("/dashboard/assets/{asset_path:path}")
async def dashboard_asset(asset_path: str) -> Response:
    if (
        not asset_path
        or asset_path.startswith(("/", "\\"))
        or ".." in Path(asset_path).parts
        or "\\" in asset_path
        or "\x00" in asset_path
    ):
        return Response(status_code=404)
    candidate = (_STATIC / asset_path).resolve()
    try:
        candidate.relative_to(_STATIC.resolve())
    except ValueError:
        return Response(status_code=404)
    media_type = _MEDIA_TYPES.get(candidate.suffix.lower())
    if media_type is None or not candidate.is_file():
        return Response(status_code=404)
    return FileResponse(candidate, media_type=media_type)
