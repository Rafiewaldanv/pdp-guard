"""Tes Audit dan Hardening v1.1 Batch A (P0)."""

from __future__ import annotations

import asyncio
import base64
import gzip
import json
from typing import Any

import httpx
import jwt as pyjwt
import pytest
from cryptography.exceptions import InvalidTag

from apps.control_plane.auth import JwtKeys, Principal, decode_access_token
from apps.gateway.config import Settings
from apps.gateway.egress.ssrf_guard import (
    PinnedTarget,
    resolve_and_validate_upstream,
)
from apps.gateway.egress.upstream_client import (
    UpstreamError,
    UpstreamTimeouts,
    decode_body,
    pinned_request,
)
from apps.gateway.redis_services import (
    RedisRateLimiter,
    RedisUnavailable,
    TokenVault,
)
from packages.crypto.envelope import (
    decrypt_value,
    encrypt_value,
    pack_envelope,
    rewrap_dek,
    unpack_envelope,
)
from packages.crypto.hash_chain import (
    daily_root_digest,
    verify_daily_root_digest,
)
from scripts.rotate_keys import rotate_envelope
from tests.conftest import VALID_NIK, auth_headers, chat_body

KEK1 = b"a" * 32
KEK2 = b"b" * 32


# --- 1. SSRF pinning, redirect, batas body, encoding ---

async def _local_server(
    handler: Any,
) -> tuple[asyncio.AbstractServer, int, list[bytes]]:
    received: list[bytes] = []

    async def handle(reader: asyncio.StreamReader,
                     writer: asyncio.StreamWriter) -> None:
        request = await reader.readuntil(b"\r\n\r\n")
        head, _, rest = request.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        body = rest
        while len(body) < length:
            body += await reader.read(length - len(body))
        received.append(head + b"\r\n\r\n" + body)
        writer.write(handler(head, body))
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, port, received


@pytest.mark.asyncio
async def test_pinning_koneksi_ke_ip_tervalidasi_host_asli() -> None:
    def handler(head: bytes, body: bytes) -> bytes:
        payload = b'{"ok":true}'
        return (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: " + str(len(payload)).encode()
                + b"\r\n\r\n" + payload)

    server, port, received = await _local_server(handler)
    try:
        # Hostname allowlist tidak dapat diresolusi ulang: koneksi wajib
        # ke IP terpin 127.0.0.1 dengan Host hostname asli.
        target = PinnedTarget("http", "api.openai.com", port,
                              ("127.0.0.1",), "/v1")
        response = await pinned_request(
            target, "POST", "/chat/completions",
            {"content-type": "application/json"}, b"{}",
            UpstreamTimeouts(), 1024)
        assert response.status_code == 200
        assert b"Host: api.openai.com:" in received[0]
        assert b"Accept-Encoding: identity" in received[0]
    finally:
        server.close()


@pytest.mark.asyncio
async def test_dns_berubah_setelah_precheck_tidak_mengalihkan() -> None:
    calls: list[str] = []

    async def rebinding_resolver(hostname: str) -> list[str]:
        calls.append(hostname)
        # Panggilan pertama publik, berikutnya metadata cloud.
        return ["93.184.216.34"] if len(calls) == 1 else ["169.254.169.254"]

    target = await resolve_and_validate_upstream(
        "https://api.openai.com/v1", {"api.openai.com"},
        resolver=rebinding_resolver)
    assert target.addresses == ("93.184.216.34",)
    # Pinning memakai alamat ini; resolver tidak dipanggil lagi oleh
    # klien upstream karena target sudah membawa IP tervalidasi.
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("location", ["http://169.254.169.254/latest",
                                      "http://127.0.0.1/admin"])
async def test_redirect_upstream_ditolak(
    make_gateway: Any, location: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": location})

    client, key, _ = make_gateway(handler=handler)
    response = client.post("/v1/chat/completions",
                           json=chat_body("halo"), headers=auth_headers(key))
    assert response.status_code == 502
    assert location not in response.text


def test_response_melebihi_batas_dan_encoding_rusak() -> None:
    with pytest.raises(UpstreamError):
        decode_body(b"x" * 2048, "identity", 1024)
    compressed = gzip.compress(b"y" * 5000)
    with pytest.raises(UpstreamError):
        decode_body(compressed, "gzip", 1024)
    assert decode_body(gzip.compress(b"halo"), "gzip", 1024) == b"halo"
    with pytest.raises(UpstreamError):
        decode_body(b"bukan-gzip", "gzip", 1024)
    with pytest.raises(UpstreamError):
        decode_body(b"halo", "br", 1024)


def test_upstream_response_raksasa_ditolak_gateway(make_gateway: Any) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 4096)

    client, key, _ = make_gateway(
        handler=handler, max_upstream_response_bytes=1024)
    response = client.post("/v1/chat/completions",
                           json=chat_body("halo"), headers=auth_headers(key))
    assert response.status_code == 502


# --- 3. Envelope AAD, keyring, rotasi, JWT ---

def test_aad_swap_antar_tenant_dan_baris_gagal() -> None:
    envelope = encrypt_value(
        b"rahasia", KEK1, tenant_id="tenant-a",
        context="upstream_configs.api_key_enc:1", key_id="k1")
    with pytest.raises(InvalidTag):
        decrypt_value(envelope, KEK1, tenant_id="tenant-b",
                      context="upstream_configs.api_key_enc:1")
    with pytest.raises(InvalidTag):
        decrypt_value(envelope, KEK1, tenant_id="tenant-a",
                      context="upstream_configs.api_key_enc:2")
    assert decrypt_value(
        envelope, {"k1": KEK1}, tenant_id="tenant-a",
        context="upstream_configs.api_key_enc:1") == b"rahasia"


def test_keyring_rotasi_tanpa_lumpuh() -> None:
    ring = {"k1": KEK1, "k2": KEK2}
    old = encrypt_value(b"nilai", KEK1, tenant_id="t", context="c",
                        key_id="k1")
    # Instance transisi membaca lama dan menulis baru.
    new = encrypt_value(b"nilai2", KEK2, tenant_id="t", context="c",
                        key_id="k2")
    assert decrypt_value(old, ring, tenant_id="t", context="c") == b"nilai"
    assert decrypt_value(new, ring, tenant_id="t", context="c") == b"nilai2"
    rotated = rewrap_dek(old, ring, tenant_id="t", context="c",
                         new_key_id="k2")
    assert rotated.key_id == "k2"
    assert decrypt_value(rotated, {"k2": KEK2}, tenant_id="t",
                         context="c") == b"nilai"
    packed = json.dumps(pack_envelope(old)).encode()
    rotated_packed = rotate_envelope(
        packed, ring, tenant_id="t", context="c", new_key_id="k2")
    assert unpack_envelope(json.loads(rotated_packed)).key_id == "k2"


def test_jwt_alg_none_dan_hs256_ditolak() -> None:
    keys = JwtKeys.from_settings(Settings(env="test"))
    principal = Principal("u1", "t1", "owner", True)
    from apps.control_plane.auth import issue_access_token
    token = issue_access_token(keys, principal)
    assert decode_access_token(keys, token).user_id == "u1"
    payload = {"sub": "u1", "tenant_id": "t1", "role": "owner",
               "exp": 9999999999, "iat": 1}
    none_token = pyjwt.encode(payload, key="", algorithm="none")
    with pytest.raises(pyjwt.InvalidTokenError):
        decode_access_token(keys, none_token)
    import base64 as _b64
    import hashlib as _hl
    import hmac as _hm

    def _b64url(data: bytes) -> str:
        return _b64.urlsafe_b64encode(data).rstrip(b"=").decode()

    signing_input = (
        _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
        + "." + _b64url(json.dumps(payload).encode()))
    signature = _hm.new(keys.public_pem.encode(), signing_input.encode(),
                        _hl.sha256).digest()
    hs_token = signing_input + "." + _b64url(signature)
    with pytest.raises(pyjwt.InvalidTokenError):
        decode_access_token(keys, hs_token)


def test_dashboard_csp_dan_tanpa_inline(make_gateway: Any) -> None:
    client, _, _ = make_gateway()
    page = client.get("/dashboard")
    assert page.status_code == 200
    csp = page.headers.get("content-security-policy", "")
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "onclick=" not in page.text
    assert "<script>" not in page.text
    assert "<style>" not in page.text
    js = client.get("/dashboard/assets/js/dom.js")
    assert "textContent" in js.text
    assert "innerHTML" not in js.text
    # Auth Bearer saja: login tidak memasang cookie sesi (CSRF N/A).
    assert "set-cookie" not in page.headers


# --- 4. Bypass payload, shadow, config fail-fast ---

def test_metadata_function_call_dan_multimodal_dipindai(
    make_gateway: Any,
) -> None:
    client, key, captured = make_gateway()
    body = chat_body("halo")
    body["metadata"] = {"catatan": f"NIK {VALID_NIK}"}
    body["messages"] = [
        {"role": "system", "content": [
            {"type": "text", "text": f"NIK {VALID_NIK}"}]},
        {"role": "assistant", "content": None,
         "function_call": {"name": "cek",
                           "arguments": json.dumps({"nik": VALID_NIK})}},
        {"role": "user", "content": "lanjut"},
    ]
    body["response_format"] = {"type": "json_schema", "json_schema": {
        "name": "x", "schema": {"description": f"NIK {VALID_NIK}"}}}
    response = client.post("/v1/chat/completions", json=body,
                           headers=auth_headers(key))
    assert response.status_code == 200
    assert VALID_NIK not in json.dumps(captured)


def test_konten_gambar_ditolak(make_gateway: Any) -> None:
    client, key, captured = make_gateway()
    body = chat_body("halo")
    body["messages"] = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,xx"}}]}]
    response = client.post("/v1/chat/completions", json=body,
                           headers=auth_headers(key))
    assert response.status_code in (400, 422)
    assert captured == []


def test_shadow_header_peringatan_dan_tanpa_log_pii(
    make_gateway: Any, caplog: Any,
) -> None:
    import logging
    policy = None
    from packages.domain.policy import load_policy
    from tests.conftest import ROOT
    policy = load_policy(str(ROOT / "packages/policies/id-standard-v1.yaml"))
    policy = policy.model_copy(update={"mode": "shadow"})
    client, key, captured = make_gateway(policy=policy)
    with caplog.at_level(logging.INFO, logger="pdp_guard.audit"):
        response = client.post(
            "/v1/chat/completions",
            json=chat_body(f"NIK saya {VALID_NIK}"),
            headers=auth_headers(key))
    assert response.status_code == 200
    assert "shadow" in response.headers.get("x-pdp-shadow-warning", "")
    assert VALID_NIK not in caplog.text


@pytest.mark.parametrize("overrides", [
    {"cors_origins": ("*",)},
    {"allow_loopback_upstream_demo": True},
    {"allow_http_upstream": True},
    {"docs_enabled": True},
    {"api_key_pepper": b"change-me-please-now"},
    {"kek_base64": base64.b64encode(b"pendek").decode()},
    {"audit_signing_key": b"pendek"},
])
def test_config_produksi_fail_fast(overrides: dict[str, Any]) -> None:
    values: dict[str, Any] = {
        "env": "production",
        "api_key_pepper": b"pepper-produksi-panjang-sekali",
        "audit_signing_key": b"kunci-audit-produksi-panjang",
    }
    values.update(overrides)
    with pytest.raises(ValueError):
        Settings(**values).validate_production()


# --- 5. Redis fail-closed ---

class _BrokenRedis:
    async def get(self, key: str) -> Any:
        raise TimeoutError("timeout")

    async def set(self, *args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("putus")

    def pipeline(self) -> Any:
        raise ConnectionError("putus")

    async def incrby(self, *args: Any) -> Any:
        raise TimeoutError("timeout")

    async def expire(self, *args: Any) -> Any:
        raise TimeoutError("timeout")


@pytest.mark.asyncio
async def test_redis_timeout_rate_limiter_dan_vault() -> None:
    limiter = RedisRateLimiter(_BrokenRedis())
    with pytest.raises(RedisUnavailable):
        await limiter.allow_request("t", "k", 600)
    vault = TokenVault(_BrokenRedis(), {"k1": KEK1})
    with pytest.raises(RedisUnavailable):
        await vault.store("t", "s", {"[[PDP:NIK:1]]": VALID_NIK})
    with pytest.raises(RedisUnavailable):
        await vault.load("t", "s")


def test_redis_mati_gateway_503_upstream_tidak_terpanggil(
    make_gateway: Any,
) -> None:
    client, key, captured = make_gateway(redis_client=_BrokenRedis())
    response = client.post("/v1/chat/completions",
                           json=chat_body("halo"), headers=auth_headers(key))
    assert response.status_code == 503
    assert captured == []


def test_daily_digest_tanda_tangan() -> None:
    hashes = ["a" * 64, "b" * 64]
    digest = daily_root_digest(b"kunci", "tenant-a", "2026-12-22", hashes)
    assert verify_daily_root_digest(b"kunci", digest, hashes)
    assert not verify_daily_root_digest(b"kunci", digest, ["c" * 64])
    assert not verify_daily_root_digest(b"lain", digest, hashes)
