"""RLS di semua partisi anak audit_events dan cabut grant langsung anak.

Revision ID: 0003
Revises: 0002

Temuan pengujian lokal Rafie 23 Desember 2026: PostgreSQL tidak
mewariskan RLS dan policy tabel induk berpartisi ke partisi anak, dan
app_runtime memegang grant SELECT/INSERT langsung di 240 partisi anak.
Query langsung ke partisi anak karena itu bocor lintas tenant walau
query ke induk terisolasi.

Perbaikan dua lapis untuk database yang sudah terpasang:
1. ENABLE + FORCE ROW LEVEL SECURITY dan policy isolasi tenant di
   setiap partisi anak audit_events, termasuk DEFAULT.
2. REVOKE semua grant langsung app_runtime dan PUBLIC di partisi anak.
   Insert lewat tabel induk tetap ter-routing ke partisi tanpa grant
   anak, terbukti di PostgreSQL 16, jadi jalur tulis audit tidak putus.
   Query langsung ke partisi anak ditolak permission denied, dan bila
   operator suatu hari memberi grant anak lagi, RLS anak tetap
   mengisolasi per tenant.
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Kutip tunggal digandakan karena ekspresi hidup di dalam string
# format pada blok DO, bukan SQL tingkat atas.
_POLICY_EXPR = (
    "tenant_id = nullif(current_setting(''app.current_tenant'', true), "
    "'''')::uuid"
)

UPGRADE_SQL = f"""
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;
DO $$
DECLARE
    child record;
BEGIN
    FOR child IN
        SELECT c.relname AS name
        FROM pg_inherits i
        JOIN pg_class c ON c.oid = i.inhrelid
        JOIN pg_class p ON p.oid = i.inhparent
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE p.relname = 'audit_events' AND n.nspname = 'public'
    LOOP
        EXECUTE 'ALTER TABLE ' || quote_ident(child.name)
            || ' ENABLE ROW LEVEL SECURITY';
        EXECUTE 'ALTER TABLE ' || quote_ident(child.name)
            || ' FORCE ROW LEVEL SECURITY';
        EXECUTE 'DROP POLICY IF EXISTS '
            || quote_ident(child.name || '_isolation')
            || ' ON ' || quote_ident(child.name);
        EXECUTE 'CREATE POLICY '
            || quote_ident(child.name || '_isolation')
            || ' ON ' || quote_ident(child.name)
            || ' USING ({_POLICY_EXPR}) WITH CHECK ({_POLICY_EXPR})';
        EXECUTE 'REVOKE ALL ON ' || quote_ident(child.name)
            || ' FROM app_runtime';
        EXECUTE 'REVOKE ALL ON ' || quote_ident(child.name)
            || ' FROM PUBLIC';
    END LOOP;
END $$;
"""

# Downgrade mengembalikan keadaan sebelum 0003. Itu membuka kembali
# celah query langsung ke partisi anak, jadi hanya untuk rollback
# darurat yang disadari operator, bukan keadaan normal.
DOWNGRADE_SQL = """
ALTER TABLE audit_events NO FORCE ROW LEVEL SECURITY;
DO $$
DECLARE
    child record;
BEGIN
    FOR child IN
        SELECT c.relname AS name
        FROM pg_inherits i
        JOIN pg_class c ON c.oid = i.inhrelid
        JOIN pg_class p ON p.oid = i.inhparent
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE p.relname = 'audit_events' AND n.nspname = 'public'
    LOOP
        EXECUTE 'DROP POLICY IF EXISTS '
            || quote_ident(child.name || '_isolation')
            || ' ON ' || quote_ident(child.name);
        EXECUTE 'ALTER TABLE ' || quote_ident(child.name)
            || ' NO FORCE ROW LEVEL SECURITY';
        EXECUTE 'ALTER TABLE ' || quote_ident(child.name)
            || ' DISABLE ROW LEVEL SECURITY';
        EXECUTE 'GRANT SELECT, INSERT ON ' || quote_ident(child.name)
            || ' TO app_runtime';
    END LOOP;
END $$;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
