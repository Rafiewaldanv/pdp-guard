# ADR-0001: Invariant Keamanan PDP-Guard

Status: diterima, 22 Desember 2026.

## Keputusan

1. Zero-payload persistence. Isi mentah prompt, response, tool_calls,
   dan PII tidak pernah ditulis ke disk, database, log, error tracker,
   atau trace. Audit hanya metadata dan jumlah entitas.
2. Fail-closed. Detector error, policy gagal dimuat, provider tidak
   diizinkan, ZDR belum terverifikasi, atau vault tokenisasi tidak
   tersedia berarti request ditolak. Data mentah tidak pernah
   diteruskan sebagai jalan pintas.
3. Anti-ReDoS. Pemindaian teks user hanya memakai google-re2 yang
   berwaktu linear. Modul re Python dilarang di jalur produksi dan
   dijaga tes audit serta aturan ruff. Custom rule tenant yang tidak
   kompatibel RE2 ditolak saat policy dimuat.
4. Tokenize request-only. Peta token ke nilai asli hanya hidup di RAM
   selama satu request untuk detokenisasi response. Ini desain
   eksplisit, bukan penyimpanan. Tokenisasi multi-turn memakai
   vault Redis terenkripsi TTL maksimal 300 detik.
5. Multi-tenant RLS. Semua tabel tenant memakai tenant_id UUID,
   PostgreSQL Row-Level Security dengan USING dan WITH CHECK, role
   runtime non-superuser, dan konteks tenant transaction-local
   set_config dengan parameter true.
6. Audit hash-chained. Setiap record metadata ditautkan dengan
   HMAC-SHA256 atas hash sebelumnya dan JSON kanonik. Anchor eksternal
   WORM dijadwalkan fase produksi.
7. Standalone. Gateway berjalan di mesin lokal atau VPS Linux biasa
   dengan Python 3.12, Docker, dan environment operator. Tidak ada
   dependensi layanan internal pihak ketiga sebagai runtime.

## Konsekuensi

Ketersediaan dikorbankan demi keamanan saat komponen deteksi gagal.
Streaming SSE memakai overlap buffer dan teruji split-position. Auth
satu API key dari hash environment tetap tersedia sebagai mode demo satu
tenant. Mode multi-tenant memakai manajemen tenant dan API key di
database PostgreSQL RLS.
