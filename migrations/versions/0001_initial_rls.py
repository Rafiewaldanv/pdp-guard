"""Skema awal multi-tenant dengan RLS, partisi audit, dan role runtime.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

from __future__ import annotations

import os

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "users",
    "api_keys",
    "upstream_configs",
    "policies",
    "audit_events",
    "incident_reports",
    "refresh_tokens",
)

DDL = """
CREATE TABLE tenants (
    id UUID PRIMARY KEY,
    name VARCHAR(256) NOT NULL,
    region_policy VARCHAR(64) NOT NULL DEFAULT 'id_only',
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE policies (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    policy_key VARCHAR(128) NOT NULL,
    version INTEGER NOT NULL,
    mode VARCHAR(16) NOT NULL DEFAULT 'shadow',
    status VARCHAR(16) NOT NULL DEFAULT 'shadow',
    rules_json JSONB NOT NULL,
    approved_by UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, policy_key, version)
);
CREATE INDEX ix_policies_tenant_key_version
    ON policies (tenant_id, policy_key, version);
CREATE TABLE users (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(32) NOT NULL,
    mfa_secret_enc BYTEA,
    mfa_enabled BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_users_tenant_email ON users (tenant_id, email);
CREATE TABLE api_keys (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    key_prefix VARCHAR(32) NOT NULL UNIQUE,
    key_hash VARCHAR(128) NOT NULL,
    policy_id UUID REFERENCES policies(id),
    scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
    rpm_limit INTEGER NOT NULL DEFAULT 600,
    daily_token_cap BIGINT NOT NULL DEFAULT 0,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_api_keys_tenant_prefix ON api_keys (tenant_id, key_prefix);
CREATE TABLE upstream_configs (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    provider VARCHAR(64) NOT NULL,
    base_url_allowlisted VARCHAR(512) NOT NULL,
    api_key_enc BYTEA,
    dek_enc BYTEA,
    zdr_verified BOOLEAN NOT NULL DEFAULT false,
    dpa_ref VARCHAR(256),
    data_residency VARCHAR(64) NOT NULL DEFAULT 'unknown',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_upstream_tenant_provider
    ON upstream_configs (tenant_id, provider);
CREATE TABLE audit_events (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    request_id VARCHAR(64) NOT NULL,
    key_id UUID,
    key_prefix VARCHAR(32) NOT NULL DEFAULT '',
    policy_version VARCHAR(128) NOT NULL,
    action VARCHAR(32) NOT NULL,
    provider VARCHAR(64) NOT NULL,
    zdr_flag BOOLEAN NOT NULL DEFAULT false,
    entity_counts_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    status_code INTEGER NOT NULL,
    prev_hash VARCHAR(64) NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    PRIMARY KEY (id, occurred_at)
) PARTITION BY RANGE (occurred_at);
CREATE INDEX ix_audit_tenant_time ON audit_events (tenant_id, occurred_at);
CREATE TABLE audit_events_default PARTITION OF audit_events DEFAULT;
CREATE TABLE incident_reports (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    detected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deadline_at TIMESTAMPTZ NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'high',
    summary_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_incidents_tenant_time ON incident_reports (tenant_id, detected_at);
CREATE TABLE refresh_tokens (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    user_id UUID NOT NULL REFERENCES users(id),
    token_hash VARCHAR(128) NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_refresh_tenant_user ON refresh_tokens (tenant_id, user_id);
"""


def _partition_rls_sql(name: str) -> list[str]:
    """RLS wajib di tiap partisi anak.

    PostgreSQL tidak mewariskan RLS dan policy induk ke partisi anak.
    Query langsung ke partisi anak tanpa RLS sendiri bocor lintas tenant
    (temuan pengujian lokal Rafie 23 Des 2026). FORCE membuat owner
    tabel pun tunduk policy, bukan hanya app_runtime.
    """
    return [
        f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY;",
        f"CREATE POLICY {name}_isolation ON {name} "
        "USING (tenant_id = "
        "nullif(current_setting('app.current_tenant', true), '')::uuid) "
        "WITH CHECK (tenant_id = "
        "nullif(current_setting('app.current_tenant', true), '')::uuid);",
    ]


def _partitions_sql() -> str:
    statements = _partition_rls_sql("audit_events_default")
    for year in range(2026, 2031):
        for month in range(1, 13):
            next_year = year + (1 if month == 12 else 0)
            next_month = 1 if month == 12 else month + 1
            name = f"audit_events_{year}_{month:02d}"
            statements.append(
                f"CREATE TABLE {name} PARTITION OF audit_events "
                f"FOR VALUES FROM ('{year}-{month:02d}-01') "
                f"TO ('{next_year}-{next_month:02d}-01');"
            )
            statements.extend(_partition_rls_sql(name))
    return "\n".join(statements)


def _rls_sql() -> str:
    statements = [
        "ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;",
        "CREATE POLICY tenants_isolation ON tenants "
        "USING (id = nullif(current_setting('app.current_tenant', true), '')::uuid) "
        "WITH CHECK (id = "
        "nullif(current_setting('app.current_tenant', true), '')::uuid);",
    ]
    for table in TENANT_TABLES:
        statements.append(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        if table == "audit_events":
            statements.append(
                "ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;")
        statements.append(
            f"CREATE POLICY {table}_isolation ON {table} "
            "USING (tenant_id = "
            "nullif(current_setting('app.current_tenant', true), '')::uuid) "
            "WITH CHECK (tenant_id = "
            "nullif(current_setting('app.current_tenant', true), '')::uuid);"
        )
    return "\n".join(statements)


def _roles_and_grants_sql() -> str:
    password = os.environ.get("PDP_APP_RUNTIME_PASSWORD", "")
    # Password role hanya dari environment operator saat migrasi. Bila kosong,
    # role dibuat NOLOGIN dan operator wajib mengaktifkan login sendiri.
    if password:
        escaped = password.replace("'", "''")
        create_role = (
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_runtime') THEN "
            f"CREATE ROLE app_runtime LOGIN PASSWORD '{escaped}' "
            "NOSUPERUSER NOBYPASSRLS; "
            "END IF; END $$;"
        )
    else:
        create_role = (
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_runtime') THEN "
            "CREATE ROLE app_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS; "
            "END IF; END $$;"
        )
    grants = [
        create_role,
        "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;",
        "GRANT SELECT, INSERT, UPDATE ON tenants TO app_runtime;",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON users, api_keys, "
        "upstream_configs, policies, incident_reports, refresh_tokens "
        "TO app_runtime;",
        # Audit append-only untuk runtime: tanpa UPDATE dan DELETE.
        # Grant hanya di tabel induk. Insert lewat induk tetap ter-routing
        # ke partisi tanpa grant anak (terbukti di PostgreSQL 16), dan
        # query langsung ke partisi anak ditolak permission denied.
        # RLS di tiap partisi anak adalah lapis kedua bila grant anak
        # suatu hari diberikan lagi oleh operator.
        "GRANT SELECT, INSERT ON audit_events TO app_runtime;",
    ]
    return "\n".join(grants)


LOOKUP_FUNCTIONS = """
CREATE OR REPLACE FUNCTION pdp_lookup_api_key(p_prefix TEXT)
RETURNS TABLE (
    key_id UUID, tenant_id UUID, key_hash TEXT, policy_id UUID,
    rpm_limit INTEGER, daily_token_cap BIGINT, revoked_at TIMESTAMPTZ
)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, key_hash, policy_id, rpm_limit,
           daily_token_cap, revoked_at
    FROM api_keys WHERE key_prefix = p_prefix
$$;
CREATE OR REPLACE FUNCTION pdp_lookup_user_by_email(p_email TEXT)
RETURNS TABLE (
    user_id UUID, tenant_id UUID, password_hash TEXT, role TEXT,
    mfa_secret_enc BYTEA, mfa_enabled BOOLEAN
)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, password_hash, role, mfa_secret_enc, mfa_enabled
    FROM users WHERE email = p_email
$$;
CREATE OR REPLACE FUNCTION pdp_lookup_refresh_token(p_hash TEXT)
RETURNS TABLE (
    token_id UUID, tenant_id UUID, user_id UUID,
    expires_at TIMESTAMPTZ, revoked_at TIMESTAMPTZ
)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
    SELECT id, tenant_id, user_id, expires_at, revoked_at
    FROM refresh_tokens WHERE token_hash = p_hash
$$;
REVOKE ALL ON FUNCTION pdp_lookup_api_key(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION pdp_lookup_user_by_email(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION pdp_lookup_refresh_token(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION pdp_lookup_api_key(TEXT) TO app_runtime;
GRANT EXECUTE ON FUNCTION pdp_lookup_user_by_email(TEXT) TO app_runtime;
GRANT EXECUTE ON FUNCTION pdp_lookup_refresh_token(TEXT) TO app_runtime;
"""


def upgrade() -> None:
    op.execute(DDL)
    op.execute(_partitions_sql())
    op.execute(_rls_sql())
    op.execute(_roles_and_grants_sql())
    op.execute(LOOKUP_FUNCTIONS)


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION IF EXISTS pdp_lookup_api_key(TEXT);"
        "DROP FUNCTION IF EXISTS pdp_lookup_user_by_email(TEXT);"
        "DROP FUNCTION IF EXISTS pdp_lookup_refresh_token(TEXT);"
    )
    for table in (
        "refresh_tokens", "incident_reports", "audit_events",
        "upstream_configs", "api_keys", "users", "policies", "tenants",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE;")
