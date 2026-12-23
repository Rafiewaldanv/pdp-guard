"""Alert keamanan dan webhook SIEM berisi metadata saja.

Aturan bawaan mengikuti PRD: lonjakan 401, probing BOLA 403, lonjakan 429,
fail-closed detector, dan percobaan egress non-allowlist. Payload webhook
tidak pernah memuat prompt, PII, atau secret.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from typing import Any

import httpx

THRESHOLDS: dict[str, tuple[int, float]] = {
    # event: (jumlah dalam jendela, jendela detik)
    "auth_failed": (50, 300.0),
    "bola_probe": (20, 600.0),
    "rate_limited": (100, 300.0),
    "detector_fail_closed": (5, 300.0),
    "egress_blocked": (3, 300.0),
    "audit_persist_error": (1, 60.0),
}


class AlertManager:
    def __init__(
        self,
        webhook_url: str = "",
        webhook_secret: str = "",
        client: httpx.AsyncClient | None = None,
        thresholds: dict[str, tuple[int, float]] | None = None,
    ) -> None:
        self.webhook_url = webhook_url
        self.webhook_secret = webhook_secret
        self.client = client
        self.thresholds = thresholds or THRESHOLDS
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._last_alert: dict[str, float] = {}
        self.sent: list[dict[str, Any]] = []

    def record(self, event: str, *, tenant_id: str = "",
               request_id: str = "") -> bool:
        """Catat event. True bila ambang terlampaui dan alert dijadwalkan."""
        threshold = self.thresholds.get(event)
        if threshold is None:
            return False
        limit, window = threshold
        now = time.monotonic()
        bucket = self._events[event]
        bucket.append(now)
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) < limit:
            return False
        if now - self._last_alert.get(event, 0.0) < window:
            return False
        self._last_alert[event] = now
        payload = {
            "alert_id": secrets.token_hex(16),
            "event": "pdp_guard_alert",
            "alert_type": event,
            "count": len(bucket),
            "window_seconds": int(window),
            "tenant_id": tenant_id,
            "request_id": request_id,
        }
        self.sent.append(payload)
        if self.webhook_url:
            try:
                asyncio.get_running_loop().create_task(
                    self._send_webhook(payload)
                )
            except RuntimeError:
                pass
        return True

    async def _send_webhook(self, payload: dict[str, Any]) -> None:
        client = self.client or httpx.AsyncClient(timeout=5.0, trust_env=False)
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        headers = {
            "content-type": "application/json",
            "x-pdp-timestamp": str(int(time.time())),
            "x-pdp-alert-id": str(payload["alert_id"]),
        }
        if self.webhook_secret:
            signature = hmac.new(
                self.webhook_secret.encode("utf-8"), body, hashlib.sha256
            ).hexdigest()
            headers["x-pdp-signature"] = f"sha256={signature}"
        try:
            for attempt in range(3):
                try:
                    response = await client.post(
                        self.webhook_url, content=body, headers=headers
                    )
                    if response.status_code < 500:
                        break
                except httpx.HTTPError:
                    if attempt == 2:
                        break
                await asyncio.sleep(0.5 * (2 ** attempt))
        finally:
            if self.client is None:
                await client.aclose()
