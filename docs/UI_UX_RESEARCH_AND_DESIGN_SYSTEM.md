# Riset UI/UX dan Design System Control Plane PDP-Guard v1.2

Dokumen ini mencatat riset pola dashboard B2B security, compliance, dan
API gateway modern, lalu keputusan desain yang diterapkan di
`apps/control_plane/static/`. Tujuannya tampilan kelas produksi yang
tenang, jujur, dan mudah diaudit, bukan pamer visual.

> **Pembaruan tampilan, 31 Desember 2026.** Bagian ini menggantikan
> palet, tipografi, radius, dan nama menu di bawah. Aturan keamanan,
> RBAC, dan aksesibilitas tetap berlaku.
>
> - Dunia visual: dokumen resmi. Stabilo `#d9ef5f` menandai data pribadi,
>   tinta sensor `#10150f` menutupnya, merah `#c8372d` menolaknya.
> - Hijau `#0b5c3b` hanya untuk aksi utama. Semua nilai ada di `css/tokens.css`.
> - Huruf: Public Sans variabel (OFL) untuk UI, JetBrains Mono untuk kode.
> - Radius: kontrol 8px, kartu 14px, bilah sensor 2px.
> - Gerak khas: bilah sensor menutup data di halaman masuk dan pita arus
>   di Ringkasan. Semuanya mati saat pengguna meminta gerak dikurangi.
> - Istilah backend diterjemahkan di `js/labels.js`. Nilai `action` audit
>   di sana harus sama dengan `packages/domain/audit.py`.

## 1. Pola yang diambil dari referensi

- Linear: chrome yang tenang, nyaris monokrom, satu warna aksen,
  kepadatan informasi tinggi tanpa terasa sesak karena elemen tidak
  penting dihilangkan. Diterapkan sebagai sidebar netral, hierarki dari
  bobot huruf dan spasi, warna hanya untuk status dan aksi utama.
- Stripe Dashboard: tabel sebagai antarmuka utama, kolom angka rata
  kanan dengan angka tabular, garis pemisah tipis, ringkasan di atas
  dan tabel sebagai sumber kebenaran. Diterapkan di API Keys, Audit
  Trail, Insiden, dan Tim.
- Cloudflare Zero Trust: navigasi dikelompokkan menurut pekerjaan
  operator (gateway, kepatuhan, tenant), audit log sebagai permukaan
  kelas satu dengan filter dan ekspor. Diterapkan sebagai grup sidebar
  Utama, Gateway, Kepatuhan, Tenant.
- Vercel: shell konsisten, status kesehatan terlihat di topbar,
  empty state yang mengarahkan ke tindakan pertama. Diterapkan sebagai
  indikator health gateway dan empty state actionable.
- Vanta: bahasa kepatuhan yang jujur, bukti dan ekspor sebagai kartu
  tindakan yang jelas, disclaimer batas klaim. Diterapkan di Compliance
  Center dengan kartu DPIA dan RoPA plus peringatan batas klaim.
- Datadog: kepadatan operasional untuk log, filter cepat, badge
  severity yang konsisten. Diterapkan di Audit Trail dan Insiden,
  tanpa meniru kepadatan ekstremnya yang melelahkan auditor.

Prinsip bersama yang dipakai: satu shell persisten, progresif
disclosure (ringkasan dulu, detail saat diminta), modal konfirmasi
untuk tindakan destruktif, error inline yang menjelaskan langkah
berikutnya, dan empty state berisi penjelasan plus satu tindakan utama.

## 2. Palet warna dan kontras WCAG 2.2 AA

Light-first dengan dark mode opsional lewat tombol topbar. Token di
`css/tokens.css` sebagai CSS Custom Properties: `--bg-*`,
`--surface-*`, `--border-*`, `--text-*`, `--accent-*`, `--status-*`.
Satu aksen hijau tua warisan identitas PDP-Guard. Status semantik
terbatas: ok hijau, warn cokelat kuning, danger merah tua, info biru
tua, semuanya muted tanpa gradien dan tanpa glow.

Rasio kontras dihitung nyata dengan rumus luminansi relatif WCAG dari
nilai hex token. Pasangan utama:

| Pasangan | Rasio | Syarat |
| --- | --- | --- |
| Teks utama `#1c1e1a` di permukaan `#ffffff` | 16,80 : 1 | lulus 4,5 |
| Teks utama di latar `#f7f7f4` | 15,65 : 1 | lulus 4,5 |
| Teks sekunder `#55584f` di `#ffffff` | 7,25 : 1 | lulus 4,5 |
| Teks sekunder di `#f7f7f4` | 6,76 : 1 | lulus 4,5 |
| Aksen `#14532d` di `#ffffff` | 9,11 : 1 | lulus 4,5 |
| Putih di aksen `#14532d` | 9,11 : 1 | lulus 4,5 |
| Danger `#9b2226` di `#ffffff` | 7,92 : 1 | lulus 4,5 |
| Danger di latar danger `#fbeae9` | 6,81 : 1 | lulus 4,5 |
| Warn `#8a5a00` di latar warn `#fdf3e0` | 5,38 : 1 | lulus 4,5 |
| Info `#1d4e6b` di `#ffffff` | 8,92 : 1 | lulus 4,5 |
| Dark: teks `#eceee8` di `#141613` | 15,57 : 1 | lulus 4,5 |
| Dark: teks sekunder `#b4b8ac` di `#1c1e1a` | 8,31 : 1 | lulus 4,5 |
| Dark: ok `#9fd3ae` di `#1c1e1a` | 9,92 : 1 | lulus 4,5 |
| Dark: putih di aksen `#2e7d46` | 5,07 : 1 | lulus 4,5 |
| Dark: danger `#f2b8b5` di `#1c1e1a` | 9,84 : 1 | lulus 4,5 |
| Dark: warn `#ffd479` di `#1c1e1a` | 11,96 : 1 | lulus 4,5 |

Border komponen memakai `--border-2` yang lebih gelap dari border
dekoratif agar batas input dan tombol sekunder tetap terlihat.
Fokus keyboard memakai outline 2px `--focus` lewat `:focus-visible`.

## 3. Tipografi

- UI: Inter 400, 500, 600, 700, subset latin woff2, self-host di
  `static/fonts/`, lisensi SIL OFL 1.1 di `OFL-Inter.txt`.
- Mono: JetBrains Mono 400 dan 500 untuk prefix API key, hash chain,
  policy JSON, tenant ID, dan secret, lisensi di
  `OFL-JetBrainsMono.txt`.
- Skala: judul halaman 22px, judul kartu 16px, body 14px, kecil
  12,5px, KPI 30px. Angka memakai `font-variant-numeric: tabular-nums`
  agar kolom dan KPI tidak bergeser.
- Nol fetch font eksternal saat runtime. Fallback sistem:
  `system-ui` untuk UI dan `ui-monospace` untuk mono bila file font
  gagal dimuat, tampilan tetap berfungsi.

## 4. Aturan anti AI slop

- Dilarang gradien neon, glow, animasi pamer, emoji sebagai ikon.
  Ikon adalah SVG monoline lokal satu set stroke di `js/icons.js`.
- Dilarang pill warna-warni dan kartu membulat berbayangan besar.
  Radius maksimum 6px, tanpa bayangan dekoratif, garis tipis sebagai
  pemisah utama, gaya editorial datar.
- Dilarang angka atau data palsu. Semua KPI dan tabel berasal dari
  endpoint nyata. Database kosong menampilkan empty state yang
  menjelaskan penyebab dan tindakan berikutnya.
- Label form selalu di atas input dan selalu terlihat. Placeholder
  hanya contoh isian, bukan pengganti label.
- Copy bahasa Indonesia langsung dan spesifik, tanpa kalimat klise
  dan tanpa tanda pisah panjang.

## 5. Alur UX kritis

- Login progresif: form email dan kata sandi dulu. Bila backend
  menjawab `mfa_invalid`, langkah OTP 6 digit muncul dengan
  penjelasan, tanpa memuat ulang halaman.
- Register: validasi kata sandi minimal 12 karakter di klien dan
  server. Bila registrasi dimatikan operator, pesan menjelaskan
  alternatifnya, bukan kode error mentah.
- MFA setup: QR dibuat 100 persen lokal di browser oleh encoder QR
  vendored berlisensi MIT (`js/qr.js`, lisensi di
  `js/LICENSE-qrcode.txt`). `otpauth_uri` dan secret tidak pernah
  dikirim ke layanan QR eksternal. Secret manual dan tombol salin
  tersedia. Banner menjelaskan gerbang `403 mfa_required`.
- API key sekali tampil: modal khusus, tombol salin, dan checkbox
  pengakuan wajib sebelum tombol Selesai aktif.
- Destruktif: dialog konfirmasi buatan sendiri dengan fokus terperangkap
  dan tombol Batal, tanpa `alert()` atau `confirm()` bawaan.
- Error: pesan backend yang aman ditampilkan inline. Stack trace dan
  JSON mentah tidak pernah dirender.

## 6. Matriks RBAC tampilan

Backend adalah penegak akhir. UI menyembunyikan atau menonaktifkan
tindakan yang pasti ditolak, dan menjelaskan alasannya.

| Kemampuan | owner | admin | auditor_ppdp | developer |
| --- | --- | --- | --- | --- |
| Ringkasan, API key lihat | ya | ya | ya | ya |
| API key buat dan cabut | ya | ya | tidak | ya |
| Policy lihat | ya | ya | ya | ya |
| Policy buat, promote, rollback | ya | ya | tidak | tidak |
| Upstream lihat | ya | ya | ya | ya |
| Upstream tambah | ya | ya | tidak | tidak |
| Audit, verify, digest | ya | ya | ya | tidak |
| DPIA dan RoPA ekspor | ya | ya | ya | tidak |
| Insiden lihat, catat, bundle | ya | ya | ya | tidak |
| Tim lihat | ya | ya | ya | tidak |
| Tim tambah | ya | ya | tidak | tidak |
| MFA wajib | ya | ya | ya | tidak |

## 7. Keamanan frontend dan trade-off token

- CSP ketat dipertahankan, ditambah `font-src 'self'` eksplisit.
  Nol CDN, nol inline script, style, dan handler. Data API dirender
  lewat DOM builder dan `textContent`, dilarang `innerHTML`.
- Access token hanya di memori tab. Konsekuensinya reload halaman
  membutuhkan refresh, yang ditangani otomatis.
- Refresh token disimpan di `sessionStorage`, bukan `localStorage`.
  Alasan: sesi bertahan saat reload dan navigasi hash, tetapi hilang
  saat tab ditutup dan tidak persisten antar sesi browser. Risiko
  tersisa: XSS yang berhasil dapat membaca sessionStorage. Mitigasi
  berlapisnya adalah CSP ketat, nol innerHTML, nol CDN, dan rotasi
  refresh token setiap dipakai dengan deteksi reuse di server.
  Alternatif HttpOnly SameSite cookie lebih kuat terhadap XSS, tetapi
  mengubah kontrak auth API JSON dan menambah permukaan CSRF, jadi
  tidak dilakukan diam-diam di rilis UI ini. Itu keputusan backend
  terpisah yang perlu persetujuan dan tes CSRF sendiri.
- Refresh single-flight: request bersamaan yang kena 401 berbagi satu
  panggilan refresh, menghindari rotasi ganda yang saling membatalkan.
- 401 dan logout membersihkan state dan sessionStorage. Unduhan
  memakai fetch berheader Authorization ke Blob URL sementara yang
  langsung dicabut. Nol telemetri pihak ketiga.

## 8. Responsivitas dan aksesibilitas

Desktop 1440 dan laptop 1280 memakai sidebar 248px dan konten
maksimum 1240px. Di bawah 900px sidebar menjadi drawer dengan scrim,
topbar tetap memuat tenant, role, MFA, health, tema, dan keluar.
Mobile 390px: tabel dapat digeser horizontal di dalam wadahnya tanpa
memecah layout, target sentuh tombol minimal 38px, form satu kolom.
Semua kontrol berlabel, ikon dekoratif `aria-hidden`, dialog
`role="dialog"` dengan `aria-modal`, toast `aria-live`, dan skip link
ke konten utama.
