# Deployment PDP-Guard di VPS

Dokumen ini menjelaskan pemasangan PDP-Guard di satu VPS Linux milik
operator memakai Docker Compose dan nginx. Ini panduan teknis, bukan
jaminan hasil hukum apa pun. Keputusan lokasi data, kontrak provider,
dan kewajiban yang berlaku tetap milik operator bersama penasihatnya.

## Gambaran

- Gateway berjalan sebagai container non-root di `127.0.0.1:8000`.
- PostgreSQL dan Redis berjalan sebagai layanan Compose nyata di jaringan
  internal, tanpa port yang diterbitkan ke host.
- nginx di host menjadi pintu masuk HTTPS, membatasi body 1 MB, dan
  mematikan buffering agar streaming SSE tidak tertahan.
- Secret hanya ada di file `.env` di root repo pada server, dengan izin
  berkas 600, atau di secret manager operator. Secret tidak masuk git.

Perintah Compose dijalankan dari direktori `deploy/docker` dengan
`--env-file ../../.env` agar interpolasi Compose membaca file yang sama
dengan yang diteruskan ke gateway.

## Prasyarat

- VPS Linux 64-bit dengan Docker Engine dan plugin Docker Compose v2.
- nginx dan sertifikat TLS untuk hostname gateway.
- DNS hostname gateway mengarah ke VPS.
- Firewall host hanya membuka SSH dari alamat operator, port 80 untuk
  pengalihan dan tantangan sertifikat, serta port 443.
- Waktu server sinkron, misalnya lewat NTP, agar audit dan TLS konsisten.

## Langkah pemasangan

1. Buat user operator khusus dan pasang pembaruan sistem. Nonaktifkan
   login SSH kata sandi dan root bila kebijakan operator mengizinkan.
2. Salin repo ke server, misalnya ke `/opt/pdp-guard`, dengan pemilik
   user operator.
3. Buat file `.env` di root repo dari contoh yang disediakan repo, isi
   nilai asli dari secret manager, lalu batasi izinnya:

   ```bash
   cd /opt/pdp-guard
   chmod 600 .env
   ```

   Kata sandi PostgreSQL yang dipakai Compose harus aman untuk URL,
   misalnya hasil `openssl rand -hex 32`, karena Compose menyusun
   `DATABASE_URL` dari kata sandi tersebut. Jangan memakai karakter
   `@`, `:`, `/`, `?`, atau `#` pada kata sandi itu.
4. Jalankan stack penuh:

   ```bash
   cd /opt/pdp-guard/deploy/docker
   docker compose --env-file ../../.env up --build -d
   docker compose --env-file ../../.env ps
   curl -fsS http://127.0.0.1:8000/health/live
   curl -fsS http://127.0.0.1:8000/health/ready
   ```

   `docker compose up` menjalankan gateway, PostgreSQL, dan Redis.
   Gateway menunggu PostgreSQL dan Redis sehat sebelum mulai.
5. Untuk demo gateway saja tanpa database dan Redis, jalankan layanan
   profil demo secara eksplisit:

   ```bash
   docker compose --env-file ../../.env --profile demo up --build gateway-demo
   ```

   Jangan menjalankan gateway dan gateway-demo bersamaan karena keduanya
   memakai port host 8000.
6. Pasang konfigurasi nginx dari `deploy/nginx/nginx.conf`, ganti
   `server_name`, aktifkan baris `ssl_certificate` dan
   `ssl_certificate_key` dengan path sertifikat operator, lalu uji:

   ```bash
   sudo nginx -t
   sudo systemctl reload nginx
   curl -fsS https://gateway.contoh.internal/health/ready
   ```

   Ganti hostname contoh dengan hostname operator. Konfigurasi contoh
   belum dapat dipakai sebelum sertifikat TLS dipasang.

## Verifikasi setelah pasang

- `/health/live` dan `/health/ready` menjawab dari localhost dan HTTPS.
- Request tanpa API key ke `/v1/chat/completions` ditolak 401.
- Request dengan API key tidak valid ditolak 401 dan tercatat sebagai
  metadata audit, tanpa isi payload di log.
- Body lebih dari 1 MB ditolak di nginx atau gateway.
- Port PostgreSQL dan Redis tidak dapat dihubungi dari luar host.
- Log container tidak memuat prompt, response, PII, atau API key.
- Backup PostgreSQL pertama berhasil dan restore uji ke database
  staging selesai sebelum trafik produksi dibuka.

## Operasional harian

Lihat log metadata:

```bash
cd /opt/pdp-guard/deploy/docker
docker compose --env-file ../../.env logs --tail=200 gateway
```

Backup database memakai script repo. Isi environment koneksi dari
secret manager operator, jangan menulis secret di riwayat shell bersama:

```bash
BACKUP_DIR=/var/backups/pdp-guard scripts/backup_postgres.sh
```

Salin backup ke penyimpanan terenkripsi di luar VPS, beri retensi, dan
uji restore berkala dengan `scripts/restore_postgres.sh` ke staging.
Restore ke produksi mengikuti runbook insiden dan persetujuan operator.

Pembaruan versi:

```bash
cd /opt/pdp-guard
# Ambil versi yang sudah ditinjau operator, lalu:
cd deploy/docker
docker compose --env-file ../../.env up --build -d
curl -fsS http://127.0.0.1:8000/health/ready
```

Simpan tag image atau commit versi sebelumnya untuk rollback. Rollback
database tidak otomatis. Migrasi skema yang tidak kompatibel mundur
membutuhkan rencana restore yang sudah diuji.

## Pengerasan yang disarankan

- Batasi SSH, aktifkan pembaruan keamanan otomatis sesuai kebijakan
  operator, dan pantau ruang disk volume PostgreSQL, Redis, dan log.
- Rotasi API key klien, kunci upstream, pepper, dan kunci tanda audit
  menurut jadwal operator dan segera setelah dugaan kebocoran.
- Arahkan log metadata dan alert ke SIEM operator. Lihat
  `docs/ALERTING_SIEM.md`.
- Uji pemulihan dari backup dan latihan insiden. Lihat
  `docs/RUNBOOK_INSIDEN_3X24.md`.
- Untuk skala lebih besar atau ketersediaan tinggi, pindah ke chart Helm
  di `deploy/helm/pdp-guard` dengan PostgreSQL dan Redis eksternal.
