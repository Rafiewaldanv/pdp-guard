# Golden Corpus Sintetis

`golden.jsonl` berisi 570 contoh teks Bahasa Indonesia hasil
`generate_corpus.py` dengan seed tetap. Seluruh data sintetis: NIK dan
NPWP dibangkitkan agar lolos validator algoritmik, nomor kartu adalah
nomor uji yang lolos Luhn, secret adalah string acak buatan generator.
Tidak ada data orang asli.

Kategori: tiket CS, catatan HR, email, kontrak, JSON tool_calls, PII
sintetis valid, dan jebakan false positive seperti kode batch 16 digit
tidak valid, nomor seri 13 digit, checksum hex, UUID, dan kode gudang
mirip paspor tanpa konteks.

Regenerasi:

```bash
python tests/corpus/generate_corpus.py
```

Metrik recall dan false positive diukur oleh
`tests/unit/test_corpus_metrics.py`.

`adversarial_id.jsonl` berisi 240 kasus dari `generate_adversarial.py`:
NIK terpisah spasi/strip/titik, digit full-width, PII menempel, singkatan
lokal, serta jebakan epoch 13 digit, resi, UUID, git SHA, nominal
Rupiah, dan ekstensi telepon. Recall dan false positive diukur terpisah
dari golden corpus. Batas jujur saat ini: NIK dalam Base64, URL-encoded
per digit, dan JSON unicode escape per digit belum terdeteksi dan
dihitung sebagai miss.
