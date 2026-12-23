# Laporan Audit dan Hardening v1.1 Batch B

Batch B P1 selesai setelah persetujuan Rafie. Laporan ini hanya
mengutip perintah yang benar-benar dijalankan dan outputnya. Tool yang
tidak tersedia ditulis di bagian Belum Terverifikasi.

## 6. Pecah monolit control plane

apps/control_plane/routers.py 46.635 byte dihapus, diganti paket
apps/control_plane/routers/ berisi common.py, auth_routes.py,
tenants.py, api_keys.py, policies.py, upstreams.py, audit.py,
incidents.py, compliance.py, dan __init__.py perakit. File terbesar
auth_routes.py 12.165 byte. Segmen fungsi dipindah verbatim.

Bukti kontrak tidak berubah: snapshot OpenAPI sebelum refactor 29 path
dengan sha256 daftar path dan methods
705d2b3f58631e589893f5ad4284dfb356c00ea6d51f92dfff26a4f4b56a2e38,
sesudah refactor hash sama dan perbandingan spec OpenAPI penuh
identik. Snapshot itu dikunci test
tests/unit/test_batch_b_contracts.py.

## 7. Corpus adversarial

tests/corpus/adversarial_id.jsonl berisi 240 kasus dari
tests/corpus/generate_adversarial.py: NIK terpisah spasi, strip, titik,
digit full-width, PII menempel, singkatan a/n, No. KTP:, rek., serta
jebakan epoch 13 digit, resi dan invoice 15 sampai 16 digit, UUID, git
SHA, nominal Rupiah, ekstensi telepon, tanggal, dan SKU.

Detector diperbaiki untuk bentuk yang wajar tertangkap: normalisasi
digit full-width 1-ke-1 di re2_engine.py sehingga span tetap valid, dan
rangkaian digit terpisah pemisah yang diklasifikasi validator dan
konteks yang sama untuk NIK, NPWP16, BPJS, dan rekening.

Metrik terpisah, perintah pytest tests/unit/test_corpus_metrics.py -s:

- golden 570: recall 440/440 = 1,0000, false positive 0/160 = 0,0000.
  Corpus buatan sendiri, bukan bukti akurasi dunia nyata.
- adversarial 240: recall 102/132 = 0,7727, false positive
  0/108 = 0,0000.

Miss adversarial seluruhnya 30 kasus batas desain: NIK Base64 10,
URL-encoded per digit 10, JSON unicode escape per digit 10. Ketiganya
belum terdeteksi dan dicatat di SECURITY.md, bukan diklaim tertangkap.

## 8. Profil adversarial 1 MB

Sebelum: scripts/benchmark.py adversarial_1mb_ms 230,5 pada run
pertama sesi ini dan 219,5, 218,9, 217,6 ms pada tiga run langsung.
Profil cProfile menunjukkan looks_like_random_secret di entropy.py
dominan, sekitar 145 ms dari 220 ms, karena empat pemindaian any() per
karakter atas 4.976 token panjang. Tiap pola RE2 sekitar 2,8 ms per
scan 1 MB.

Perbaikan: jalur cepat ASCII berbasis operasi C di entropy.py dengan
semantik identik, plus prefilter eksak email wajib @, NPWP terformat
wajib titik dan strip, dan kartu grouped wajib pemisah di
re2_engine.py.

Sesudah, pola benchmark yang sama: adversarial_1mb_ms 80,2 dan 85,7,
run langsung 76,3, 80,2, 75,5, 82,1, 92,6 ms, findings 0. Target di
bawah 200 ms tercapai pada mesin ini. ADR-0002 diperbarui dengan angka
dan penjelasan batas berikutnya.

## 9. Lockfile hash dan reporting

Temuan nyata: requirements-lock.txt lama adalah freeze lingkungan
audit yang tercampur dependensi semgrep, 118 paket, dan tidak lengkap
untuk --require-hashes karena python-multipart dari mcp tidak ada.
Lock diregenerasi dari venv bersih requirements-dev.txt menjadi 80
paket. requirements-lock-hashed.txt berisi 1.730 hash SHA-256 seluruh
file rilis PyPI per versi dari scripts/generate_hashed_lock.py,
sehingga lintas platform. Bukti: pip install --dry-run
--require-hashes -r requirements-lock-hashed.txt di venv baru exit 0.

Reporting pasca reportlab: dpia_pdf di apps/control_plane/reporting.py
adalah generator PDF stdlib yang nyata, bukan kode mati, jadi tidak
dihapus. Ekspor DPIA JSON, CSV, dan PDF serta ROPA CSV dikunci test
test_ekspor_dpia_json_csv_pdf_stdlib. Ekstraktor PDF untuk OCR tetap
menunggu persetujuan dependensi dan gagal tertutup.

## 10. CI

.github/workflows/ci.yml ditulis ulang dari 721 menjadi 4.184 byte:
tiga job test, security, infra. Service PostgreSQL 16 dan Redis 7
asli, migrasi Alembic ke service, ping Redis, pytest unit, security,
streaming, integration, ruff, mypy, Bandit, Semgrep lokal
--metrics=off, pip-audit, gitleaks, docker build, Trivy, nginx -t,
helm lint dan render, terraform fmt dan validate. Action dipin versi
spesifik, permissions contents read saja. YAML terparse lokal.
Workflow belum dijalankan di GitHub dari lingkungan ini.

## 11. Portabilitas, Helm, Compose

Grep muse, sandbox, /mnt/, path home pembuat, dan @hatch pada file
sumber: bersih, exit 1 tanpa temuan. URL hardcode yang tersisa adalah
default upstream OpenAI yang dapat diganti env, awalan https pada
validasi upstream, dan host PyPI pada generator hash lock.

Helm values dan deployment sudah memuat readOnlyRootFilesystem,
runAsNonRoot, drop ALL, allowPrivilegeEscalation false, dan seccomp
RuntimeDefault. Batch B menambah lifecycle terminationGracePeriod
45 detik dan preStop sleep 10 detik untuk drain SSE, resources dan
probes sudah ada. Compose sudah memakai env wajib :?error untuk
password, healthcheck, read_only gateway, dan cap_drop ALL. YAML
compose, values, Chart, CI, dan semgrep terparse lokal. Helm lint dan
docker compose up belum terverifikasi karena tool tidak tersedia.

## 12. Rename runbook

docs/RUNBOOK_INSINDEN_3X24.md menjadi docs/RUNBOOK_INSIDEN_3X24.md.
Semua tautan diperbarui, grep sisa typo INSINDEN bersih exit 1.
Referensi routers.py pada LAPORAN_BATCH_A_V1_1.md dipertahankan sebagai
catatan historis Batch A.

## 13. Perintah lokal operator

docs/CHECKLIST_FASE.md dan docs/LAPORAN_AUDIT_FINAL.md ditambah daftar
perintah satu-per-satu untuk Docker, Redis dan Valkey asli, Nginx,
Helm, Terraform, Trivy, gitleaks, k6, locust, dan ZAP, lengkap
prasyarat dan hasil yang diharapkan, tanpa klaim sudah lulus.

## Verifikasi akhir

- pytest tests: 131 tests collected, semua lulus, 0 failed,
  0 skipped, 0 warning pada repo.
- ruff check .: All checks passed.
- mypy apps packages scripts: Success, 64 source files.
- bandit -q -r apps packages scripts -c pyproject.toml: exit 0.
- pip-audit -r requirements.txt: No known vulnerabilities found.
- semgrep --metrics=off --config .semgrep.yml apps packages scripts:
  5 rules, 64 files, 0 findings.
- Smoke server nyata mock upstream demo: health ready 200, chat 200,
  upstream hanya menerima NIK teredaksi [NIK_1] termasuk bentuk
  terpisah spasi, NIK tidak ada di log gateway.
- Verifikasi ZIP bersih dicatat di laporan pengiriman Batch B.

## Belum terverifikasi

Docker build dan compose up, Helm lint, Terraform validate, nginx -t,
Redis dan Valkey server asli, Trivy, gitleaks, ZAP, k6, locust, dan CI
di GitHub belum dijalankan karena tool atau akses tidak tersedia di
lingkungan ini. Upstream LLM berbayar belum diuji. NIK Base64,
URL-encoded per digit, dan JSON unicode escape per digit belum
terdeteksi. Tidak ada klaim aman, patuh hukum, atau bebas denda.
