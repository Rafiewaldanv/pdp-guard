# Runbook Insiden 3x24 Jam PDP-Guard

Runbook ini target operasional internal untuk menangani insiden dalam
3x24 jam sejak terdeteksi. Ini bukan nasihat hukum dan bukan janji hasil
apa pun. Penilaian kewajiban pemberitahuan kepada pihak berwenang,
pemilik data, pelanggan, atau pihak lain dilakukan operator bersama
DPO dan penasihat hukumnya berdasarkan fakta insiden dan ketentuan yang
berlaku.

Prinsip selama insiden: keselamatan data di atas ketersediaan, gateway
tetap fail-closed, bukti metadata dijaga, dan isi payload atau PII tidak
disalin ke tiket, chat, atau dokumen insiden.

## Peran

- Komandan insiden: mengambil keputusan, mengatur ritme, menutup insiden.
- Operator gateway: containment teknis, rotasi kunci, pemulihan layanan.
- DPO atau penasihat hukum operator: menilai kewajiban pemberitahuan.
- Komunikasi: satu jalur pesan ke pihak internal dan eksternal yang
  disetujui komandan insiden dan penasihat.
- Pencatat: garis waktu, keputusan, dan bukti metadata.

## Jam 0 sampai 1: triase dan containment

1. Catat waktu deteksi, sumber alert, request_id terkait, tenant, dan
   status atau kode error. Jangan mencatat isi prompt, response, atau PII.
2. Tentukan apakah ini dugaan kebocoran data, penyalahgunaan API key,
   kegagalan detector atau policy, egress tidak sah, atau gangguan
   ketersediaan biasa.
3. Bila ada dugaan data mentah terkirim ke tujuan yang salah atau kunci
   bocor, hentikan jalur terdampak lebih dulu. Pilihan containment:
   cabut atau rotasi API key klien, rotasi kunci upstream, matikan
   provider pada policy, atau hentikan gateway. Jangan membuka jalur
   langsung ke upstream sebagai jalan pintas.
4. Bekukan perubahan non-darurat dan simpan salinan log metadata, audit
   hash chain, konfigurasi policy, dan versi image yang berjalan.
   Batasi akses salinan bukti dan catat siapa mengaksesnya.
5. Beri tahu komandan insiden, DPO, dan manajemen sesuai jalur eskalasi
   operator.

## Jam 1 sampai 4: lingkup dampak

1. Rekonstruksi garis waktu dari metadata saja: waktu, request_id,
   tenant, key_prefix, policy_id, provider, action, entity_counts,
   status_code, dan latency. Isi payload tidak tersedia secara desain
   dan tidak boleh dicari di tempat lain tanpa dasar yang sah.
2. Tentukan tenant, API key, provider, dan rentang waktu terdampak.
   Pisahkan fakta terverifikasi, dugaan, dan hal yang belum diketahui.
3. Periksa rantai audit untuk celah atau perubahan, status verifikasi
   ZDR provider, allowlist egress, dan perubahan konfigurasi terakhir.
4. Nilai apakah secret perlu dirotasi semua: API key klien, pepper,
   kunci upstream, kunci tanda audit, kata sandi database dan Redis.
5. DPO dan penasihat hukum mulai menilai kewajiban pemberitahuan
   berdasarkan lingkup sementara. Jangan menunggu lingkup sempurna
   untuk memulai penilaian.

## Jam 4 sampai 24: pemulihan terkendali

1. Terapkan perbaikan di staging lebih dulu: policy, konfigurasi,
   versi image, atau rotasi kunci. Uji fail-closed dengan request
   tanpa kunci, kunci salah, provider tidak diizinkan, dan detector
   dimatikan di staging.
2. Bila database terdampak, restore hanya dari backup yang checksumnya
   cocok dan sudah diuji, memakai `scripts/restore_postgres.sh` dengan
   `CONFIRM_RESTORE=yes`. Catat titik waktu backup yang dipakai dan
   data metadata yang hilang setelah titik itu.
3. Buka trafik bertahap per tenant atau per API key. Pantau 401, 403,
   429, 502, 503 fail-closed, dan alert egress. Lihat
   `docs/ALERTING_SIEM.md`.
4. Siapkan draf komunikasi faktual bila penasihat menilai perlu:
   apa yang terjadi, kapan terdeteksi, data apa yang mungkin terdampak
   menurut bukti metadata, langkah containment, dan kontak operator.
   Jangan mengklaim tidak ada dampak bila bukti belum cukup.

## Jam 24 sampai 72: keputusan dan penutupan awal

1. Finalkan lingkup dampak sejauh bukti memungkinkan dan daftar hal
   yang masih belum diketahui.
2. DPO dan penasihat hukum memutuskan pemberitahuan yang wajib atau
   layak dilakukan, penerima, isi, dan waktunya. Catat keputusan dan
   dasar pertimbangannya di catatan insiden operator.
3. Pastikan semua kunci terdampak sudah dirotasi, sesi atau token lama
   tidak berlaku, dan alert baru terpasang untuk pola insiden ini.
4. Komandan insiden menutup fase darurat bila containment terbukti,
   layanan stabil atau sengaja tetap dimatikan, dan tindak lanjut
   punya pemilik serta tenggat.
5. Jadwalkan tinjauan pascainsiden maksimal 7 hari setelah fase darurat
   ditutup: akar masalah, keputusan yang terlambat, tes regresi baru,
   dan perbaikan runbook atau alert.

## Template catatan insiden

```text
ID insiden:
Waktu deteksi (zona waktu):
Sumber deteksi:
Komandan insiden:
Ringkasan faktual:
Tenant dan key_prefix terdampak:
Provider dan policy_id terkait:
Request_id contoh untuk penelusuran metadata:
Containment yang dilakukan dan waktunya:
Kunci yang dirotasi:
Keputusan DPO atau penasihat hukum:
Komunikasi yang dikirim dan penerimanya:
Hal yang belum diketahui:
Tindak lanjut, pemilik, tenggat:
```

Jangan menempelkan payload, PII, API key, kata sandi, atau token ke
template ini.


## Partisi audit dan daily digest

- Partisi bulanan audit_events dibuat di depan sampai 2035 oleh migrasi,
  dengan partisi DEFAULT sebagai jaring pengaman. Jalankan cron bulanan
  sebagai owner migrasi untuk memperpanjang rentang:

  `15 2 1 * * cd /opt/pdp-guard && .venv/bin/python -m scripts.ensure_audit_partitions --months 12`

- Ekspor daily root digest setiap hari lewat
  POST /admin/v1/audit/daily-digest lalu salin hasilnya ke storage WORM
  atau sistem eksternal di luar database. Tanpa salinan eksternal,
  penulisan ulang seluruh rantai oleh admin database tidak terdeteksi.
