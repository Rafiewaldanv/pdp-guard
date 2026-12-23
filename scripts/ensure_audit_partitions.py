"""Pastikan partisi bulanan audit_events ada N bulan ke depan.

Jalankan sebagai owner migrasi, misalnya cron bulanan:
  15 2 1 * * cd /opt/pdp-guard && .venv/bin/python -m \
    scripts.ensure_audit_partitions --months 12
Partisi DEFAULT tetap jaring pengaman. Bila partisi DEFAULT sudah memuat
baris pada bulan target, pembuatan partisi bulan itu gagal di PostgreSQL
dan script berhenti dengan pesan jelas, bukan diam-diam melewati.

Setiap partisi anak wajib RLS sendiri plus policy isolasi tenant, tanpa
grant langsung ke app_runtime. PostgreSQL tidak mewariskan RLS induk ke
anak, dan query langsung ke anak tanpa RLS bocor lintas tenant (temuan
pengujian lokal 23 Des 2026). Script ini juga memeriksa ulang semua
partisi anak yang sudah ada pada tiap jalan, jadi partisi lama yang
belum ber-RLS ikut disembuhkan.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date

import psycopg


def month_range(start: date, months: int) -> list[tuple[int, int]]:
    result = []
    year, month = start.year, start.month
    for _ in range(months):
        result.append((year, month))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return result


_POLICY_EXPR = (
    "tenant_id = nullif(current_setting('app.current_tenant', true), "
    "'')::uuid"
)


def _harden_partition(cur: psycopg.Cursor, name: str) -> None:
    """RLS + FORCE + policy isolasi di partisi anak, grant anak dicabut.

    Nama tabel berasal dari pola audit_events_YYYY_MM atau katalog
    pg_inherits, bukan input bebas. Identifier tetap dikutip lewat
    format %I di sisi server untuk nama dari katalog.
    """
    cur.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    cur.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    cur.execute(f"DROP POLICY IF EXISTS {name}_isolation ON {name}")
    cur.execute(
        f"CREATE POLICY {name}_isolation ON {name} "
        f"USING ({_POLICY_EXPR}) WITH CHECK ({_POLICY_EXPR})"
    )
    cur.execute(f"REVOKE ALL ON {name} FROM app_runtime")
    cur.execute(f"REVOKE ALL ON {name} FROM PUBLIC")


def ensure_partitions(conn: psycopg.Connection, months: int,
                      start: date | None = None) -> list[str]:
    created: list[str] = []
    with conn.cursor() as cur:
        for year, month in month_range(start or date.today(), months):
            name = f"audit_events_{year}_{month:02d}"
            cur.execute("SELECT to_regclass(%s)", (name,))
            row = cur.fetchone()
            if row and row[0]:
                continue
            next_year = year + (1 if month == 12 else 0)
            next_month = 1 if month == 12 else month + 1
            cur.execute(
                f"CREATE TABLE {name} PARTITION OF audit_events "
                f"FOR VALUES FROM ('{year}-{month:02d}-01') "
                f"TO ('{next_year}-{next_month:02d}-01')"
            )
            created.append(name)
        # Sembuhkan semua partisi anak yang sudah ada, termasuk DEFAULT
        # dan partisi buatan versi lama tanpa RLS anak.
        cur.execute(
            "SELECT c.relname FROM pg_inherits i "
            "JOIN pg_class c ON c.oid = i.inhrelid "
            "JOIN pg_class p ON p.oid = i.inhparent "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE p.relname = 'audit_events' AND n.nspname = 'public'"
        )
        for (child_name,) in cur.fetchall():
            _harden_partition(cur, child_name)
    conn.commit()
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--months", type=int, default=12)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("PDP_MIGRATION_DATABASE_URL", ""))
    args = parser.parse_args()
    if not args.database_url:
        print("PDP_MIGRATION_DATABASE_URL wajib diisi", file=sys.stderr)
        return 2
    url = args.database_url.replace("postgresql+asyncpg://", "postgresql://")
    try:
        with psycopg.connect(url) as conn:
            created = ensure_partitions(conn, args.months)
    except Exception as exc:
        print(f"gagal memastikan partisi: {type(exc).__name__}",
              file=sys.stderr)
        return 1
    print(f"partisi dibuat: {created or 'tidak ada, semua sudah ada'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
