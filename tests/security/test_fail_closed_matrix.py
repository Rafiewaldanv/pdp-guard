"""Matriks fail-closed: Redis, enkripsi, tenant, dan ReDoS semua pola."""

from __future__ import annotations

import base64
import statistics
import time

import pytest

from apps.gateway.inspection.re2_engine import Re2Detector
from tests.conftest import VALID_NIK, auth_headers, chat_body

KEK_B64 = base64.b64encode(b"k" * 32).decode()


class _BrokenPipeline:
    async def __aenter__(self):  # type: ignore[no-untyped-def]
        raise ConnectionError("redis mati simulasi")

    async def __aexit__(self, *args):  # type: ignore[no-untyped-def]
        return False


class BrokenRedis:
    def pipeline(self):  # type: ignore[no-untyped-def]
        return _BrokenPipeline()

    async def get(self, key: str):  # type: ignore[no-untyped-def]
        raise ConnectionError("redis mati simulasi")

    async def set(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        raise ConnectionError("redis mati simulasi")


def test_redis_mati_rate_limit_fail_closed(make_gateway) -> None:
    client, api_key, captured = make_gateway(redis_client=BrokenRedis())
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 503
    assert captured == []
    assert VALID_NIK not in response.text
    assert "Traceback" not in response.text


def test_vault_kek_salah_fail_closed(make_gateway) -> None:
    import fakeredis.aioredis

    from apps.gateway.redis_services import TokenVault

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    client, api_key, captured = make_gateway(
        redis_client=redis_client,
        policy_name="id-banking-strict-v1.yaml",
        provider_id="openai_enterprise_zdr",
        zdr_verified=True,
        tokenize_vault_required=True,
        kek_base64=KEK_B64,
    )
    # Tanam vault terenkripsi KEK lain, dekripsi harus gagal tertutup.
    import asyncio

    wrong_vault = TokenVault(redis_client, b"x" * 32)
    tenant_id = client.app.state.settings.tenant_id
    asyncio.run(
        wrong_vault.store(tenant_id, "sesi-uji", {"[NIK_1]": VALID_NIK})
    )
    headers = auth_headers(api_key)
    headers["x-pdp-session"] = "sesi-uji"
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=headers,
    )
    assert response.status_code == 503
    assert captured == []
    assert VALID_NIK not in response.text
    assert "Traceback" not in response.text


def test_tenant_key_tidak_dikenal_ditolak(make_gateway) -> None:
    client, _, captured = make_gateway()
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=auth_headers("sk_pdp_live_deadbeef_tidakdikenal"),
    )
    assert response.status_code == 401
    assert captured == []
    assert "Traceback" not in response.text


PATTERN_PAYLOADS = [
    "3171011705900001 " * 5000,
    "01.234.567.8-901.234 " * 5000,
    "paspor C1234567A " * 5000,
    "4111-1111-1111-1111 " * 5000,
    "bpjs 0001234567890 " * 5000,
    "rekening 1234567890 " * 5000,
    "+62 812-3456-7890 " * 5000,
    "budi.santoso@contoh.id " * 5000,
    "sk-1234567890abcdefghij " * 5000,
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signaturepart " * 2000,
    "(a+)+$ " * 20000,
    "a" * 500000 + "!",
    "1234567890" * 50000,
]


@pytest.mark.parametrize("payload", PATTERN_PAYLOADS)
def test_redos_stress_semua_pola(payload: str) -> None:
    """Ambang waktu anti flaky, tanpa melemahkan deteksi backtracking.

    Di WSL2 Rafie (i5-1135G7) ambang tunggal 1000 ms gagal 7 dari 131
    tes dan berubah jumlahnya saat diulang, tanda jitter penjadwalan
    CPU, bukan ReDoS. google-re2 linear O(N), scan 1 MB terukur sekitar
    80 sampai 230 ms di mesin pembuat. Median 3 run membuang lonjakan
    jitter sesaat, dan ambang 2000 ms tetap jauh di bawah orde
    backtracking katastrofik yang meledak ke detik sampai menit pada
    payload sebesar ini, jadi regresi ReDoS sungguhan tetap tertangkap.
    Assertion keamanan fail-closed ada di tes lain file ini dan tidak
    bergantung waktu.
    """
    detector = Re2Detector()
    text = payload[:1_000_000]
    detector.scan(text)  # pemanasan, kompilasi pola tidak dihitung
    samples = []
    for _ in range(3):
        started = time.perf_counter()
        detector.scan(text)
        samples.append((time.perf_counter() - started) * 1000)
    median_ms = statistics.median(samples)
    assert median_ms < 2000, (
        f"scan lambat median {median_ms:.0f} ms dari {samples}"
    )
