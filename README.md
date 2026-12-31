# PDP-Guard

AI Privacy Gateway dan PII redaction proxy kompatibel OpenAI dan Anthropic
untuk mendukung kepatuhan UU PDP dan PP 33/2026 di Indonesia. Aplikasi
klien cukup mengganti base_url ke gateway ini. Sebelum request diteruskan
ke penyedia LLM, gateway mendeteksi dan meredaksi, memblokir, atau
mentokenisasi data pribadi Indonesia dan secret, memeriksa kebijakan Zero
Data Retention (ZDR) dan allowlist egress, memindai response non-stream
dan streaming SSE, dan mencatat audit metadata hash-chained tanpa isi teks.

PDP-Guard adalah technical control dan alat audit readiness bersama PPDP
dan penasihat hukum. Produk ini bukan jaminan bebas denda dan tidak
mengklaim otomatis membuat perusahaan patuh UU PDP.

Status: Fase 0 sampai Fase 5 PRD sudah diimplementasikan. Gateway chat,
embeddings, dan Anthropic messages, streaming SSE overlap buffer,
PostgreSQL RLS multi-tenant, Redis rate limit dan vault, control plane
dengan MFA dan RBAC, dashboard, ekspor DPIA, ROPA, dan insiden, alert
SIEM, plugin NER dan OCR opsional, Helm, Terraform skeleton, dan SDK
klien sudah ada. Batas yang belum terverifikasi di lingkungan pembuat
dicatat apa adanya di docs/LAPORAN_AUDIT_FINAL.md.

Evaluasi kelayakan: Timing 9,5/10, Portofolio 9,5/10, Risiko Teknis Solo
6/10, Risiko Hukum dan Trust 7/10. Putusan Strong GO. Detail di
docs/EVALUASI_KELAYAKAN.md.

## Prasyarat

- Python 3.12 atau lebih baru, pip, dan venv.
- PostgreSQL 16 dan Redis atau Valkey untuk mode multi-tenant penuh.
- Docker dan Docker Compose hanya bila memilih jalur kontainer.
- Tidak ada dependensi layanan internal pihak ketiga sebagai runtime.
  Aplikasi berjalan sama di mesin lokal atau VPS Linux baru dari README ini.

## Demo lokal tanpa database dan tanpa API key berbayar

Demo ini memakai scripts/mock_upstream.py, alat demo berlabel jelas yang
menggemakan pesan terakhir yang diterima upstream. Alat itu bukan backend
produksi. Tujuannya membuktikan PII sudah diredaksi sebelum sampai
upstream.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m scripts.generate_api_key
```

Salin baris PDP_API_KEY_HASH, PDP_API_KEY_PREFIX, dan PDP_API_KEY_PEPPER
dari keluaran CLI ke .env. Simpan API key mentah yang dicetak sekali untuk
dipakai pada curl. Lalu ubah .env untuk demo lokal:

```bash
PDP_POLICY_PATH=packages/policies/id-standard-v1.yaml
PDP_PROVIDER_ID=openai_api
PDP_UPSTREAM_BASE_URL=http://127.0.0.1:9000/v1
PDP_UPSTREAM_ALLOWLIST_EXTRA=127.0.0.1
PDP_ALLOW_HTTP_UPSTREAM=true
PDP_ALLOW_LOOPBACK_UPSTREAM_DEMO=true
PDP_AUDIT_SIGNING_KEY=ganti-dengan-string-acak-panjang-milik-operator
DATABASE_URL=
REDIS_URL=
```

Dua flag demo hanya untuk mock upstream loopback lokal dan wajib false di
produksi. Mode tanpa DATABASE_URL adalah mode demo satu tenant dari hash
environment. Jalankan mock upstream dan gateway di dua terminal:

```bash
set -a; source .env; set +a
uvicorn scripts.mock_upstream:app --host 127.0.0.1 --port 9000
```

```bash
set -a; source .env; set +a
uvicorn apps.gateway.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Uji health, chat, dan streaming. NIK pada contoh adalah data sintetis:

```bash
curl -s http://127.0.0.1:8000/health/live
curl -s http://127.0.0.1:8000/health/ready
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer <API_KEY_DARI_CLI>" \
  -H "Content-Type: application/json" \
  -d '{"model":"model-demo","messages":[{"role":"user","content":"Tolong cek NIK 3171011705900001 untuk pengajuan."}]}'
curl -s -N http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer <API_KEY_DARI_CLI>" \
  -H "Content-Type: application/json" \
  -d '{"model":"model-demo","stream":true,"messages":[{"role":"user","content":"Tolong cek NIK 3171011705900001 untuk pengajuan."}]}'
```

Response harus memuat [NIK_1] dan tidak memuat NIK mentah.

## Mode multi-tenant penuh dengan PostgreSQL dan Redis

Siapkan PostgreSQL 16 dan Redis, lalu isi .env:

```bash
DATABASE_URL=postgresql://app_runtime:<password-runtime>@localhost:5432/pdp_guard
PDP_MIGRATION_DATABASE_URL=postgresql://postgres:<password-owner>@localhost:5432/pdp_guard
PDP_APP_RUNTIME_PASSWORD=<password-runtime>
REDIS_URL=redis://localhost:6379/0
PDP_API_KEY_PEPPER=<string-acak-panjang>
PDP_AUDIT_SIGNING_KEY=<string-acak-panjang>
python -m scripts.generate_jwt_keys
```

Salin PDP_JWT_PRIVATE_KEY_PEM, PDP_JWT_PUBLIC_KEY_PEM, dan PDP_KEK_BASE64
dari keluaran CLI ke .env atau secret manager. Jalankan migrasi sebagai
owner, aplikasi berjalan sebagai app_runtime non-superuser:

```bash
set -a; source .env; set +a
alembic upgrade head
uvicorn apps.gateway.main:app --host 0.0.0.0 --port 8000 --no-access-log
```

Daftar tenant dan owner pertama, aktifkan MFA, lalu buat API key lewat
dashboard di http://localhost:8000/dashboard atau API /admin/v1. Role
owner, admin, dan auditor_ppdp wajib MFA aktif sebelum memakai endpoint
admin selain setup MFA.

## Control Plane UI

Dashboard di `/dashboard` adalah SPA modular Vanilla ES Modules tanpa
CDN dan tanpa Node runtime. Semua aset, termasuk font Public Sans dan
JetBrains Mono berlisensi OFL, disajikan lokal dari
`apps/control_plane/static/` di bawah CSP ketat. Halaman yang tersedia:
masuk dengan langkah MFA progresif, daftar tenant, setup MFA dengan QR
lokal di browser, ringkasan, API Keys, Policies, Upstream Providers,
Audit Trail, Compliance Center, Insiden, Tim dan RBAC, serta Akun dan
Keamanan. Tampilan mengikuti role: auditor PPDP bersifat baca saja
untuk kunci dan policy, developer tidak melihat audit dan ekspor.
Mode gelap tersedia lewat tombol di topbar. Keputusan desain, palet,
kontras WCAG, dan trade-off penyimpanan token ada di
docs/UI_UX_RESEARCH_AND_DESIGN_SYSTEM.md.

## Docker Compose standalone

```bash
cp .env.example .env
chmod 600 .env
# isi POSTGRES_PASSWORD, PDP_APP_RUNTIME_PASSWORD, pepper, audit key,
# JWT keys, dan KEK di .env
cd deploy/docker
docker compose --env-file ../../.env up --build -d
```

Compose menjalankan PostgreSQL, Redis, migrasi Alembic sekali jalan, lalu
gateway sebagai role `app_runtime`.

Cek status container dan endpoint kesehatan:

```bash
docker compose --env-file ../../.env ps -a
# Pastikan postgres, redis, gateway berstatus healthy, dan migrate Exited (0)

for u in /health/live /health/ready /dashboard; do
  printf "%s -> " "$u"
  curl -sS -o /dev/null -w "HTTP %{http_code}\n" "http://127.0.0.1:8000$u"
done
```

Setelah ketiganya `HTTP 200`, buka dashboard di `http://127.0.0.1:8000/dashboard`.

Lihat log jika ada layanan yang gagal naik:

```bash
docker compose --env-file ../../.env logs --tail=40 gateway
docker compose --env-file ../../.env logs --tail=40 migrate
```

Mematikan stack:

```bash
# Matikan container tanpa menghapus data database/Redis
docker compose --env-file ../../.env down

# Reset penuh (HAPUS volume database dan Redis)
docker compose --env-file ../../.env down -v
```

Demo gateway saja memakai profil demo:

```bash
docker compose --env-file ../../.env --profile demo up --build gateway-demo
```

## Endpoint

Data plane, auth Bearer API key PDP-Guard:

- POST /v1/chat/completions, non-stream dan SSE stream
- POST /v1/messages, Anthropic compatible, non-stream dan SSE
- POST /v1/embeddings
- GET /health/live dan GET /health/ready
- GET /dashboard

Control plane /admin/v1, auth JWT EdDSA 15 menit plus MFA dan RBAC:

- POST /admin/v1/auth/register, login, refresh, logout, mfa/setup,
  mfa/verify, GET /admin/v1/auth/me
- POST dan GET /admin/v1/users
- POST, GET, DELETE /admin/v1/api-keys
- POST, GET /admin/v1/policies, POST /admin/v1/policies/{id}/promote dan
  rollback
- POST dan GET /admin/v1/upstream-configs
- GET /admin/v1/audit/events, POST /admin/v1/audit/verify-chain
- POST /admin/v1/compliance/dpia-export dan ropa-export, format json,
  csv, dan pdf untuk DPIA
- POST, GET /admin/v1/incidents, POST
  /admin/v1/incidents/{id}/export-bundle

## Konfigurasi dan policy

Semua variabel yang dibaca kode ada di .env.example. Dua policy bawaan di
packages/policies: id-standard-v1.yaml dan id-banking-strict-v1.yaml.
Mode shadow mengamati tanpa mengubah payload. Mode enforce menerapkan
aksi. on_detector_error hanya menerima fail_closed. Custom rule regex
tenant wajib kompatibel google-re2 dan ditolak bila tidak valid.

Tokenize request-only menyimpan peta token hanya di RAM selama satu
request. Tokenisasi multi-turn memakai vault Redis terenkripsi AES-256-GCM
TTL maksimal 300 detik bila PDP_TOKENIZE_VAULT_REQUIRED=true dan klien
mengirim header x-pdp-session. Vault atau Redis gagal berarti request
ditolak 503.

Upstream sungguhan diarahkan lewat PDP_UPSTREAM_BASE_URL atau upstream
config per tenant di control plane dengan BYOK envelope encryption.
Hostname wajib allowlist dan IP hasil resolusi wajib publik. Flag ZDR
hanya boleh dinyalakan setelah operator memverifikasi persetujuan ZDR
atau DPA enterprise dengan vendor.

## Deteksi

Entitas: NIK 16 digit dengan validasi provinsi, tanggal kalender, dan
perempuan +40; NPWP 16 digit CoreTax dan 15 digit legacy; paspor RI
9 alfanumerik dan 7 sampai 8 digit lama dengan konteks; kartu kredit
13 sampai 19 digit dengan Luhn; BPJS 13 digit dengan konteks plus minus
40 karakter; nomor rekening dengan konteks; telepon +62 dan 08; email;
secret berpola prefix dan token acak berentropi Shannon tinggi. Semua
pemindaian teks user memakai google-re2. Modul re Python dilarang di jalur
produksi. Nama orang dan alamat bebas tersedia lewat plugin NER HTTP
opsional milik operator, default mati dan fail-closed bila aktif tetapi
layanan gagal.

## Pengujian dan audit

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
mypy apps packages
bandit -c pyproject.toml -r apps packages -q
pip-audit -r requirements.txt
python -m scripts.benchmark
```

Golden corpus sintetis 570 contoh ada di tests/corpus/golden.jsonl dan
corpus adversarial 240 kasus di tests/corpus/adversarial_id.jsonl dengan
metrik recall dan false positive terpisah. Batas jujur: NIK dalam
Base64, URL-encoded per digit, dan JSON unicode escape per digit belum
terdeteksi.

Install terverifikasi hash tersedia lewat
`pip install --require-hashes -r requirements-lock-hashed.txt`.
Integration test PostgreSQL memakai binary PostgreSQL 16 sungguhan lewat
pgserver bila terpasang, dan di-skip eksplisit bila tidak. Mock hanya
dipakai di tes untuk upstream dan pada scripts/mock_upstream.py sebagai
alat demo berlabel.

## Struktur repo

```text
apps/gateway/        Data plane: proxy, SSE, inspeksi, egress, audit
apps/control_plane/  Tenant, user, key, policy, audit, DPIA, dashboard
packages/domain/     Entity, policy schema, audit record
packages/crypto/     HMAC API key, envelope AES-256-GCM, hash-chain
packages/db/         Model SQLAlchemy, sesi RLS transaction-local
packages/policies/   Policy YAML bawaan
migrations/          Alembic, RLS, partisi audit, role app_runtime
tests/               Unit, security, streaming, corpus, integration
deploy/              Docker, nginx, Helm, Terraform skeleton
sdk/                 Client Python stdlib dan JavaScript fetch
scripts/             CLI key, mock demo, benchmark, backup, load test
docs/                ADR, deployment, runbook, alerting, laporan audit
```

## Dokumen lain

- SECURITY.md: invariant dan batasan jujur
- docs/DEPLOYMENT_VPS.md: deployment VPS, Oracle, dan BYOC
- docs/RUNBOOK_INSIDEN_3X24.md: runbook insiden
- docs/ALERTING_SIEM.md: alert dan webhook SIEM
- docs/ADR-0002-strangler-data-plane.md: keputusan strangler Go/Rust
- docs/LAPORAN_AUDIT_FINAL.md: hasil tes, benchmark, dan batas verifikasi
