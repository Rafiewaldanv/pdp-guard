# ADR-0002: Strangler Data Plane Berbasis Benchmark

Status: diusulkan, 22 Desember 2026. Keputusan akhir menunggu angka
benchmark lokal yang diisi operator pada tabel di bawah.

## Konteks

PDP-Guard saat ini gateway Python. Jalur data plane memindai teks,
menerapkan policy, mentransformasi request dan response, memeriksa
egress, dan meneruskan trafik ke provider upstream. Bila latensi atau
throughput menjadi masalah, godaan yang muncul adalah menulis ulang
seluruh gateway ke bahasa lain. Rewrite prematur berisiko mengulang
bug keamanan yang sudah tertutup tes: fail-closed, anti-ReDoS,
zero-payload persistence, validasi identifier Indonesia, SSRF guard,
verifikasi ZDR, dan audit metadata hash-chained.

## Keputusan yang diusulkan

Jangan rewrite menyeluruh sebelum benchmark membuktikan Python adalah
hambatan yang sebenarnya. Bila benchmark membuktikan data plane adalah
hambatan, pakai pola strangler:

1. Control plane, policy, tenant, API key, dan audit tetap di layanan
   yang ada.
2. Komponen data plane yang terbukti panas, misalnya pemindaian teks
   atau proxy streaming SSE, dipindah bertahap ke layanan atau proses
   terpisah di belakang antarmuka yang sama.
3. Trafik bayangan dan canary membandingkan hasil komponen baru dengan
   komponen lama memakai korpus sintetis, bukan payload produksi.
4. Komponen lama baru dimatikan setelah paritas keamanan dan kinerja
   terbukti, dan jalur rollback tetap tersedia selama masa canary.

Bahasa atau runtime komponen baru dipilih dari hasil benchmark dan
kemampuan operator merawatnya, bukan dari tren. Kandidat apa pun wajib
memakai mesin regex berwaktu linear yang setara untuk teks user dan
lulus tes paritas yang sama.

## Benchmark yang wajib diisi

Angka Python di bawah diisi dari benchmark lokal 22 Desember 2026 di
mesin pembuat dengan python -m scripts.benchmark dan golden corpus
sintetis. Angka kandidat strangler sengaja kosong sampai kandidat nyata
diukur dengan metode yang sama. Jangan mengisi angka dari blog, vendor,
atau perkiraan.

| Metrik | Python saat ini | Kandidat strangler | Catatan metode |
| --- | --- | --- | --- |
| Latensi pindai teks 1580 karakter p50 | 0,083 ms | [ISI DARI BENCHMARK LOKAL] | Ukur tanpa latensi upstream |
| Latensi pindai teks 1580 karakter p95 | 0,101 ms | [ISI DARI BENCHMARK LOKAL] | Payload kecil dan 1 MB |
| Latensi tambahan p99 per request | [ISI DARI BENCHMARK LOKAL] | [ISI DARI BENCHMARK LOKAL] | Sertakan tool_calls besar |
| Throughput request per detik | [ISI DARI BENCHMARK LOKAL] | [ISI DARI BENCHMARK LOKAL] | Pada batas error yang disepakati |
| CPU dan memori per 1000 request | [ISI DARI BENCHMARK LOKAL] | [ISI DARI BENCHMARK LOKAL] | Mesin dan batas container sama |
| Waktu pindai adversarial 1 MB | 85,7 ms pola benchmark setelah optimasi Batch B (sebelumnya 219,9 ms), di bawah 200 ms pada pola tes ReDoS | [ISI DARI BENCHMARK LOKAL] | Korpus sintetis yang sama |
| Pindai stream teks 1580 karakter per 16 karakter p95 | 6,737 ms | [ISI DARI BENCHMARK LOKAL] | Bila streaming sudah aktif |
| Akurasi detector pada korpus sintetis 570 contoh | recall 1,0000, false positive 0 | [ISI DARI BENCHMARK LOKAL] | Precision dan recall per entitas |
| Error fail-closed saat komponen mati | [ISI DARI BENCHMARK LOKAL] | [ISI DARI BENCHMARK LOKAL] | Harus menolak, bukan meneruskan |

Profil Batch B pada pola adversarial 1 MB menunjukkan biaya dominan
bukan google-re2 (tiap pola sekitar 2,8 ms per scan 1 MB), melainkan
pemeriksaan kelas karakter entropi per karakter Python: 145 ms dari
220 ms. Jalur cepat ASCII berbasis operasi C di entropy.py dan
prefilter eksak menurunkan total ke sekitar 76 sampai 93 ms pada
mesin yang sama. Batas berikutnya adalah belasan scan RE2 linear dan
pembuatan objek match, bukan backtracking.

Keputusan saat ini: tetap di Python. Latensi pindai terukur jauh di bawah target overhead 15 ms, sehingga rewrite Go atau Rust belum dibenarkan angka. Evaluasi ulang bila throughput produksi mendekati batas Python.

Alat ukur yang tersedia di repo: `scripts/loadtest_k6.js` dan
`scripts/loadtest_locust.py`, diarahkan ke staging atau mock upstream.

## Gerbang keputusan

Operator mengisi ambang sebelum melihat hasil kandidat, agar keputusan
tidak digeser setelah angka keluar:

- Ambang latensi tambahan p95 maksimum: [ISI OPERATOR]
- Ambang throughput minimum per replika: [ISI OPERATOR]
- Ambang biaya CPU dan memori maksimum: [ISI OPERATOR]
- Syarat paritas detector: tidak ada regresi entitas kritis pada korpus
  sintetis dan tes keamanan yang sama harus hijau.
- Syarat invariant: zero-payload persistence, fail-closed, anti-ReDoS,
  SSRF guard, verifikasi ZDR, dan audit metadata tidak boleh melemah.

Bila Python saat ini memenuhi ambang, keputusan adalah tetap di Python
dan mengoptimalkan titik panas yang terukur. Bila tidak memenuhi dan
kandidat strangler memenuhi ambang serta paritas, migrasi bertahap
boleh dimulai. Rewrite menyeluruh hanya dipertimbangkan bila strangler
terbukti tidak cukup dan alasan tertulisnya ditinjau ulang dalam ADR baru.

## Konsekuensi

- Tim menanggung biaya benchmark dan tes paritas sebelum menulis
  komponen baru. Biaya itu lebih kecil daripada rewrite buta.
- Selama masa strangler ada dua implementasi jalur panas yang harus
  dijaga paritasnya. Masa itu dibatasi tenggat dan kriteria mematikan
  komponen lama.
- Keputusan ini tidak mengubah invariant di ADR-0001.
