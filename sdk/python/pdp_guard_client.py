"""Client tipis PDP-Guard untuk Python, hanya memakai pustaka standar.

Contoh pakai:

    import os
    from pdp_guard_client import PdpGuardClient

    client = PdpGuardClient(
        base_url=os.environ["PDP_BASE_URL"],
        api_key=os.environ["PDP_API_KEY"],
    )
    print(client.health_ready())
    hasil = client.chat_completions(
        model=os.environ.get("PDP_MODEL", "model-contoh"),
        messages=[{"role": "user", "content": "Halo, balas singkat."}],
    )
    print(hasil["choices"][0]["message"]["content"])

API key dibaca dari environment pemanggil dan hanya dikirim sebagai
header Authorization ke base_url yang diberikan. Client ini tidak
mencetak API key dan tidak menyimpan payload ke disk.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any


class PdpGuardError(Exception):
    """Error HTTP dari gateway. Badan respons tidak memuat API key."""

    def __init__(self, status: int, body: Any) -> None:
        self.status = status
        self.body = body
        code = ""
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and isinstance(error.get("code"), str):
                code = error["code"]
        pesan = f"PDP-Guard mengembalikan HTTP {status}"
        if code:
            pesan = f"{pesan} ({code})"
        super().__init__(pesan)


class PdpGuardClient:
    """Client sinkron untuk endpoint kompatibel OpenAI di PDP-Guard."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout_seconds: float = 120.0,
        user_agent: str = "pdp-guard-python-client/0.1.0",
    ) -> None:
        if not base_url or not base_url.strip():
            raise ValueError("base_url wajib diisi")
        if not api_key or not api_key.strip():
            raise ValueError("api_key wajib diisi")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._user_agent = user_agent

    def health_live(self) -> dict[str, Any]:
        """GET /health/live tanpa autentikasi."""
        return self._request_json("GET", "/health/live", authenticated=False)

    def health_ready(self) -> dict[str, Any]:
        """GET /health/ready tanpa autentikasi."""
        return self._request_json("GET", "/health/ready", authenticated=False)

    def chat_completions(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        **options: Any,
    ) -> dict[str, Any]:
        """POST /v1/chat/completions non-streaming.

        Opsi tambahan diteruskan apa adanya, misalnya temperature,
        max_tokens, tools, dan tool_choice. Gateway dapat menolak opsi
        yang tidak dikenal atau tidak diizinkan policy dengan fail-closed.
        """
        if options.get("stream"):
            raise ValueError(
                "stream=True memakai stream_chat_completions, bukan chat_completions"
            )
        payload: dict[str, Any] = {"model": model, "messages": messages}
        payload.update(options)
        return self._request_json("POST", "/v1/chat/completions", payload=payload)

    def stream_chat_completions(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        **options: Any,
    ) -> Iterator[dict[str, Any]]:
        """POST /v1/chat/completions streaming, menghasilkan event SSE terparse.

        Hanya berguna pada versi gateway yang mendukung streaming.
        Versi yang belum mendukung akan mengembalikan error dan client
        mengangkat PdpGuardError, tanpa jalan pintas ke upstream.
        """
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        payload.update(options)
        request = self._build_request(
            "POST",
            "/v1/chat/completions",
            payload=payload,
            accept="text/event-stream",
        )
        try:
            response = urllib.request.urlopen(  # noqa: S310, URL dari operator
                request, timeout=self._timeout_seconds
            )
        except urllib.error.HTTPError as exc:
            raise PdpGuardError(exc.code, self._read_error_body(exc)) from None
        with response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break
                if data:
                    yield json.loads(data)

    def post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """POST JSON terautentikasi ke path gateway lain yang dikenal operator."""
        if not path.startswith("/"):
            raise ValueError("path harus diawali garis miring")
        return self._request_json("POST", path, payload=payload)

    def _build_request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        authenticated: bool = True,
        accept: str = "application/json",
    ) -> urllib.request.Request:
        headers = {
            "Accept": accept,
            "User-Agent": self._user_agent,
        }
        if authenticated:
            headers["Authorization"] = f"Bearer {self._api_key}"
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        return urllib.request.Request(
            f"{self._base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> dict[str, Any]:
        request = self._build_request(
            method, path, payload=payload, authenticated=authenticated
        )
        try:
            with urllib.request.urlopen(  # noqa: S310, URL dari operator
                request, timeout=self._timeout_seconds
            ) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise PdpGuardError(exc.code, self._read_error_body(exc)) from None
        if not raw:
            return {}
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise PdpGuardError(502, {"error": {"code": "respons_tidak_valid"}})
        return parsed

    @staticmethod
    def _read_error_body(exc: urllib.error.HTTPError) -> Any:
        try:
            raw = exc.read()
        except OSError:
            return {}
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            # Jangan teruskan badan mentah yang tidak terstruktur ke log
            # pemanggil. Cukup tandai bahwa gateway mengembalikan error.
            return {"error": {"code": "http_error"}}
