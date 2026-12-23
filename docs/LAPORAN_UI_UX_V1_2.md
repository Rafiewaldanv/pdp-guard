# Laporan Rombak UI/UX Control Plane v1.2.0

Baseline: pdp-guard v1.1.1 yang lulus penuh di mesin Rafie (134 test,
compose healthy, RLS partisi tertutup). Rilis ini hanya merombak
tampilan `/dashboard` dan menambah `font-src 'self'` ke CSP. Perbaikan
v1.1.1 tidak diubah: `cap_add` minimal Compose, migrasi
`0003_audit_partition_rls.py`, `ensure_audit_partitions.py`, dan
perbaikan anti-flaky tetap utuh.

## Keputusan desain

Riset dan design system lengkap di
`docs/UI_UX_RESEARCH_AND_DESIGN_SYSTEM.md`. Ringkasnya: shell sidebar
dan topbar ala dashboard B2B modern, tabel sebagai antarmuka utama,
satu aksen hijau tua, editorial datar, radius kecil, tanpa gradien,
glow, emoji ikon, atau data palsu. Font Inter dan JetBrains Mono
self-host berlisensi OFL. Dark mode opsional. Vanilla ES Modules
modular dan CSS modular, zero Node runtime, zero CDN.

## File dibuat

- `apps/control_plane/static/index.html`
- `apps/control_plane/static/css/tokens.css`, `base.css`,
  `layout.css`, `components.css`, `pages.css`
- `apps/control_plane/static/js/main.js`, `router.js`, `api.js`,
  `state.js`, `dom.js`, `icons.js`, `qr.js`,
  `components/ui.js`, `pages/auth.js`, `pages/overview.js`,
  `pages/keys.js`, `pages/policies.js`, `pages/upstreams.js`,
  `pages/audit.js`, `pages/compliance.js`, `pages/incidents.js`,
  `pages/team.js`
- `apps/control_plane/static/fonts/` Inter 400 sampai 700 dan
  JetBrains Mono 400 dan 500 woff2 subset latin, plus
  `OFL-Inter.txt` dan `OFL-JetBrainsMono.txt`
- `apps/control_plane/static/js/LICENSE-qrcode.txt` untuk encoder QR
  vendored berlisensi MIT dari Kazuhiko Arase
- `docs/UI_UX_RESEARCH_AND_DESIGN_SYSTEM.md`
- `tests/security/test_dashboard_ui_v12.py` lima test baru

## File diubah

- `apps/control_plane/dashboard.py`: menyajikan static modular dengan
  allowlist ekstensi, resolve path anti traversal, MIME benar.
- `apps/gateway/middleware/security.py`: CSP ditambah
  `font-src 'self'` eksplisit.
- `README.md`: bagian Control Plane UI.
- `tests/security/test_batch_a_hardening.py`: path aset dashboard
  mengikuti struktur modular baru, assertion keamanan sama.
- `tests/security/test_redis_and_endpoints.py`: label form kini
  dirender JS modular, test memeriksa sumber label yang sama.
- `tests/unit/test_batch_b_contracts.py`: snapshot OpenAPI diperbarui
  karena dua route aset lama menjadi satu route wildcard aset,
  29 menjadi 28 path. Kontrak `/admin/v1` dan `/v1` tidak berubah.

Dockerfile tidak perlu diubah: `COPY apps ./apps` sudah menyalin
direktori static ke image runtime non-root.

## Halaman terhubung endpoint nyata

Login progresif MFA, register, MFA setup QR lokal, ringkasan KPI dari
health, api-keys, upstream-configs, policies, audit events, dan
incidents. API Keys buat, daftar, cabut. Policies buat shadow,
promote, rollback. Upstream tambah dan daftar tanpa raw key. Audit
filter, paginasi cursor, verify-chain, daily digest. Compliance DPIA
JSON, CSV, PDF dan RoPA JSON, CSV. Insiden catat dan unduh bundle.
Tim tambah dan daftar. Akun profil, status MFA, logout mengirim
refresh token. Field form dicocokkan dengan schema Pydantic
`extra="forbid"` di `apps/control_plane/routers/common.py` dan
dikunci test kontrak.

## Hasil uji nyata

Stack lokal nyata untuk screenshot: PostgreSQL 16 pgserver, migrasi
head, register 201, MFA verify 200, API key 201, policy 201 lalu
promote, upstream 201, insiden 201, tiga chat data-plane ke mock
upstream 200 tanpa NIK bocor, audit terisi 3 event. Browser Chromium
headless login dengan langkah MFA progresif dan membuka semua
halaman desktop 1440 dan mobile 390. Satu-satunya console error
adalah 401 yang memang diharapkan pada langkah pertama login MFA.
Cacat visual yang ditemukan dan diperbaiki dari screenshot: tombol
menu muncul di desktop, topbar mobile tumpang tindih, label bar
audit terpotong.

Perintah dan hasil di lingkungan pembuat:

- `pytest tests -q`: 139 test terkumpul, semua lulus, 0 failed,
  0 skipped. Naik dari 134, lima test UI baru.
- `ruff check .`: All checks passed.
- `mypy apps packages scripts`: Success, 64 source files.
- `bandit -q -r apps packages scripts -c pyproject.toml`: exit 0.
- `pip-audit -r requirements.txt`: No known vulnerabilities found.
- `semgrep --metrics=off --config .semgrep.yml apps packages scripts`:
  5 rules, 64 files, 0 findings.

## Keterbatasan dan risiko tersisa

- Docker Compose belum dijalankan ulang di lingkungan pembuat karena
  Docker tidak tersedia. Wajib dibuktikan Rafie di WSL2 dengan
  `docker compose --env-file ../../.env up --build -d`, lalu buka
  `/dashboard`, login, dan MFA.
- Refresh token di sessionStorage adalah trade-off terdokumentasi.
  HttpOnly cookie adalah keputusan backend terpisah.
- Overview menghitung komposisi aksi dari 200 event audit terbaru,
  bukan agregat seluruh riwayat. Label di halaman menyebut batas itu.
- Audit filter aksi dan pencarian bekerja di halaman yang sudah
  dimuat, karena backend hanya menyediakan cursor dan limit.
