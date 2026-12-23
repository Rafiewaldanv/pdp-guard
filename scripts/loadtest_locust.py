"""Load test PDP-Guard memakai Locust.

Environment wajib:
    PDP_BASE_URL   misalnya http://127.0.0.1:8000
    PDP_API_KEY    API key klien dari secret manager operator
Environment opsional:
    PDP_MODEL      default model-contoh

Contoh:
    PDP_BASE_URL=http://127.0.0.1:8000 PDP_API_KEY=dari-secret-manager \
        locust -f scripts/loadtest_locust.py --headless -u 5 -r 1 -t 1m

Jalankan ke staging atau mock upstream. Load test ke upstream berbayar
menimbulkan biaya dan dapat menyentuh rate limit provider. Payload di
bawah teks sintetis tanpa data pribadi. Locust hanya dibutuhkan untuk
menjalankan file ini, bukan dependensi runtime gateway.
"""

from __future__ import annotations

import os

from locust import HttpUser, between, task

BASE_URL = os.environ.get("PDP_BASE_URL", "").rstrip("/")
API_KEY = os.environ.get("PDP_API_KEY", "")
MODEL = os.environ.get("PDP_MODEL", "model-contoh")

if not BASE_URL:
    raise RuntimeError("PDP_BASE_URL kosong")
if not API_KEY:
    raise RuntimeError("PDP_API_KEY kosong")


class PdpGuardUser(HttpUser):
    """Pengguna sintetis yang memanggil health check dan chat completions."""

    host = BASE_URL
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        self.client.headers.update(
            {
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json",
            }
        )

    @task(1)
    def health_ready(self) -> None:
        with self.client.get(
            "/health/ready", name="GET /health/ready", catch_response=True
        ) as response:
            if response.status_code != 200:
                response.failure(f"health ready HTTP {response.status_code}")

    @task(4)
    def chat_completions(self) -> None:
        payload = {
            "model": MODEL,
            "messages": [
                {"role": "user", "content": "Halo, balas satu kalimat singkat."}
            ],
            "max_tokens": 32,
            "temperature": 0,
        }
        with self.client.post(
            "/v1/chat/completions",
            json=payload,
            name="POST /v1/chat/completions",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                # Jangan catat badan respons ke hasil load test.
                response.failure(f"chat HTTP {response.status_code}")
