# Checklist Gerbang Fase PDP-Guard

Status diisi dari bukti nyata. Klaim lulus hanya bila ada output perintah
yang mendukung. Item belum terverifikasi ditulis apa adanya.

## Fase 0 Fondasi dan Golden Corpus

- [x] Struktur modular monolith gateway, control plane, domain, crypto,
  policy, db, tests, deploy, CI. Bukti: daftar file repo dan ruff bersih.
- [x] Golden corpus sintetis minimal 500. Bukti: 570 contoh, recall
  1,0000 dan false positive 0 pada corpus buatan sendiri.
- [x] SECURITY.md dan ADR invariant. Bukti: docs/ADR-0001.
- [x] Tanpa data asli. Bukti: generator corpus deterministik sintetis.

## Fase 1 Data Plane Non-Streaming

- [x] Detector google-re2 entitas Indonesia dan secret.
- [x] Fail-closed detector, policy, ZDR, SSRF. Bukti:
  tests/security/test_fail_closed.py dan test_fail_closed_matrix.py.
- [x] Zero-log-leak stdout, stderr, log aplikasi, audit, error response.
  Bukti: tests/security/test_zero_log_leak.py.
- [x] ReDoS 1 MB di bawah 200 ms pada pola tes, stress semua pola di
  test_fail_closed_matrix.py.

## Fase 2 SSE, PostgreSQL RLS, Redis, Audit Async

- [x] SSE overlap buffer split-position setiap entitas, block membatalkan.
  Bukti: tests/streaming/test_sse_buffer.py.
- [x] PostgreSQL RLS lintas tenant gagal, WITH CHECK, audit append-only.
  Bukti: tests/integration dengan PostgreSQL 16 sungguhan lewat pgserver.
- [x] Redis token bucket, daily cap, vault TTL maksimal 300 detik.
  Bukti: fakeredis di tes. Redis server sungguhan belum terverifikasi
  karena binary tidak tersedia di lingkungan pembuat.
- [x] Audit async antrean terbatas, hash-chain per tenant, verify-chain.
  Bukti: integration test dan smoke test server sungguhan.

## Fase 3 Control Plane

- [x] Argon2id, JWT EdDSA 15 menit alg pinning, refresh revocable,
  MFA TOTP wajib role privileged, RBAC.
- [x] API key tampil sekali, revoke instan, policy shadow ke promote dan
  rollback, upstream BYOK envelope, ZDR registry.
- [x] Audit cursor pagination, DPIA JSON CSV PDF stdlib, ROPA, insiden
  deadline 72 jam dan export bundle.
- [x] Anthropic messages dan embeddings lewat pipeline sama.
- [x] Dashboard HTML CSS JS lokal, label form di atas input, tanpa CDN.

## Fase 4 Hardening

- [x] Security headers, CORS eksplisit, alert webhook SIEM bertanda
  tangan HMAC metadata saja.
- [x] Backup dan restore PostgreSQL nyata. Bukti: smoke test pg_dump dan
  pg_restore, termasuk perbaikan bug --dbname yang ditemukan audit.
- [x] Rotasi KEK envelope teruji fungsi, prosedur rotasi pepper tertulis.
- [x] Benchmark lokal dan script load test k6 serta locust.
  Load test sungguhan belum dijalankan karena k6 dan locust tidak ada.
- [x] Semgrep lokal dan registry, Bandit, pip-audit dijalankan.
  Hasil persis di docs/LAPORAN_AUDIT_FINAL.md.
- [x] Schemathesis dijalankan. Temuan Allow header 405 diperbaiki.
  Sisa kegagalan adalah 503 fail-closed tanpa database yang dihitung
  server error oleh Schemathesis.
- [ ] OWASP ZAP belum dijalankan, tool tidak tersedia.
- [ ] Trivy dan gitleaks belum dijalankan, tool tidak tersedia.
  Grep secret manual dan pip-audit sudah dijalankan.

## Fase 5 Ekspansi

- [x] Plugin ContentInspector, adapter NER HTTP timeout dan circuit
  breaker default mati, OCR gagal tertutup bila tool absen.
- [ ] Ekstraktor PDF menunggu persetujuan dependensi di luar stack.
  Saat ini gagal tertutup. DPIA PDF memakai generator stdlib.
- [x] Helm chart dan Terraform skeleton. Belum teruji helm lint,
  terraform validate, atau apply karena tool tidak tersedia.
- [x] ADR strangler berbasis benchmark: tetap Python.
- [x] SDK Python stdlib dan JavaScript fetch.
- [x] Docs deployment VPS dan runbook insiden 3 x 24 jam.

## Portabilitas

- [x] Grep import dan config internal platform bersih di file sumber.
- [x] YAML compose, Helm, CI, dan semgrep terparse.
- [ ] Docker build dan compose up belum terverifikasi, docker tidak
  tersedia di lingkungan pembuat. Perintah bukti untuk operator:
  cd deploy/docker lalu
  docker compose --env-file ../../.env up --build -d
  lalu curl http://127.0.0.1:8000/health/ready

## v1.1 Batch A

- Selesai dan berhenti menunggu konfirmasi sebelum Batch B. Bukti, temuan, dan yang belum terverifikasi ada di docs/LAPORAN_BATCH_A_V1_1.md.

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
