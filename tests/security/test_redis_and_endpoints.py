"""Redis rate limit dan vault, embeddings, Anthropic messages."""

from __future__ import annotations

import base64
import json

import fakeredis.aioredis
import httpx
import pytest

from apps.gateway.redis_services import RedisRateLimiter, TokenVault
from tests.conftest import VALID_NIK, auth_headers, chat_body

KEK = b"k" * 32
KEK_B64 = base64.b64encode(KEK).decode()


@pytest.mark.asyncio
async def test_token_bucket_dan_daily_cap() -> None:
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = RedisRateLimiter(client)
    assert await limiter.allow_request("t1", "prefix", 2)
    assert await limiter.allow_request("t1", "prefix", 2)
    assert not await limiter.allow_request("t1", "prefix", 2)
    assert await limiter.consume_daily_tokens("t1", "prefix", 10, 15)
    assert not await limiter.consume_daily_tokens("t1", "prefix", 10, 15)


@pytest.mark.asyncio
async def test_vault_terenkripsi_ttl() -> None:
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    vault = TokenVault(client, KEK)
    await vault.store("t1", "sesi-1", {"[NIK_1]": VALID_NIK}, ttl_seconds=9999)
    raw = await client.get("pdp:vault:t1:sesi-1")
    assert VALID_NIK not in raw
    ttl = await client.ttl("pdp:vault:t1:sesi-1")
    assert 0 < ttl <= 300
    assert await vault.load("t1", "sesi-1") == {"[NIK_1]": VALID_NIK}


def test_gateway_rate_limit_redis(make_gateway) -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    client, api_key, _ = make_gateway(
        redis_client=redis_client, rate_limit_rpm=1
    )
    first = client.post(
        "/v1/chat/completions", json=chat_body("halo"),
        headers=auth_headers(api_key),
    )
    second = client.post(
        "/v1/chat/completions", json=chat_body("halo lagi"),
        headers=auth_headers(api_key),
    )
    assert first.status_code == 200
    assert second.status_code == 429


def test_vault_wajib_tanpa_sesi_fail_closed(make_gateway) -> None:
    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    client, api_key, captured = make_gateway(
        redis_client=redis_client,
        policy_name="id-banking-strict-v1.yaml",
        provider_id="openai_enterprise_zdr",
        zdr_verified=True,
        tokenize_vault_required=True,
        kek_base64=KEK_B64,
    )
    response = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=auth_headers(api_key),
    )
    assert response.status_code == 503
    assert captured == []
    headers = auth_headers(api_key)
    headers["x-pdp-session"] = "sesi-uji"
    ok = client.post(
        "/v1/chat/completions",
        json=chat_body(f"NIK {VALID_NIK}"),
        headers=headers,
    )
    assert ok.status_code == 200, ok.text
    assert VALID_NIK not in json.dumps(captured[-1])


def test_embeddings_diredaksi(make_gateway) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert VALID_NIK not in json.dumps(payload)
        return httpx.Response(
            200,
            json={"object": "list", "data": [
                {"object": "embedding", "index": 0, "embedding": [0.1, 0.2]}
            ], "model": "model-uji"},
        )

    client, api_key, _ = make_gateway(handler=handler)
    response = client.post(
        "/v1/embeddings",
        json={"model": "model-uji", "input": f"NIK {VALID_NIK}"},
        headers=auth_headers(api_key),
    )
    assert response.status_code == 200
    assert response.json()["data"][0]["embedding"] == [0.1, 0.2]


def test_anthropic_messages_diredaksi(make_gateway) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert VALID_NIK not in json.dumps(payload)
        return httpx.Response(
            200,
            json={
                "id": "msg_uji", "type": "message", "role": "assistant",
                "model": "model-uji",
                "content": [{"type": "text", "text": "Baik."}],
                "stop_reason": "end_turn",
            },
        )

    client, api_key, _ = make_gateway(
        handler=handler, provider_id="anthropic_api"
    )
    response = client.post(
        "/v1/messages",
        json={
            "model": "model-uji", "max_tokens": 100,
            "system": f"Konteks NIK {VALID_NIK}",
            "messages": [{"role": "user", "content": "Halo"}],
        },
        headers=auth_headers(api_key),
    )
    assert response.status_code == 200, response.text
    assert response.json()["content"][0]["text"] == "Baik."


def test_dashboard_label_di_atas_input(make_gateway) -> None:
    client, _, _ = make_gateway()
    response = client.get("/dashboard")
    assert response.status_code == 200
    # v1.2: label dirender JS modular, tetap di atas input.
    auth_js = client.get("/dashboard/assets/js/pages/auth.js")
    assert 'field("Email", email)' in auth_js.text
    assert "http://" not in response.text
    assert "https://" not in response.text
