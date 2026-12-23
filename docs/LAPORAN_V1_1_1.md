# Laporan Perbaikan v1.1.1 dari Pengujian Lokal Rafie

Sumber temuan: laporan pengujian Jalur 1 sampai 3 Rafie, 23 Desember
2026, Ubuntu 26.04 WSL2, Docker Desktop, i5-1135G7. Jalur 2 demo lulus
5/5 dan Jalur 3 stack Docker lulus dengan 2 temuan. Dokumen ini
mencatat perbaikan ketiga temuan, perintah yang benar-benar dijalankan
di lingkungan pembuat, dan yang belum terverifikasi.

## Temuan 1: cap_drop ALL tanpa cap_add di Compose

Bukti Rafie: postgres:16-alpine gagal start, chmod Operation not
permitted, gagal switch ke user postgres. redis:7-alpine crash loop,
setpriv setresuid failed Operation not permitted. Rafie memperbaikinya
lokal dengan cap_add minimal dan stack menjadi healthy.

Perbaikan di repo, persis temuan Rafie:

- deploy/docker/docker-compose.yml:127-132, postgres cap_add CHOWN,
  DAC_OVERRIDE, FOWNER, SETGID, SETUID, dengan komentar alasan
  entrypoint root turun ke user postgres.
- deploy/docker/docker-compose.yml:164-168, redis cap_add CHOWN,
  DAC_OVERRIDE, SETGID, SETUID, komentar setpriv dan chown /data.
- Gateway, gateway-demo, dan migrate diaudit: tetap cap_drop ALL
  tanpa cap_add, karena prosesnya langsung non-root dan tidak ganti
  user atau chown. Bukti Rafie sendiri: gateway healthy uid 999
  CapEff 0, migrate Exited 0, sebelum cap_add ditambah ke postgres
  dan redis.

Verifikasi di sini: YAML compose terparse, hasil per layanan gateway
cap_add None, gateway-demo None, migrate None, postgres lima cap di
atas, redis empat cap di atas. Tes statis
tests/unit/test_partition_rls_static.py mengunci tepat dua cap_add.

Belum terverifikasi: Docker tidak tersedia di lingkungan pembuat.
docker compose up ulang wajib dibuktikan di mesin Rafie. Bukti yang
ada adalah perbaikan lokal Rafie sendiri yang membuat stack healthy,
sekarang masuk repo apa adanya.

## Temuan 2 kritis: RLS tidak aktif di partisi anak audit_events

Bukti Rafie: app_runtime tanpa app.current_tenant, SELECT induk
audit_events 0 baris, SELECT audit_events_2026_12 langsung 2 baris
lintas tenant. Dengan tenant 1, induk 1 baris, anak tetap 2 baris.
Akar masalah: PostgreSQL tidak mewariskan RLS dan policy induk ke
partisi anak, dan app_runtime memegang 240 grant langsung SELECT dan
INSERT di 120 partisi anak.

Eksperimen pendahuluan di PostgreSQL 16 nyata sebelum memilih
perbaikan: insert lewat induk tanpa grant anak berhasil ter-routing,
query langsung anak tanpa grant ditolak permission denied. Jadi grant
anak aman dicabut tanpa memutus jalur tulis audit.

Perbaikan defense in depth dua lapis:

- Lapis RLS anak: ENABLE + FORCE ROW LEVEL SECURITY dan policy
  isolasi tenant_id = current_setting app.current_tenant di semua
  partisi anak termasuk DEFAULT. Induk audit_events juga FORCE.
- Lapis grant: REVOKE ALL grant langsung app_runtime dan PUBLIC di
  semua partisi anak. Query anak langsung permission denied. Bila
  operator memberi grant anak lagi suatu hari, RLS anak tetap
  mengisolasi.
- Database existing: migrations/versions/0003_audit_partition_rls.py
  mengulang semua anak lewat pg_inherits, jadi partisi berapa pun
  jumlahnya ikut. Downgrade mengembalikan keadaan lama dan diberi
  peringatan membuka kembali celah.
- Instalasi baru: migrations/versions/0001_initial_rls.py:135-166
  _partition_rls_sql untuk DEFAULT dan partisi 2026 sampai 2030,
  grant anak dihapus; migrations/versions/0002_audit_chain_heads.py
  partisi 2031 sampai 2035 RLS anak dan REVOKE, grant anak dihapus.
- Partisi masa depan: scripts/ensure_audit_partitions.py:54
  _harden_partition, dan script memeriksa ulang semua anak yang sudah
  ada tiap jalan sehingga partisi lama tanpa RLS ikut disembuhkan.
- SECURITY.md mencatat aturan partisi dan konsekuensi FORCE bagi
  query pemeliharaan owner.

Tes baru:

- tests/integration/test_postgres_rls_control.py:444
  test_partisi_anak_audit_tidak_bocor_lintas_tenant, PostgreSQL 16
  nyata, meniru bukti Rafie. Insert 2 tenant lewat induk berhasil.
  Tanpa current_tenant induk 0 dan anak permission denied. Konteks
  tenant A induk 1 dan anak permission denied. Lapis RLS dibuktikan
  terpisah: grant SELECT anak sementara dari owner, tanpa konteks
  anak 0, konteks tenant A anak 1, lalu grant dicabut lagi.
  UPDATE dan DELETE induk tetap permission denied, append-only utuh.
- Assertion lama yang mengecualikan partisi anak dari kewajiban RLS
  dihapus. Sekarang semua tabel ber-tenant_id termasuk anak wajib
  relrowsecurity true, dan baris audit wajib relforcerowsecurity.
- tests/unit/test_partition_rls_static.py menolak migrasi atau script
  partisi tanpa RLS anak dan grant anak yang muncul lagi.
- Jalur upgrade database lama disimulasikan: database dibuat, satu
  partisi dikembalikan ke keadaan lama (RLS mati, grant anak ada,
  alembic_version 0002), lalu alembic upgrade head. Hasil: grant anak
  app_runtime 2 menjadi 0, partisi tanpa RLS 0 dari 121 partisi
  (120 bulanan 2026 sampai 2035 plus DEFAULT).

Catatan jujur soal bentuk tes: karena grant anak dicabut, query anak
langsung menghasilkan permission denied, bukan 0 atau 1 baris. Itu
lebih kuat dari sekadar RLS. Angka 0 dan 1 baris anak dibuktikan pada
lapis RLS dengan grant sementara seperti di atas.

## Temuan 3: tes timing flaky di WSL2

Bukti Rafie: pytest 124 passed 7 failed, semua ambang di bawah 1000 ms
tests/security/test_fail_closed_matrix.py:118, re-run terisolasi
berubah jadi 9 failed 4 passed. Jumlah berubah saat diulang adalah
tanda jitter penjadwalan CPU, bukan ReDoS. google-re2 linear O(N),
scan 1 MB terukur sekitar 80 sampai 230 ms di mesin pembuat.

Perbaikan tanpa menghapus tes dan tanpa melemahkan keamanan:

- tests/security/test_fail_closed_matrix.py:135, pemanasan lalu
  median 3 run, ambang median di bawah 2000 ms. Median membuang
  lonjakan jitter sesaat. Ambang tetap jauh di bawah orde
  backtracking katastrofik yang meledak ke detik sampai menit pada
  payload 1 MB, jadi regresi ReDoS sungguhan tetap tertangkap.
  Assertion fail-closed di file yang sama tidak bergantung waktu dan
  tidak diubah.
- Kelas flaky yang sama di tests/security/test_redos_resilience.py:26
  diperbaiki sekalian: median 3 run, ambang 1000 ms, target desain
  di bawah 200 ms tetap dicatat dan terukur sekitar 80 ms.

## Perintah dan output persis di lingkungan pembuat

- pytest tests -q: 134 tests collected, semua lulus, 0 failed,
  0 skipped. Naik dari 131: satu tes integrasi partisi anak dan dua
  tes statis baru.
- ruff check .: All checks passed.
- mypy apps packages scripts: Success, no issues, 64 source files.
- bandit -q -r apps packages scripts -c pyproject.toml: exit 0.
- pip-audit -r requirements.txt: No known vulnerabilities found.
- semgrep --metrics=off --config .semgrep.yml apps packages scripts:
  Ran 5 rules on 64 files, 0 findings.
- YAML compose parse: cap per layanan seperti Temuan 1 di atas.
- Verifikasi ZIP bersih: ekstrak, venv baru, install
  requirements-dev.txt, pytest dan ruff diulang. Hasilnya dicatat di
  laporan pengiriman v1.1.1.

## Belum terverifikasi

- Docker build dan compose up ulang dengan cap_add baru di mesin
  Rafie. Ini bukti penutup Temuan 1.
- Helm, Terraform, Nginx, Redis dan Valkey server asli, Trivy,
  gitleaks, ZAP, k6, locust, CI GitHub, upstream LLM berbayar, sama
  seperti laporan sebelumnya. Redis asli sebenarnya sudah terbukti
  healthy di Jalur 3 Rafie, tetapi belum diuji ulang sesudah v1.1.1.
- Tidak ada klaim aman atau patuh hukum dari dokumen ini.
