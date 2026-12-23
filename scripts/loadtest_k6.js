// Load test PDP-Guard memakai k6.
//
// Environment wajib:
//   PDP_BASE_URL   misalnya http://127.0.0.1:8000
//   PDP_API_KEY    API key klien dari secret manager operator
// Environment opsional:
//   PDP_MODEL      default model-contoh
//   PDP_VUS        default 5
//   PDP_DURATION   default 1m
//
// Contoh:
//   PDP_BASE_URL=http://127.0.0.1:8000 PDP_API_KEY=dari-secret-manager \
//     k6 run scripts/loadtest_k6.js
//
// Jalankan ke staging atau mock upstream. Load test ke upstream berbayar
// menimbulkan biaya dan dapat menyentuh rate limit provider. Payload di
// bawah teks sintetis tanpa data pribadi.
import http from "k6/http";
import { check, fail, sleep } from "k6";

const baseUrl = (__ENV.PDP_BASE_URL || "").replace(/\/+$/, "");
const apiKey = __ENV.PDP_API_KEY || "";
const model = __ENV.PDP_MODEL || "model-contoh";

if (!baseUrl) {
  fail("PDP_BASE_URL kosong");
}
if (!apiKey) {
  fail("PDP_API_KEY kosong");
}

export const options = {
  vus: Number(__ENV.PDP_VUS || 5),
  duration: __ENV.PDP_DURATION || "1m",
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<2000"],
    checks: ["rate>0.99"],
  },
};

const headers = {
  Authorization: `Bearer ${apiKey}`,
  "Content-Type": "application/json",
};

export default function () {
  const health = http.get(`${baseUrl}/health/ready`);
  check(health, {
    "health ready 200": (res) => res.status === 200,
  });

  const payload = JSON.stringify({
    model,
    messages: [
      { role: "user", content: "Halo, balas satu kalimat singkat." },
    ],
    max_tokens: 32,
    temperature: 0,
  });
  const chat = http.post(`${baseUrl}/v1/chat/completions`, payload, {
    headers,
    tags: { name: "chat_completions" },
  });
  check(chat, {
    "chat 200": (res) => res.status === 200,
    "chat bukan 401 atau 429": (res) => res.status !== 401 && res.status !== 429,
  });

  sleep(1);
}
