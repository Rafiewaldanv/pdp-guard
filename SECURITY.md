# Kebijakan Keamanan PDP-Guard

## Invariant

- Zero-payload persistence: raw prompt, raw response, raw tool_calls,
  dan raw PII tidak ditulis ke disk, database, log, atau trace.
- Fail-closed: kegagalan detector, policy, ZDR, SSRF guard, Redis pada
  mode yang membutuhkannya, atau vault tokenisasi menolak request.
- Anti-ReDoS: pemindaian teks user hanya google-re2.
- Audit metadata hash-chained HMAC-SHA256 per tenant, antrean async
  terbatas dengan backpressure strict.
- API key klien disimpan hanya sebagai HMAC-SHA256 hash beserta prefix.
  Kunci mentah tampil sekali saat dibuat.
- PostgreSQL RLS aktif di semua tabel tenant dengan USING dan WITH CHECK.
  Runtime memakai role app_runtime non-superuser bukan owner, konteks
  tenant transaction-local set_config(..., true), audit append-only.
- Partisi anak audit_events wajib RLS sendiri (ENABLE + FORCE + policy
  isolasi) dan tanpa grant langsung ke app_runtime. PostgreSQL tidak
  mewariskan RLS induk ke anak; query langsung ke anak tanpa RLS anak
  bocor lintas tenant (temuan pengujian lokal 23 Des 2026, migrasi
  0003). Insert lewat induk tetap ter-routing tanpa grant anak.
  Partisi masa depan dari scripts/ensure_audit_partitions.py wajib
  memenuhi aturan yang sama, script menyembuhkan partisi lama tiap
  jalan. Owner tabel pun tunduk policy audit karena FORCE, jadi query
  pemeliharaan owner wajib menyetel app.current_tenant atau memakai
  role break-glass terpisah yang diaudit.
- JWT control plane EdDSA 15 menit dengan algorithm pinning, refresh
  token dapat dicabut, Argon2id, MFA TOTP wajib role privileged.
- SSE memakai overlap lookbehind buffer, bounded queue, pembatalan
  upstream saat klien putus atau entitas kritis bocor.

## Batasan jujur

- Mode tanpa DATABASE_URL adalah demo satu tenant dari hash environment,
  bukan multi-tenant. Mode penuh wajib PostgreSQL dan Redis.
- SSRF guard menyelesaikan DNS sekali, memvalidasi IP publik, lalu
  klien upstream koneksi langsung ke IP terpin dengan TLS SNI dan
  verifikasi sertifikat terhadap hostname asli serta header Host asli.
  Redirect upstream tidak diikuti. Body response dibatasi ukuran dan
  Accept-Encoding dikendalikan ke identity. Keterbatasan: jalur pinned
  memakai HTTP/1.1 satu koneksi per request, tanpa pooling.
- Flag demo loopback PDP_ALLOW_LOOPBACK_UPSTREAM_DEMO hanya untuk mock
  upstream lokal. Wajib false di produksi.
- NER nama dan alamat adalah plugin HTTP opsional milik operator, default
  mati. OCR dan PDF adalah plugin opsional yang gagal tertutup bila tool
  operator tidak terpasang.
- Status ZDR vendor tidak diasumsikan. Operator wajib memverifikasi
  persetujuan ZDR atau DPA enterprise sebelum menyalakan flag ZDR.
- Daily root digest bertanda tangan HMAC dapat diekspor lewat
  POST /admin/v1/audit/daily-digest. Batas ancaman: digest hanya
  membuktikan keadaan rantai saat ekspor. Admin database yang menulis
  ulang seluruh rantai sebelum ekspor pertama, atau operator yang tidak
  menyalin digest ke storage WORM eksternal, tetap tidak terdeteksi.
  Kunci tanda tangan yang bocor juga membatalkan bukti ini.
- Kunci JWT dan KEK ephemeral hanya untuk demo non-produksi. Mode
  produksi dengan database menolak start tanpa kunci JWT tetap dan KEK
  32 byte (fail-fast), termasuk placeholder secret, CORS wildcard,
  docs aktif, dan flag demo loopback atau HTTP.
- Envelope encryption v2 mengikat tenant_id dan konteks kolom/record
  sebagai AAD. Keyring KEK berversi (PDP_KEK_KEYRING dan
  PDP_KEK_CURRENT_ID) memungkinkan rotasi transisi: instance membaca
  key_id lama dan baru, menulis hanya current, lalu DEK dibungkus ulang.
- Auth API key dan policy dibaca dari database pada setiap request
  tanpa cache, sehingga revoke dan perubahan policy langsung terasa di
  semua replika. Konsekuensinya beban query database per request.
- Control plane memakai Bearer JWT saja, tanpa cookie sesi, sehingga
  CSRF tidak berlaku. Dashboard memakai CSP ketat tanpa unsafe-inline.
- Mode shadow meneruskan PII apa adanya untuk observasi dan memberi
  header x-pdp-shadow-warning. Jangan memakai shadow ke upstream yang
  belum terverifikasi ZDR di luar jendela validasi terbatas. Log shadow
  hanya memuat jenis entitas, jumlah, dan request_id.

## Posisi kepatuhan

PDP-Guard adalah technical control dan alat audit readiness bersama
PPDP dan penasihat hukum. Produk ini bukan jaminan bebas denda dan
tidak mengklaim otomatis membuat perusahaan patuh UU PDP.

## Melaporkan kerentanan

Laporkan temuan keamanan secara privat ke operator deployment.
Jangan sertakan PII asli atau secret asli pada laporan; gunakan
contoh sintetis.


## Batas deteksi encoding

Detector memindai teks apa adanya plus normalisasi digit full-width dan
digit terpisah pemisah. PII yang disembunyikan dalam Base64, URL-encoding
per digit, atau JSON unicode escape per digit belum terdeteksi; corpus
adversarial menghitungnya sebagai miss (recall adversarial 0,7727).
Jangan mengandalkan gateway untuk payload terenkode tanpa dekode di
aplikasi pengirim.
