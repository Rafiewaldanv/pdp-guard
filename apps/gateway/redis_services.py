"""Redis/Valkey: token bucket RPM, cap token harian, vault tokenisasi.

Semua kegagalan Redis pada jalur yang membutuhkannya berujung fail-closed
di pemanggil. Vault menyimpan peta token terenkripsi envelope AES-256-GCM
dengan TTL maksimal 300 detik.
"""

from __future__ import annotations

import json
import time
from typing import Any

from packages.crypto.envelope import (
    decrypt_value,
    encrypt_value,
    pack_envelope,
    unpack_envelope,
)

MAX_VAULT_TTL_SECONDS = 300


class RedisUnavailable(Exception):
    """Redis gagal. Pemanggil wajib fail-closed bila mode membutuhkannya."""


def build_redis_client(redis_url: str, timeout_seconds: float = 2.0) -> Any:
    # Perintah yang dipakai standar Redis 7 dan Valkey: WATCH/MULTI,
    # HMGET, HSET, EXPIRE, INCRBY, SET EX, GET. Tanpa Lua dan tanpa
    # asumsi perilaku fakeredis. Timeout ketat, tanpa retry diam-diam.
    import redis.asyncio as redis_asyncio

    timeout = min(max(timeout_seconds, 0.1), 10.0)
    return redis_asyncio.from_url(
        redis_url, decode_responses=True, socket_timeout=timeout,
        socket_connect_timeout=timeout, health_check_interval=30,
        retry_on_timeout=False,
    )


class RedisRateLimiter:
    def __init__(self, client: Any) -> None:
        self.client = client

    async def allow_request(self, tenant_id: str, key_prefix: str,
                            rpm_limit: int) -> bool:
        if rpm_limit <= 0:
            return True
        key = f"pdp:ratelimit:{tenant_id}:{key_prefix}"
        # Token bucket dengan WATCH/MULTI optimistik, tanpa Lua agar
        # portabel di Redis dan Valkey. Konflik tulis diulang terbatas.
        for _ in range(5):
            try:
                async with self.client.pipeline() as pipe:
                    await pipe.watch(key)
                    data = await pipe.hmget(key, "tokens", "updated_at")
                    now = time.time()
                    if data[0] is None:
                        tokens = float(rpm_limit)
                        updated_at = now
                    else:
                        tokens = float(data[0])
                        updated_at = float(data[1])
                    elapsed = max(0.0, now - updated_at)
                    tokens = min(
                        float(rpm_limit), tokens + elapsed * rpm_limit / 60.0
                    )
                    allowed = tokens >= 1.0
                    if allowed:
                        tokens -= 1.0
                    pipe.multi()
                    pipe.hset(key, mapping={"tokens": tokens, "updated_at": now})
                    pipe.expire(key, 120)
                    await pipe.execute()
                    return allowed
            except Exception as exc:
                if type(exc).__name__ == "WatchError":
                    continue
                raise RedisUnavailable(
                    "rate limiter Redis tidak tersedia"
                ) from exc
        raise RedisUnavailable("rate limiter Redis konflik berulang")

    async def consume_daily_tokens(
        self, tenant_id: str, key_prefix: str, estimated_tokens: int,
        daily_cap: int,
    ) -> bool:
        if daily_cap <= 0:
            return True
        day = time.strftime("%Y-%m-%d", time.gmtime())
        key = f"pdp:dailytokens:{tenant_id}:{key_prefix}:{day}"
        try:
            total = await self.client.incrby(key, max(1, estimated_tokens))
            await self.client.expire(key, 172800)
        except Exception as exc:
            raise RedisUnavailable("cap token Redis tidak tersedia") from exc
        return int(total) <= daily_cap


class TokenVault:
    """Peta token multi-turn terenkripsi di Redis, TTL maksimal 300 detik."""

    def __init__(self, client: Any, kek: bytes | dict[str, bytes],
                 current_key_id: str = "k1") -> None:
        ring = kek if isinstance(kek, dict) else {"k1": kek}
        if current_key_id not in ring or len(ring[current_key_id]) != 32:
            raise RedisUnavailable("KEK vault harus 32 byte")
        self.client = client
        self.keyring = ring
        self.current_key_id = current_key_id

    @staticmethod
    def _key(tenant_id: str, session_id: str) -> str:
        return f"pdp:vault:{tenant_id}:{session_id}"

    async def store(
        self, tenant_id: str, session_id: str, token_map: dict[str, str],
        ttl_seconds: int = MAX_VAULT_TTL_SECONDS,
    ) -> None:
        ttl = min(max(1, ttl_seconds), MAX_VAULT_TTL_SECONDS)
        envelope = encrypt_value(
            json.dumps(token_map).encode("utf-8"),
            self.keyring[self.current_key_id],
            tenant_id=tenant_id, context=f"token_vault:{session_id}",
            key_id=self.current_key_id,
        )
        payload = json.dumps(pack_envelope(envelope))
        try:
            await self.client.set(
                self._key(tenant_id, session_id), payload, ex=ttl
            )
        except Exception as exc:
            raise RedisUnavailable("vault Redis tidak tersedia") from exc

    async def load(self, tenant_id: str, session_id: str) -> dict[str, str]:
        try:
            raw = await self.client.get(self._key(tenant_id, session_id))
        except Exception as exc:
            raise RedisUnavailable("vault Redis tidak tersedia") from exc
        if not raw:
            return {}
        try:
            envelope = unpack_envelope(json.loads(raw))
            decoded = json.loads(decrypt_value(
                envelope, self.keyring, tenant_id=tenant_id,
                context=f"token_vault:{session_id}"))
        except Exception as exc:
            raise RedisUnavailable("vault gagal didekripsi") from exc
        if not isinstance(decoded, dict):
            raise RedisUnavailable("isi vault tidak valid")
        return {str(k): str(v) for k, v in decoded.items()}
