# Laporan Audit Final PDP-Guard

Tanggal audit: 22 Desember 2026. Semua data uji sintetis. Laporan ini
tidak mengklaim produk aman mutlak, patuh hukum, atau bebas denda.
Status hanya sejauh bukti output di bawah.

## Hasil per fase

Fase 0: repo modular monolith, CI, Docker, nginx, README, SECURITY, ADR,
evaluasi kelayakan, golden corpus sintetis 570 contoh.
Fase 1: gateway non-streaming, detector google-re2, crypto, policy YAML,
SSRF dan ZDR guard, fail-closed, zero-payload logging.
Fase 2: SSE overlap buffer, PostgreSQL RLS dan partisi audit, Redis rate
limit dan vault, audit async hash-chained, auth dan policy dari database.
Fase 3: control plane Argon2id, JWT EdDSA, MFA, RBAC, API key, policy
versioning, upstream BYOK, audit, DPIA, ROPA, insiden, dashboard lokal,
Anthropic messages, embeddings.
Fase 4: alert SIEM bertanda tangan, backup restore, rotasi KEK, benchmark,
load test script, fuzz, Schemathesis, Semgrep, Bandit, pip-audit.
Fase 5: plugin NER dan OCR, Helm, Terraform skeleton, ADR strangler,
SDK Python dan JavaScript, docs deployment dan runbook.
Checklist gerbang ada di docs/CHECKLIST_FASE.md.

## Perintah dan output nyata

- pytest penuh: 99 passed, 0 failed, 0 skipped, 0 warning pada
  verifikasi akhir. Angka final dicatat ulang dari ekstrak ZIP bersih.
- ruff check: All checks passed.
- mypy apps packages: Success, no issues found in 46 source files.
- bandit -c pyproject.toml -r apps packages: exit 0. B105 dan B107
  dilewati karena false positive string Bearer, nama entitas, dan default
  kosong webhook secret, dicatat di pyproject.toml.
- pip-audit -r requirements.txt: No known vulnerabilities found.
  Temuan awal pillow CVE-2026-137940 dari reportlab diselesaikan dengan
  mencabut reportlab dan menulis generator PDF stdlib.
- semgrep registry p/python dan p/security-audit: 220 rules, 105 files,
  0 findings setelah perbaikan query audit. Semgrep lokal .semgrep.yml:
  5 rules, 53 files, 0 findings. Versi semgrep 1.190.0, bandit 1.9.4.
- corpus: 570 contoh, true positive 440, false positive 0, false
  negative 0, recall 1,0000. Corpus buatan sendiri, bukan bukti akurasi
  dunia nyata.
- benchmark python -m scripts.benchmark: pindai 1580 karakter p50
  0,085 ms, p95 0,118 ms, adversarial 1 MB 219,9 ms pada pola benchmark,
  stream p95 6,892 ms. Tes ReDoS pola PRD 1 MB di bawah 200 ms.
- smoke test server sungguhan PostgreSQL 16: migrasi 0, health ready,
  register 201, MFA 200, API key 201, chat 200 tanpa NIK bocor, SSE 200
  tanpa NIK bocor dengan placeholder dan DONE, embeddings 200, messages
  200, verify-chain valid true 4 record, dashboard 200, backup 0,
  restore 0 setelah perbaikan bug --dbname, NIK tidak ada di log.
- Schemathesis: temuan 405 tanpa Allow header diperbaiki. Sisa kegagalan
  adalah 503 fail-closed control plane tanpa database yang dihitung
  server error dan status tidak terdokumentasi oleh Schemathesis.

## Temuan audit dan perbaikan

- Middleware replay membuat deteksi disconnect SSE selalu benar.
  Diperbaiki delegasi receive ke koneksi asli.
- Header x-accel-buffering ganda. Diperbaiki deduplikasi header keamanan.
- Token bucket Lua tidak portabel di fakeredis. Diganti WATCH dan MULTI.
- Restore script gagal tanpa --dbname. Diperbaiki dan diuji ulang nyata.
- Query audit string concatenation ditandai Semgrep. Diganti query literal
  terpisah dengan parameter terikat.
- Reportlab menarik pillow rentan tanpa fix. Dicabut, PDF stdlib.
- Dependensi di luar stack pypdf dan python-multipart dicabut.
  Ekstraktor PDF menunggu persetujuan, gagal tertutup.
- Registrasi tenant dapat dimatikan operator, login dibatasi percobaan
  gagal, policy_id API key divalidasi milik tenant, upstream config
  divalidasi provider dan HTTPS, NER plugin disambungkan ke pipeline,
  shadow mode streaming tidak mengubah teks, webhook alert ditandatangani.

## Belum terverifikasi

- Docker build, compose up, helm lint, terraform validate dan apply,
  nginx -t, k6, locust, ZAP, Trivy, gitleaks: tool tidak tersedia.
  YAML terkait terparse. Perintah bukti Docker ada di checklist.
- Redis server sungguhan belum diuji, baru fakeredis. PostgreSQL 16
  sungguhan sudah diuji lewat pgserver.
- Upstream LLM berbayar sungguhan belum diuji. Mock upstream demo dan
  mock transport tes yang dipakai.
- TOCTOU DNS rebinding sempit masih ada, pinning IP belum dibuat.
- Anchor WORM eksternal audit belum dibuat.
- NER dan OCR layanan operator sungguhan belum diuji, adapter dan
  fail-closed yang teruji.

## Cara menjalankan

Lihat README.md. Demo lokal tanpa database dan mode multi-tenant penuh
dengan PostgreSQL dan Redis dijelaskan langkah demi langkah, termasuk
migrasi Alembic, generate JWT dan KEK, dashboard, dan Docker Compose.

## v1.1 Batch A

Audit dan hardening P0 selesai. Lihat docs/LAPORAN_BATCH_A_V1_1.md untuk temuan file dan baris, perintah, output, serta daftar belum terverifikasi. Batch B belum dikerjakan.

## Perintah verifikasi di mesin lokal operator

Prasyarat: Docker dengan Compose v2, Python 3.12, dan untuk baris
terpisah di bawah: helm, terraform, trivy, gitleaks, k6, locust, dan
OWASP ZAP. Semua perintah dijalankan dari root repo kecuali disebut
lain. Bagian ini daftar perintah, bukan klaim sudah lulus.

Docker dan stack penuh, hasil diharapkan health ready 200:

```bash
cp .env.example .env
# Isi semua secret di .env, termasuk POSTGRES_PASSWORD dan
# PDP_APP_RUNTIME_PASSWORD yang aman untuk URL.
docker build -f deploy/docker/Dockerfile -t pdp-guard:local .
cd deploy/docker
docker compose --env-file ../../.env up --build -d
docker compose --env-file ../../.env ps
curl -fsS http://127.0.0.1:8000/health/ready
docker compose --env-file ../../.env logs gateway --tail 50
docker compose --env-file ../../.env down
```

Redis dan Valkey asli, hasil diharapkan PONG dan pytest hijau dengan
REDIS_URL menunjuk server itu:

```bash
docker run -d --name pdp-redis -p 127.0.0.1:6379:6379 redis:7-alpine
docker exec pdp-redis redis-cli ping
REDIS_URL=redis://127.0.0.1:6379/0 pytest tests/security/test_redis_and_endpoints.py -q
docker rm -f pdp-redis
# Valkey: ganti image menjadi valkey/valkey:8-alpine dan redis-cli
# menjadi valkey-cli, ulangi perintah yang sama.
```

Nginx, Helm, Terraform, hasil diharapkan syntax ok, lint lulus,
validate sukses:

```bash
docker run --rm -v "$PWD/deploy/nginx/nginx.conf:/etc/nginx/nginx.conf:ro" nginx:1.27-alpine nginx -t
helm lint deploy/helm/pdp-guard
helm template pdp-guard deploy/helm/pdp-guard > /tmp/pdp-rendered.yaml
cd deploy/terraform && terraform fmt -check && terraform init -backend=false && terraform validate && cd ../..
```

Trivy dan gitleaks, hasil diharapkan tanpa temuan HIGH atau CRITICAL
yang belum ditriase dan tanpa secret:

```bash
trivy image --severity HIGH,CRITICAL --ignore-unfixed pdp-guard:local
trivy fs --scanners vuln,secret,misconfig .
gitleaks detect --source . --config .gitleaks.toml --verbose
```

k6 dan locust ke staging atau mock upstream, bukan produksi, hasil
diharapkan error rate dan latensi sesuai ambang operator:

```bash
python scripts/mock_upstream.py
k6 run scripts/loadtest_k6.js
locust -f scripts/loadtest_locust.py --headless -u 20 -r 5 -t 2m --host http://127.0.0.1:8000
```

OWASP ZAP baseline ke staging dengan docs aktif hanya di staging:

```bash
docker run --rm -t ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t http://host.docker.internal:8000
```

CI GitHub: workflow .github/workflows/ci.yml menjalankan service
PostgreSQL 16 dan Redis asli, pytest, ruff, mypy, Bandit, Semgrep
lokal --metrics=off, pip-audit, gitleaks, docker build, Trivy,
nginx -t, helm lint, dan terraform validate. Workflow itu belum
dijalankan di GitHub dari lingkungan pembuat.


## Perbaikan v1.1.1 dari pengujian lokal Rafie 23 Desember 2026

- Compose: cap_drop ALL tanpa cap_add membuat postgres:16-alpine gagal
  start dan redis:7-alpine crash loop di mesin Rafie. Sekarang postgres
  cap_add CHOWN, DAC_OVERRIDE, FOWNER, SETGID, SETUID dan redis CHOWN,
  DAC_OVERRIDE, SETGID, SETUID, persis temuan Rafie. Gateway dan
  migrate tetap tanpa cap_add. Docker tidak tersedia di lingkungan
  pembuat, jadi perbaikan ini belum terverifikasi ulang di sini dan
  wajib dibuktikan ulang di mesin Rafie dengan docker compose up.
- RLS partisi anak audit: migrasi 0003 plus perbaikan migrasi 0001,
  0002, dan scripts/ensure_audit_partitions.py. Semua partisi anak
  ENABLE + FORCE RLS dan policy isolasi, grant langsung app_runtime di
  anak dicabut. Tes integrasi PostgreSQL nyata meniru bukti Rafie.
- Tes timing ReDoS tidak lagi flaky di WSL2: median 3 run dengan
  ambang berjustifikasi, assertion fail-closed tidak berubah.
Detail perintah dan output di docs/LAPORAN_V1_1_1.md.
