"""Tes UI Control Plane v1.2: aset, CSP, traversal, static check."""

from __future__ import annotations

from pathlib import Path
from typing import Any

STATIC = Path(__file__).resolve().parents[2] / "apps/control_plane/static"

ASSETS = [
    ("css/tokens.css", "text/css"),
    ("css/base.css", "text/css"),
    ("css/layout.css", "text/css"),
    ("css/components.css", "text/css"),
    ("css/pages.css", "text/css"),
    ("js/main.js", "application/javascript"),
    ("js/router.js", "application/javascript"),
    ("js/api.js", "application/javascript"),
    ("js/state.js", "application/javascript"),
    ("js/dom.js", "application/javascript"),
    ("js/icons.js", "application/javascript"),
    ("js/qr.js", "application/javascript"),
    ("js/labels.js", "application/javascript"),
    ("js/components/ui.js", "application/javascript"),
    ("js/components/chain.js", "application/javascript"),
    ("js/pages/auth.js", "application/javascript"),
    ("js/pages/overview.js", "application/javascript"),
    ("js/pages/keys.js", "application/javascript"),
    ("js/pages/policies.js", "application/javascript"),
    ("js/pages/upstreams.js", "application/javascript"),
    ("js/pages/audit.js", "application/javascript"),
    ("js/pages/compliance.js", "application/javascript"),
    ("js/pages/incidents.js", "application/javascript"),
    ("js/pages/team.js", "application/javascript"),
    ("fonts/public-sans-var.woff2", "font/woff2"),
    ("fonts/jetbrains-mono-400.woff2", "font/woff2"),
    ("fonts/OFL-PublicSans.txt", "text/plain"),
]


def test_dashboard_html_dan_aset_200_mime_csp(make_gateway: Any) -> None:
    client, _, _ = make_gateway()
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    csp = page.headers.get("content-security-policy", "")
    for directive in (
        "default-src 'self'", "script-src 'self'", "style-src 'self'",
        "font-src 'self'", "frame-ancestors 'none'",
    ):
        assert directive in csp
    assert "unsafe-inline" not in csp
    assert page.headers.get("cache-control") == "no-store"
    assert "set-cookie" not in page.headers
    for path, mime in ASSETS:
        res = client.get(f"/dashboard/assets/{path}")
        assert res.status_code == 200, path
        assert mime in res.headers["content-type"], path
        assert res.headers.get("x-content-type-options") == "nosniff"


def test_dashboard_asset_traversal_ditolak(make_gateway: Any) -> None:
    client, _, _ = make_gateway()
    for path in (
        "/dashboard/assets/../dashboard.py",
        "/dashboard/assets/%2e%2e/dashboard.py",
        "/dashboard/assets/css/../../dashboard.py",
        "/dashboard/assets/....//....//etc/passwd",
        "/dashboard/assets/js/%2e%2e/%2e%2e/dashboard.py",
        "/dashboard/assets/tidak-ada.js",
        "/dashboard/assets/css/tokens.exe",
    ):
        res = client.get(path)
        assert res.status_code in (400, 404), (path, res.status_code)
        assert "APIRouter" not in res.text


def test_static_tanpa_cdn_inline_innerhtml() -> None:
    files = [
        p for p in STATIC.rglob("*")
        if p.suffix in (".html", ".css", ".js") and p.name != "qr.js"
    ]
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "innerHTML" not in text, path
        assert "onclick=" not in text, path
        assert "javascript:" not in text.lower(), path
        assert "document.write" not in text, path
        assert "localStorage.setItem(\"pdp" not in text or "pdp_theme" in text
        for cdn in (
            "fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net",
            "unpkg.com", "cdnjs.cloudflare.com", "google-analytics",
            "api.qrserver.com", "chart.googleapis.com",
        ):
            assert cdn not in text, (path, cdn)
        # Tidak ada src/href eksternal dan tidak ada fetch ke origin lain.
        for marker in ('src="http', "src='http", 'href="http',
                       "href='http", 'fetch("http', "fetch('http",
                       "@import url(http", "@import url('http"):
            assert marker not in text, (path, marker)
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "<script>" not in html
    assert "<style" not in html
    assert 'style="' not in html


def test_token_tidak_di_localstorage_dan_qr_lokal() -> None:
    state_js = (STATIC / "js/state.js").read_text(encoding="utf-8")
    assert "localStorage.setItem" not in state_js
    assert "localStorage.getItem" not in state_js
    assert "sessionStorage" in state_js
    auth_js = (STATIC / "js/pages/auth.js").read_text(encoding="utf-8")
    assert "qrSvg(data.otpauth_uri)" in auth_js
    qr_js = (STATIC / "js/qr.js").read_text(encoding="utf-8")
    assert "Kazuhiko Arase" in qr_js
    assert (STATIC / "js/LICENSE-qrcode.txt").exists()
    assert (STATIC / "fonts/OFL-PublicSans.txt").exists()
    assert (STATIC / "fonts/OFL-JetBrainsMono.txt").exists()


def test_kontrak_field_ui_sesuai_schema_backend() -> None:
    """Field yang dikirim UI harus persis field schema Pydantic backend."""
    common = (
        Path(__file__).resolve().parents[2]
        / "apps/control_plane/routers/common.py"
    ).read_text(encoding="utf-8")
    js = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (STATIC / "js").rglob("*.js") if p.name != "qr.js"
    )
    for field_name in (
        "tenant_name", "totp_code", "refresh_token", "rpm_limit",
        "daily_token_cap", "policy_id", "scopes", "zdr_verified",
        "dpa_ref", "data_residency", "summary_meta", "severity",
    ):
        assert field_name in common, field_name
        assert field_name in js, field_name
    for endpoint in (
        "/admin/v1/auth/login", "/admin/v1/auth/register",
        "/admin/v1/auth/mfa/setup", "/admin/v1/auth/mfa/verify",
        "/admin/v1/auth/me", "/admin/v1/auth/logout",
        "/admin/v1/api-keys", "/admin/v1/policies",
        "/admin/v1/upstream-configs", "/admin/v1/audit/events",
        "/admin/v1/audit/verify-chain", "/admin/v1/audit/daily-digest",
        "/admin/v1/compliance/dpia-export", "/admin/v1/compliance/ropa-export",
        "/admin/v1/incidents", "/admin/v1/users",
    ):
        assert endpoint in js, endpoint


def test_label_hasil_audit_memakai_action_backend() -> None:
    from typing import get_args

    from packages.domain.audit import AuditRecord

    js = "\n".join(
        (STATIC / "js" / name).read_text(encoding="utf-8")
        for name in ("labels.js", "pages/compliance.js")
    )
    for action in get_args(AuditRecord.model_fields["action"].annotation):
        assert action in js, action
