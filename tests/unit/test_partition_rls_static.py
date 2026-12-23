"""Tes statis: migrasi dan script partisi tidak boleh tanpa RLS anak.

Menolak regresi temuan 23 Des 2026 di level teks, melengkapi tes
integrasi PostgreSQL nyata. Partisi anak audit wajib ENABLE + FORCE
RLS, policy isolasi, dan tanpa grant langsung ke app_runtime.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_migrasi_partisi_anak_wajib_rls_tanpa_grant_anak() -> None:
    m1 = _read("migrations/versions/0001_initial_rls.py")
    m2 = _read("migrations/versions/0002_audit_chain_heads.py")
    m3 = _read("migrations/versions/0003_audit_partition_rls.py")
    ensure = _read("scripts/ensure_audit_partitions.py")
    for source in (m1, m2, m3, ensure):
        assert "ENABLE ROW LEVEL SECURITY" in source
        assert "FORCE ROW LEVEL SECURITY" in source
        assert "_isolation" in source
        # Tidak ada grant langsung partisi anak ke app_runtime.
        assert "GRANT SELECT, INSERT ON audit_events_" not in source
        assert "GRANT SELECT, INSERT ON {name}" not in source
    assert "REVOKE ALL" in m3
    assert "pg_inherits" in m3
    assert "pg_inherits" in ensure


def test_compose_cap_add_minimal_postgres_redis() -> None:
    compose = _read("deploy/docker/docker-compose.yml")
    # Tepat dua cap_add: postgres dan redis. Gateway/migrate tanpa.
    assert compose.count("cap_add:") == 2
    for cap in ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID"):
        assert f"- {cap}" in compose
    assert compose.count("cap_drop:") == 4
