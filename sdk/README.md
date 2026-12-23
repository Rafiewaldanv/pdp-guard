# SDK PDP-Guard

Client tipis untuk memanggil gateway PDP-Guard lewat endpoint kompatibel
OpenAI `POST /v1/chat/completions` dan health check `/health/live` serta
`/health/ready`. Kedua client tidak punya dependensi tambahan.

## Python

`python/pdp_guard_client.py` hanya memakai pustaka standar Python
(`urllib`), jadi tidak perlu memasang paket apa pun.

```python
import os
import sys

sys.path.insert(0, "sdk/python")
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
```

Streaming tersedia lewat `stream_chat_completions` dan menghasilkan event
SSE terparse. Metode itu hanya berhasil pada versi gateway yang sudah
mendukung streaming. Versi yang belum mendukung mengembalikan error.

## JavaScript

`javascript/pdp-guard-client.mjs` memakai `fetch` bawaan Node.js 18 atau
lebih baru.

```js
import { PdpGuardClient } from "./sdk/javascript/pdp-guard-client.mjs";

const client = new PdpGuardClient({
  baseUrl: process.env.PDP_BASE_URL,
  apiKey: process.env.PDP_API_KEY,
});
console.log(await client.healthReady());
const hasil = await client.chatCompletions({
  model: process.env.PDP_MODEL ?? "model-contoh",
  messages: [{ role: "user", content: "Halo, balas singkat." }],
});
console.log(hasil.choices[0].message.content);
```

Streaming tersedia lewat `streamChatCompletions` sebagai async generator
event SSE terparse, dengan syarat dukungan gateway yang sama seperti di atas.

## Keamanan pemakaian

- Baca `PDP_BASE_URL`, `PDP_API_KEY`, dan `PDP_MODEL` dari environment atau
  secret manager aplikasi pemanggil. Jangan menulis API key asli di kode.
- Jangan menaruh API key di kode browser publik. Aplikasi web memanggil
  backend sendiri, lalu backend memanggil PDP-Guard.
- Error HTTP diangkat sebagai `PdpGuardError` dengan status dan badan error
  terstruktur dari gateway. Client tidak mencetak API key dan tidak
  menyimpan payload ke disk.
- Gateway dapat menolak request secara fail-closed, misalnya policy,
  detector, provider, atau verifikasi ZDR bermasalah. Tangani error itu
  sebagai penolakan, bukan alasan memanggil upstream secara langsung.
