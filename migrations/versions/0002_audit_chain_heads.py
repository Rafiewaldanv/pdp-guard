"""Audit chain heads, chain_seq, dan partisi masa depan.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE audit_chain_heads (
        tenant_id UUID PRIMARY KEY REFERENCES tenants(id),
        last_hash VARCHAR(64) NOT NULL,
        next_seq BIGINT NOT NULL DEFAULT 1,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    );
    ALTER TABLE audit_chain_heads ENABLE ROW LEVEL SECURITY;
    CREATE POLICY audit_chain_heads_isolation ON audit_chain_heads
        USING (tenant_id =
            nullif(current_setting('app.current_tenant', true), '')::uuid)
        WITH CHECK (tenant_id =
            nullif(current_setting('app.current_tenant', true), '')::uuid);
    GRANT SELECT, INSERT, UPDATE ON audit_chain_heads TO app_runtime;
    ALTER TABLE audit_events ADD COLUMN chain_seq BIGINT NOT NULL DEFAULT 0;
    CREATE UNIQUE INDEX ix_audit_tenant_seq
        ON audit_events (tenant_id, chain_seq, occurred_at)
        WHERE chain_seq > 0;
    """)
    # Partisi bulanan 2031 sampai 2035 di depan. Partisi DEFAULT dari
    # migrasi 0001 tetap menjadi jaring pengaman di luar rentang ini,
    # dan scripts/ensure_audit_partitions.py memperpanjang rentang.
    statements = []
    for year in range(2031, 2036):
        for month in range(1, 13):
            next_year = year + (1 if month == 12 else 0)
            next_month = 1 if month == 12 else month + 1
            name = f"audit_events_{year}_{month:02d}"
            statements.append(
                f"CREATE TABLE IF NOT EXISTS {name} "
                "PARTITION OF audit_events "
                f"FOR VALUES FROM ('{year}-{month:02d}-01') "
                f"TO ('{next_year}-{next_month:02d}-01');"
            )
            # RLS sendiri di partisi anak, tanpa grant langsung ke
            # app_runtime. Lihat catatan di migrasi 0001 dan 0003.
            statements.append(
                f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;")
            statements.append(
                f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY;")
            statements.append(
                f"DROP POLICY IF EXISTS {name}_isolation ON {name};")
            statements.append(
                f"CREATE POLICY {name}_isolation ON {name} "
                "USING (tenant_id = nullif("
                "current_setting('app.current_tenant', true), '')::uuid) "
                "WITH CHECK (tenant_id = nullif("
                "current_setting('app.current_tenant', true), '')::uuid);")
            statements.append(
                f"REVOKE ALL ON {name} FROM app_runtime;")
    op.execute("\n".join(statements))


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_audit_tenant_seq;")
    op.execute("ALTER TABLE audit_events DROP COLUMN IF EXISTS chain_seq;")
    op.execute("DROP TABLE IF EXISTS audit_chain_heads;")
