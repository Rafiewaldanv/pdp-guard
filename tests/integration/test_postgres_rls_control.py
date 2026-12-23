"""Integration test PostgreSQL nyata: migrasi, RLS, BOLA, control plane.

Memakai pgserver (binary PostgreSQL 16 sungguhan) bila tersedia. Bila tidak,
tes di-skip eksplisit. Runtime aplikasi berjalan sebagai role app_runtime
non-superuser, migrasi sebagai owner.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import httpx
import pyotp
import pytest

pytest.importorskip("pgserver", reason="pgserver tidak terpasang")

import pgserver  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from apps.control_plane.auth import generate_jwt_keypair
from apps.gateway.config import Settings  # noqa: E402
from apps.gateway.main import create_app  # noqa: E402
from tests.conftest import PEPPER, VALID_NIK, auth_headers, chat_body  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_PASSWORD = "runtime-test-password"
KEK_B64 = base64.b64encode(b"k" * 32).decode()


@pytest.fixture(scope="module")
def pg_urls(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    data_dir = tmp_path_factory.mktemp("pgdata")
    server = pgserver.get_server(str(data_dir))
    server.psql("CREATE DATABASE pdp_test;")
    uri = server.get_uri()  # postgresql://postgres:@/postgres?host=/tmp/...
    host = uri.split("host=", 1)[1]
    migration_url = f"postgresql://postgres@/pdp_test?host={host}"
    runtime_url = (
        f"postgresql://app_runtime:{quote(RUNTIME_PASSWORD)}"
        f"@/pdp_test?host={host}"
    )
    env = dict(os.environ)
    env["PDP_MIGRATION_DATABASE_URL"] = migration_url
    env["PDP_APP_RUNTIME_PASSWORD"] = RUNTIME_PASSWORD
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    yield {"migration": migration_url, "runtime": runtime_url, "host": host}
    server.cleanup()


@pytest.fixture(scope="module")
def client(pg_urls: dict[str, str]) -> TestClient:
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-uji", "object": "chat.completion",
                "model": "model-uji",
                "choices": [{"index": 0, "message": {
                    "role": "assistant", "content": "Baik."},
                    "finish_reason": "stop"}],
            },
        )

    async def resolver(hostname: str) -> list[str]:
        return ["93.184.216.34"]

    jwt_private, jwt_public = generate_jwt_keypair()
    settings = Settings(
        env="production",
        jwt_private_key_pem=jwt_private,
        jwt_public_key_pem=jwt_public,
        policy_path=str(ROOT / "packages" / "policies" / "id-standard-v1.yaml"),
        api_key_pepper=PEPPER,
        audit_signing_key=b"kunci-audit-uji-panjang-sekali",
        database_url=pg_urls["runtime"],
        kek_base64=KEK_B64,
    )
    app = create_app(
        settings=settings,
        upstream_client=httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ),
        resolver=resolver,
    )
    app.state.captured = captured
    with TestClient(app) as test_client:
        yield test_client


def _register_and_mfa(client: TestClient, email: str) -> str:
    response = client.post(
        "/admin/v1/auth/register",
        json={"tenant_name": f"Tenant {email}", "email": email,
              "password": "kata-sandi-panjang-uji"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    # Role owner tanpa MFA ditolak endpoint admin.
    assert client.get("/admin/v1/api-keys", headers=headers).status_code == 403
    setup = client.post("/admin/v1/auth/mfa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    code = pyotp.TOTP(setup.json()["secret"]).now()
    verified = client.post(
        "/admin/v1/auth/mfa/verify", json={"code": code}, headers=headers
    )
    assert verified.status_code == 200, verified.text
    return verified.json()["access_token"]


def test_rls_bola_control_plane_dan_gateway_db(client: TestClient) -> None:
    token_a = _register_and_mfa(client, "owner-a@contoh.id")
    token_b = _register_and_mfa(client, "owner-b@contoh.id")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    created = client.post(
        "/admin/v1/api-keys", json={"rpm_limit": 600}, headers=headers_a
    )
    assert created.status_code == 201, created.text
    api_key = created.json()["api_key"]
    key_id = created.json()["id"]

    # BOLA: tenant B tidak melihat dan tidak bisa mencabut key tenant A.
    list_b = client.get("/admin/v1/api-keys", headers=headers_b)
    assert list_b.json()["api_keys"] == []
    assert client.delete(
        f"/admin/v1/api-keys/{key_id}", headers=headers_b
    ).status_code == 404

    # Gateway auth dari DB dan redaksi sebelum upstream.
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 200, response.text
    captured = client.app.state.captured
    assert VALID_NIK not in json.dumps(captured[-1])

    # Audit persisten dan rantai terverifikasi.
    deadline = time.time() + 10
    events: list = []
    while time.time() < deadline:
        data = client.get("/admin/v1/audit/events", headers=headers_a).json()
        events = data["events"]
        if events:
            break
        time.sleep(0.2)
    assert events, "audit event tidak tersimpan ke database"
    assert VALID_NIK not in json.dumps(events)
    verify = client.post("/admin/v1/audit/verify-chain", headers=headers_a)
    assert verify.json()["valid"] is True
    assert verify.json()["records_checked"] >= 1

    # DPIA dan ROPA export.
    dpia = client.post(
        "/admin/v1/compliance/dpia-export",
        json={"format": "json"}, headers=headers_a,
    )
    assert dpia.status_code == 200
    assert "Draft teknis" in dpia.json()["notice"]
    pdf = client.post(
        "/admin/v1/compliance/dpia-export",
        json={"format": "pdf"}, headers=headers_a,
    )
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    ropa = client.post(
        "/admin/v1/compliance/ropa-export",
        json={"format": "csv"}, headers=headers_a,
    )
    assert "activity" in ropa.text

    # Insiden deadline +72 jam dan bundle.
    incident = client.post(
        "/admin/v1/incidents",
        json={"severity": "high", "summary_meta": {"sumber": "uji"}},
        headers=headers_a,
    )
    assert incident.status_code == 201
    bundle = client.post(
        f"/admin/v1/incidents/{incident.json()['id']}/export-bundle",
        headers=headers_a,
    )
    assert bundle.status_code == 200
    assert bundle.json()["notification_framework"]["deadline"].startswith("3")

    # Revoke instan: key tidak lagi bisa dipakai gateway.
    assert client.delete(
        f"/admin/v1/api-keys/{key_id}", headers=headers_a
    ).status_code == 200
    assert client.post(
        "/v1/chat/completions", json=chat_body("halo"),
        headers=auth_headers(api_key),
    ).status_code == 401


def test_rls_level_database_dan_audit_append_only(
    pg_urls: dict[str, str],
) -> None:
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from packages.db.session import build_engine, tenant_session

    async def run() -> None:
        engine = build_engine(pg_urls["runtime"])
        tenant_a = uuid.uuid4()
        tenant_b = uuid.uuid4()
        async with tenant_session(engine, tenant_a) as session:
            await session.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, 'A')"),
                {"id": str(tenant_a)},
            )
        # Sisip baris tenant lain dalam konteks tenant A ditolak WITH CHECK.
        with pytest.raises(DBAPIError):
            async with tenant_session(engine, tenant_a) as session:
                await session.execute(
                    text(
                        "INSERT INTO users (id, tenant_id, email, "
                        "password_hash, role) VALUES (:id, :tid, "
                        "'x@contoh.id', 'hash', 'developer')"
                    ),
                    {"id": str(uuid.uuid4()), "tid": str(tenant_b)},
                )
        # Runtime tidak boleh UPDATE audit.
        with pytest.raises(DBAPIError):
            async with tenant_session(engine, tenant_a) as session:
                await session.execute(
                    text("UPDATE audit_events SET action = 'forwarded'")
                )
        # Semua tabel ber-tenant_id wajib RLS aktif, TERMASUK partisi
        # anak audit. PostgreSQL tidak mewariskan RLS induk ke anak,
        # jadi anak tanpa RLS sendiri bocor lintas tenant (temuan
        # pengujian lokal Rafie 23 Des 2026, diperbaiki migrasi 0003).
        async with tenant_session(engine, tenant_a) as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT c.relname, c.relrowsecurity, "
                        "c.relforcerowsecurity FROM pg_class c "
                        "JOIN pg_attribute a ON a.attrelid = c.oid "
                        "WHERE a.attname = 'tenant_id' AND c.relkind = 'r' "
                        "AND c.relnamespace = 'public'::regnamespace"
                    )
                )
            ).all()
        assert rows
        assert all(rls for _, rls, _ in rows), rows
        # Partisi anak dan induk audit wajib FORCE juga.
        audit_rows = [(n, f) for n, _, f in rows
                      if n.startswith("audit_events")]
        assert audit_rows and all(f for _, f in audit_rows), audit_rows
        await engine.dispose()

    asyncio.run(run())


def test_jwt_alg_none_ditolak(client: TestClient) -> None:
    import base64 as b64

    def segment(data: dict) -> str:
        return b64.urlsafe_b64encode(
            json.dumps(data).encode()
        ).rstrip(b"=").decode()

    token = (
        segment({"alg": "none", "typ": "JWT"})
        + "."
        + segment({"sub": "x", "tenant_id": "y", "role": "owner",
                   "exp": 9999999999, "iat": 1})
        + "."
    )
    response = client.get(
        "/admin/v1/api-keys",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401


def test_batch_a_audit_konkuren_dua_replika_dan_partisi_baru(
    pg_urls: dict[str, str],
) -> None:
    """10+ task, dua instance AuditChain, rantai DB tetap valid 100%."""
    import asyncio
    from collections import Counter
    from datetime import UTC, datetime

    from sqlalchemy import text

    from apps.gateway.audit_emit import AuditChain
    from packages.crypto.hash_chain import (
        daily_root_digest,
        verify_chain,
        verify_daily_root_digest,
    )
    from packages.db.session import build_engine, tenant_session

    async def run() -> None:
        engine = build_engine(pg_urls["runtime"])
        tenant_id = uuid.uuid4()
        async with tenant_session(engine, tenant_id) as session:
            await session.execute(
                text("INSERT INTO tenants (id, name) VALUES (:id, 'Konkuren')"),
                {"id": str(tenant_id)},
            )
        key = b"kunci-audit-uji-panjang-sekali"
        chains = [AuditChain(key, engine=engine), AuditChain(key, engine=engine)]
        for chain in chains:
            await chain.start_worker()

        async def emit_many(chain: AuditChain, start: int) -> None:
            for i in range(start, start + 8):
                chain.emit(
                    tenant_id=str(tenant_id), request_id=f"req-{i}",
                    key_prefix="sk_pdp_live_uji", policy_id="id-standard-v1",
                    action="forwarded", provider="openai_api",
                    zdr_flag=False, entity_counts=Counter({"ID_NIK": 1}),
                    latency_ms=1, status_code=200)
                await asyncio.sleep(0)

        await asyncio.gather(emit_many(chains[0], 0), emit_many(chains[1], 100))
        for chain in chains:
            await chain.drain()
            await chain.stop_worker()
            assert chain.persist_errors == 0

        async with tenant_session(engine, tenant_id) as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT tenant_id, occurred_at, request_id, "
                        "key_prefix, key_id, policy_version, action, provider, "
                        "zdr_flag, entity_counts_json, latency_ms, tokens_in, "
                        "tokens_out, status_code, prev_hash, record_hash, "
                        "chain_seq FROM audit_events ORDER BY chain_seq ASC"
                    )
                )
            ).mappings().all()
        assert len(rows) == 16
        assert [r["chain_seq"] for r in rows] == list(range(1, 17))
        records = []
        for row in rows:
            metadata = {
                "tenant_id": str(row["tenant_id"]),
                "occurred_at": row["occurred_at"].isoformat().replace(
                    "+00:00", "Z"),
                "request_id": row["request_id"],
                "key_prefix": row["key_prefix"],
                "key_id": str(row["key_id"]) if row["key_id"] else None,
                "policy_id": row["policy_version"],
                "action": row["action"],
                "provider": row["provider"],
                "zdr_flag": bool(row["zdr_flag"]),
                "entity_counts": row["entity_counts_json"],
                "latency_ms": row["latency_ms"],
                "tokens_in": row["tokens_in"],
                "tokens_out": row["tokens_out"],
                "status_code": row["status_code"],
            }
            records.append((row["prev_hash"], row["record_hash"], metadata))
        assert verify_chain(key, records) is True
        hashes = [r["record_hash"] for r in rows]
        today = datetime.now(UTC).date().isoformat()
        digest = daily_root_digest(key, str(tenant_id), today, hashes)
        assert verify_daily_root_digest(key, digest, hashes)

        # Insert bulan jauh di luar partisi awal masuk DEFAULT, tidak mati.
        chain = AuditChain(key, engine=engine)
        await chain.start_worker()
        record = chain.emit(
            tenant_id=str(tenant_id), request_id="req-masa-depan",
            key_prefix="sk_pdp_live_uji", policy_id="id-standard-v1",
            action="forwarded", provider="openai_api", zdr_flag=False,
            entity_counts=Counter(), latency_ms=1, status_code=200)
        record.occurred_at = datetime(2040, 6, 15, tzinfo=UTC)
        # Emit ulang manual lewat persist agar occurred_at masa depan.
        await chain._persist(record)
        await chain.stop_worker()
        assert chain.persist_errors == 0
        await engine.dispose()

    asyncio.run(run())


def test_batch_a_revoke_dan_mfa_bruteforce(
    client: TestClient, pg_urls: dict[str, str],
) -> None:
    token = _register_and_mfa(client, "owner-revoke@contoh.id")
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post("/admin/v1/api-keys", json={"rpm_limit": 600},
                          headers=headers)
    api_key = created.json()["api_key"]
    key_id = created.json()["id"]
    assert client.post("/v1/chat/completions", json=chat_body("halo"),
                       headers=auth_headers(api_key)).status_code == 200
    assert client.delete(f"/admin/v1/api-keys/{key_id}",
                         headers=headers).status_code == 200
    # Auth dibaca dari DB tiap request, jadi revoke langsung terasa di
    # instance mana pun tanpa cache (terdokumentasi di SECURITY.md).
    assert client.post("/v1/chat/completions", json=chat_body("halo"),
                       headers=auth_headers(api_key)).status_code == 401
    # Daily digest endpoint.
    digest = client.post(
        "/admin/v1/audit/daily-digest",
        json={"date": time.strftime("%Y-%m-%d", time.gmtime())},
        headers=headers)
    assert digest.status_code == 200, digest.text
    assert digest.json()["algorithm"] == "HMAC-SHA256"
    # MFA brute force pada login dibatasi.
    for _ in range(10):
        response = client.post(
            "/admin/v1/auth/login",
            json={"email": "owner-revoke@contoh.id",
                  "password": "kata-sandi-panjang-uji",
                  "totp_code": "000000"})
        assert response.status_code == 401
    blocked = client.post(
        "/admin/v1/auth/login",
        json={"email": "owner-revoke@contoh.id",
              "password": "kata-sandi-panjang-uji", "totp_code": "000000"})
    assert blocked.status_code == 429


def test_partisi_anak_audit_tidak_bocor_lintas_tenant(
    pg_urls: dict[str, str],
) -> None:
    """Meniru bukti Rafie 23 Des 2026: query langsung partisi anak.

    Sebelum migrasi 0003, app_runtime tanpa current_tenant melihat 2
    baris lintas tenant dari audit_events_2026_12. Sesudah perbaikan
    dua lapis: grant anak dicabut sehingga query anak permission
    denied, dan RLS anak mengisolasi bila grant diberikan lagi.
    """
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from packages.db.session import build_engine, tenant_session

    insert_sql = text(
        "INSERT INTO audit_events (id, tenant_id, occurred_at, "
        "request_id, policy_version, action, provider, status_code, "
        "prev_hash, record_hash) VALUES (:id, :tid, "
        "'2026-12-15T00:00:00Z', :req, 'id-standard-v1', 'forwarded', "
        "'openai_api', 200, :h, :h)"
    )

    async def run() -> None:
        engine = build_engine(pg_urls["runtime"])
        tenant_a, tenant_b = uuid.uuid4(), uuid.uuid4()
        for tid, name in ((tenant_a, "PartisiA"), (tenant_b, "PartisiB")):
            async with tenant_session(engine, tid) as session:
                await session.execute(
                    text("INSERT INTO tenants (id, name) VALUES (:id, :n)"),
                    {"id": str(tid), "n": name},
                )
                # Insert lewat induk ter-routing ke partisi 2026_12
                # tanpa grant anak. Ini membuktikan cabut grant aman.
                await session.execute(
                    insert_sql,
                    {"id": str(uuid.uuid4()), "tid": str(tid),
                     "req": f"req-{name}", "h": "a" * 64},
                )
        # Tanpa current_tenant: induk 0, anak permission denied.
        async with engine.connect() as conn:
            count = (await conn.execute(text(
                "SELECT count(*) FROM audit_events WHERE request_id "
                "IN ('req-PartisiA', 'req-PartisiB')"))).scalar_one()
            assert count == 0
            with pytest.raises(DBAPIError):
                await conn.execute(
                    text("SELECT count(*) FROM audit_events_2026_12"))
        # Konteks tenant A: induk 1, anak tetap permission denied.
        async with tenant_session(engine, tenant_a) as session:
            count = (await session.execute(text(
                "SELECT count(*) FROM audit_events WHERE request_id "
                "IN ('req-PartisiA', 'req-PartisiB')"))).scalar_one()
            assert count == 1
        with pytest.raises(DBAPIError):
            async with tenant_session(engine, tenant_a) as session:
                await session.execute(
                    text("SELECT count(*) FROM audit_events_2026_12"))
        # Lapis RLS anak: beri grant sementara sebagai owner, query
        # anak tetap terisolasi 0 tanpa konteks dan 1 dengan tenant A.
        import psycopg

        with psycopg.connect(pg_urls["migration"], autocommit=True) as owner:
            owner.execute(
                "GRANT SELECT ON audit_events_2026_12 TO app_runtime")
        try:
            async with engine.connect() as conn:
                count = (await conn.execute(text(
                    "SELECT count(*) FROM audit_events_2026_12 WHERE "
                    "request_id IN ('req-PartisiA', 'req-PartisiB')"
                ))).scalar_one()
                assert count == 0
            async with tenant_session(engine, tenant_a) as session:
                count = (await session.execute(text(
                    "SELECT count(*) FROM audit_events_2026_12 WHERE "
                    "request_id IN ('req-PartisiA', 'req-PartisiB')"
                ))).scalar_one()
                assert count == 1
        finally:
            with psycopg.connect(
                    pg_urls["migration"], autocommit=True) as owner:
                owner.execute(
                    "REVOKE ALL ON audit_events_2026_12 FROM app_runtime")
        # Append-only tetap: UPDATE dan DELETE induk ditolak.
        for stmt in (
            "UPDATE audit_events SET action = 'x'",
            "DELETE FROM audit_events",
        ):
            with pytest.raises(DBAPIError):
                async with tenant_session(engine, tenant_a) as session:
                    await session.execute(text(stmt))
        await engine.dispose()

    asyncio.run(run())
