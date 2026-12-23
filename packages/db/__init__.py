"""Lapisan database PostgreSQL multi-tenant dengan RLS.

- Semua tabel tenant memakai tenant_id UUID dan indeks komposit.
- Row-Level Security aktif dengan kebijakan USING dan WITH CHECK.
- Role runtime app_runtime bukan superuser dan bukan table owner.
- Konteks tenant dipasang transaction-local lewat set_config(..., true).
- Tabel audit_events hanya metadata, runtime hanya INSERT dan SELECT.
- Lookup lintas tenant sebelum auth hanya lewat fungsi SECURITY DEFINER
  sempit: pdp_lookup_api_key, pdp_lookup_user_by_email, dan
  pdp_lookup_refresh_token.
"""

from packages.db.models import TENANT_TABLES, Base
from packages.db.session import build_engine, plain_session, tenant_session

__all__ = [
    "TENANT_TABLES",
    "Base",
    "build_engine",
    "plain_session",
    "tenant_session",
]
