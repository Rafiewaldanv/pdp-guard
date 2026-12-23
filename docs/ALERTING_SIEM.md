# Alerting dan SIEM PDP-Guard

Dokumen ini menjelaskan aturan alert dan format webhook untuk operator
yang mengarahkan log metadata PDP-Guard ke SIEM atau sistem alert
miliknya. Hanya metadata yang boleh keluar dari gateway: waktu,
request_id, tenant, key_prefix, policy_id, provider, action,
entity_counts, status_code, kode error, dan latency. Isi prompt,
response, tool_calls, PII, API key, dan kata sandi tidak boleh masuk
log, alert, webhook, atau SIEM.

Field yang tersedia persisnya bergantung versi gateway dan reverse
proxy operator. Verifikasi field pada versi yang dipasang, lalu petakan
status dan kode error di bawah ke field tersebut. Jangan menambahkan
field payload untuk memudahkan debug.

## Aturan alert awal

Ambang di bawah titik awal untuk dituning operator berdasarkan baseline
trafik staging dan produksi. Alert berulang untuk kejadian yang sama
harus dideduplikasi per tenant, key_prefix, dan kode error.

| Sinyal | Kondisi awal | Tingkat | Tindakan pertama |
| --- | --- | --- | --- |
| 401 unauthorized | Lebih dari 20 dalam 5 menit per key_prefix atau IP sumber | Tinggi | Dugaan API key bocor atau ditebak. Periksa tenant, pertimbangkan cabut kunci. |
| 403 terlarang | Lebih dari 10 dalam 5 menit dari reverse proxy atau policy | Tinggi | Periksa aturan WAF, policy, dan asal request. Gateway saat ini banyak memakai 503 untuk penolakan policy, jadi pantau keduanya. |
| 429 rate_limited | Lebih dari 50 dalam 5 menit per tenant | Sedang | Periksa klien yang berisik, kuota tenant, dan dugaan penyalahgunaan kunci. |
| 503 detector_unavailable | Satu kejadian saja | Kritis | Fail-closed bekerja, tetapi detector bermasalah. Periksa policy dan proses gateway. |
| 503 provider_not_allowed atau zdr_not_verified | Satu kejadian saja | Kritis | Konfigurasi provider atau verifikasi ZDR berubah. Jangan membuka provider tanpa peninjauan. |
| 503 upstream_blocked | Satu kejadian saja | Kritis | Dugaan SSRF atau allowlist egress salah. Periksa tujuan yang diblokir dari metadata dan perubahan konfigurasi. |
| 503 tokenize_vault_unavailable | Satu kejadian saja | Tinggi | Vault tokenisasi tidak tersedia. Request ditolak secara fail-closed sampai vault pulih. |
| 503 gateway_not_ready | Lebih dari 3 dalam 5 menit | Tinggi | Periksa health readiness, policy, detector, dan konfigurasi auth. |
| 502 upstream_error | Lebih dari 5 persen request dalam 10 menit | Sedang | Periksa status provider dan jaringan egress. Jangan mengalihkan ke provider lain tanpa policy. |
| 413 payload_too_large | Lebih dari 20 dalam 5 menit per tenant | Sedang | Periksa klien yang mengirim payload raksasa dan batas 1 MB. |
| Audit chain gagal verifikasi | Satu kejadian saja | Kritis | Bekukan perubahan, simpan bukti metadata, ikuti runbook insiden. |
| Health ready gagal | Dua probe berturut-turut dari pemantau eksternal | Tinggi | Periksa pod atau container, lalu eskalasi bila tidak pulih. |
| Egress ke tujuan tidak dikenal | Satu kejadian dari firewall atau proxy egress | Kritis | Dugaan SSRF atau konfigurasi salah. Blokir tujuan dan ikuti runbook insiden. |

## Format webhook

Webhook dikirim sistem alert operator, bukan oleh gateway secara
langsung, kecuali versi gateway yang dipasang menyatakan lain. Badan
webhook hanya metadata:

```json
{
  "event": "pdp_guard.alert",
  "alert_id": "alert-20261222-0001",
  "severity": "critical",
  "rule": "fail_closed_detector_unavailable",
  "occurred_at": "2026-12-22T16:00:00Z",
  "environment": "production",
  "tenant_id": "00000000-0000-0000-0000-000000000001",
  "key_prefix": "pdp_live_abcd",
  "policy_id": "id-standard-v1",
  "provider": "openai_api",
  "status_code": 503,
  "error_code": "detector_unavailable",
  "request_id": "req-contoh-0001",
  "count_5m": 3,
  "runbook": "docs/RUNBOOK_INSIDEN_3X24.md"
}
```

Aturan pengiriman webhook:

- Kirim hanya lewat HTTPS ke endpoint operator.
- Tandatangani badan webhook dengan HMAC-SHA256 memakai secret webhook
  operator, misalnya header `X-PDP-Signature: sha256=<hex>`, dan sertakan
  header waktu agar penerima menolak kiriman lama yang diputar ulang.
- Ulangi pengiriman dengan backoff terbatas dan kunci idempotensi
  `alert_id`, agar penerima dapat mendeduplikasi.
- Jangan menaruh secret webhook, API key gateway, atau payload di badan
  webhook, URL, atau header selain tanda tangan.
- Penerima webhook memvalidasi tanda tangan sebelum bertindak dan
  membatasi ukuran badan yang diterima.

## Pemetaan ke SIEM

- Kirim log JSON metadata apa adanya bila SIEM mendukung JSON. Untuk
  SIEM yang meminta format lain, petakan field metadata yang sama ke
  CEF atau format operator tanpa menambah isi payload.
- Indeks utama yang disarankan: waktu, tenant_id, key_prefix,
  policy_id, provider, action, status_code, error_code, request_id.
- entity_counts disimpan sebagai jumlah per jenis entitas saja, bukan
  nilai entitasnya.
- Retensi log mengikuti kebijakan operator dan kebutuhan auditnya.
  Akses ke SIEM dibatasi per peran dan dicatat.
- Uji aturan alert dengan kejadian sintetis di staging: kunci salah
  untuk 401, request berlebih untuk 429, dan detector dimatikan di
  staging untuk 503 fail-closed. Jangan menguji dengan data pribadi asli.
