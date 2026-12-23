"""Middleware ASGI murni: request_id, cap body, header keamanan.

Body dibaca dengan batas keras agar payload raksasa tidak menghabiskan
memori. Isi body tidak pernah dilog di sini.
"""

from __future__ import annotations

import json
import secrets
from typing import Any

_SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
    (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
    (b"x-accel-buffering", b"no"),
    (b"content-security-policy",
     b"default-src 'self'; script-src 'self'; style-src 'self'; "
     b"img-src 'self' data:; font-src 'self'; connect-src 'self'; "
     b"frame-ancestors 'none'; "
     b"base-uri 'none'; form-action 'self'"),
]


class SecurityMiddleware:
    def __init__(self, app: Any, max_request_bytes: int) -> None:
        self.app = app
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = secrets.token_hex(16)
        scope.setdefault("state", {})["request_id"] = request_id

        body = b""
        too_large = False
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_request_bytes:
                too_large = True
                break
            body += chunk
            if not message.get("more_body", False):
                break

        if too_large:
            await self._send_json(
                send,
                413,
                {
                    "error": {
                        "code": "payload_too_large",
                        "message": "Ukuran request melebihi batas.",
                        "request_id": request_id,
                    }
                },
                request_id,
            )
            return

        sent = False

        async def replay_receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            # Delegasikan ke koneksi asli agar deteksi client disconnect
            # pada streaming SSE bekerja nyata, bukan selalu True.
            return await receive()

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                strip = {b"x-request-id", b"server"} | {
                    key for key, _ in _SECURITY_HEADERS
                }
                headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in strip
                ]
                headers.append((b"x-request-id", request_id.encode()))
                headers.extend(_SECURITY_HEADERS)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, replay_receive, send_with_headers)

    @staticmethod
    async def _send_json(
        send: Any, status: int, payload: dict[str, Any], request_id: str
    ) -> None:
        body = json.dumps(payload).encode()
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"x-request-id", request_id.encode()),
            *_SECURITY_HEADERS,
        ]
        await send(
            {"type": "http.response.start", "status": status, "headers": headers}
        )
        await send({"type": "http.response.body", "body": body})
