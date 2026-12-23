# Laporan Audit dan Hardening v1.1 Batch A (P0)

Status: Batch A selesai, berhenti menunggu konfirmasi sebelum Batch B.
Tidak ada klaim aman atau patuh hukum. Bukti di bawah hanya dari perintah
yang benar-benar dijalankan di lingkungan pengerjaan.

## 1. Temuan audit nyata dan perbaikan

Sudah aman sebelum Batch A, diverifikasi ulang:

- JWT algorithm pinning EdDSA di apps/control_plane/auth.py:92-99.
  Tes baru membuktikan alg none dan HS256 confusion ditolak.
- Transformasi memindai semua string payload kecuali kunci struktural
  di apps/gateway/transform.py:94-111, termasuk tools, user, dan
  response_format. Field metadata dan function_call belum ada di skema
  sehingga ditolak validasi; sekarang keduanya diterima dan dipindai.
- Partisi DEFAULT audit_events sudah ada di
  migrations/versions/0001_initial_rls.py:152, partisi bulanan sampai
  2030, RLS dan grant append-only per partisi.
- Redis token bucket sudah tanpa Lua, memakai WATCH/MULTI di
  apps/gateway/redis_services.py. HMSET diganti HSET mapping.
- Dashboard menampilkan hasil API lewat textContent, tanpa innerHTML.
  Auth Bearer saja tanpa cookie, sehingga CSRF tidak berlaku.
- Shadow mode tidak menulis PII ke log audit, hanya entity_counts.

Bug atau celah nyata yang diperbaiki:

- TOCTOU DNS rebinding: SSRF guard lama memvalidasi lalu httpx
  menyelesaikan ulang. Sekarang resolusi sekali menghasilkan
  PinnedTarget (apps/gateway/egress/ssrf_guard.py:32,70) dan klien
  upstream koneksi langsung ke IP terpin dengan TLS SNI dan Host
  hostname asli (apps/gateway/egress/upstream_client.py:93,110-137).
  Redirect tidak diikuti, body dibatasi, Accept-Encoding identity,
  encoding rusak atau asing gagal tertutup, timeout connect, read,
  write, dan pool terpisah.
- Fork hash-chain antar replika: hash lama dihitung dari memori proses,
  advisory lock hanya menyerialkan insert. Sekarang prev_hash dibaca
  dari audit_chain_heads FOR UPDATE di transaksi yang sama dan
  chain_seq memberi urutan total (apps/gateway/audit_emit.py:184-258,
  migrations/versions/0002_audit_chain_heads.py). Partisi diperpanjang
  sampai 2035, script scripts/ensure_audit_partitions.py dan cron di
  runbook. Daily root digest bertanda tangan HMAC lewat
  POST /admin/v1/audit/daily-digest, batas ancaman di SECURITY.md.
- Envelope tanpa AAD dan tanpa key_id: sekarang v2 mengikat tenant_id
  dan konteks kolom/record (packages/crypto/envelope.py:39,95),
  keyring KEK berversi untuk rotasi transisi, rewrap DEK tanpa membuka
  plaintext (scripts/rotate_keys.py). Format v1 hanya dibuka dengan
  allow_legacy eksplisit untuk migrasi.
- Brute force MFA tidak dihitung limiter login dan mfa/verify tanpa
  limiter. Sekarang kegagalan MFA ikut dihitung, limiter per user pada
  verify, dan memakai Redis bila tersedia agar multi-replika konsisten
  (apps/control_plane/routers.py:267,323,335,528).
- Dashboard inline script dan style tanpa CSP. Sekarang aset terpisah
  dan CSP ketat tanpa unsafe-inline
  (apps/control_plane/dashboard.py, apps/gateway/middleware/security.py:20).
- SSE belum menangani komentar keepalive, UTF-8 multi-byte lintas
  chunk, reasoning_content, thinking, function_call, Anthropic
  thinking_delta dan input_json_delta, serta error frame tengah stream
  yang dapat membawa PII. Semua ditangani fail-closed
  (apps/gateway/routers/chat.py:234,293,
  apps/gateway/routers/messages.py:199,252).
- Konten gambar dan dokumen diterima tanpa inspeksi. Sekarang ditolak
  422. Mode shadow kini memberi header x-pdp-shadow-warning, termasuk
  peringatan upstream belum terverifikasi ZDR.
- Konfigurasi produksi tidak fail-fast. Sekarang placeholder secret,
  KEK pendek atau tidak valid, CORS wildcard, docs aktif, flag demo
  loopback dan HTTP, serta JWT dan KEK absen pada mode database
  menolak start (apps/gateway/config.py:70,94).
- Audit request pra-auth pada mode database gagal persist karena tenant
  belum dikenal. Sekarang record pra-auth hanya ke log metadata, bukan
  antrean database.
- Bandit menemukan assert dan try-except-pass baru. Keduanya diperbaiki
  tanpa nosec.

## 2. File dibuat atau diubah

Dibuat: migrations/versions/0002_audit_chain_heads.py,
scripts/ensure_audit_partitions.py,
tests/security/test_batch_a_hardening.py,
tests/streaming/test_sse_quirks_batch_a.py,
docs/LAPORAN_BATCH_A_V1_1.md.

Diubah: apps/gateway/egress/ssrf_guard.py,
apps/gateway/egress/upstream_client.py, apps/gateway/pipeline.py,
apps/gateway/config.py, apps/gateway/main.py,
apps/gateway/audit_emit.py, apps/gateway/redis_services.py,
apps/gateway/middleware/security.py, apps/gateway/routers/chat.py,
apps/gateway/routers/messages.py, apps/gateway/routers/embeddings.py,
apps/control_plane/routers.py, apps/control_plane/dashboard.py,
packages/crypto/envelope.py, packages/crypto/hash_chain.py,
packages/crypto/__init__.py, scripts/rotate_keys.py,
tests/conftest.py, tests/unit/test_crypto.py,
tests/integration/test_postgres_rls_control.py,
.env.example, SECURITY.md, docs/RUNBOOK_INSIDEN_3X24.md,
docs/CHECKLIST_FASE.md, docs/LAPORAN_AUDIT_FINAL.md.

## 3. Perintah dan output nyata

- `python -m pytest tests -q` : 127 tests collected, semua lulus,
  0 failed, 0 skipped, 0 warning yang ditampilkan.
- `ruff check .` : All checks passed.
- `mypy apps packages scripts` : Success, no issues found in 54 files.
- `bandit -q -r apps packages scripts -c pyproject.toml` : exit 0.
- `pip-audit -r requirements.txt` : No known vulnerabilities found.
- `semgrep --metrics=off --config .semgrep.yml apps packages scripts` :
  Ran 5 rules on 54 files, 0 findings.
- Corpus: corpus=570 recall=1.0000 fp_rate=0.0000. Corpus buatan
  sendiri, bukan bukti akurasi dunia nyata.
- Smoke server nyata jalur pinned ke mock upstream loopback demo:
  health 200, chat 200 nik_bocor False, sse 200 nik_bocor False,
  nik_di_log_gateway False.
- Integrasi PostgreSQL 16 nyata lewat pgserver termasuk audit konkuren
  dua instance 16 record chain_seq 1 sampai 16 verify valid, insert
  tahun 2040 masuk partisi DEFAULT, daily digest, revoke, dan MFA
  brute force 429 setelah 10 kegagalan: semua lulus dalam suite di atas.

## 4. Gagal, ditunda, belum terverifikasi

- Ditunda ke Batch B sesuai instruksi: pecah routers.py, corpus
  adversarial, profiling 1 MB, hash lockfile, CI lengkap, helm
  hardening, typo nama runbook, dan daftar perintah lokal lengkap.
- Belum terverifikasi karena tool tidak tersedia: Docker build dan
  compose up, Helm, Terraform, Nginx, Redis atau Valkey server asli,
  Trivy, gitleaks, ZAP, k6, locust. Redis baru diuji dengan fakeredis
  dan fake error. Upstream LLM berbayar dan TLS ke provider asli belum
  diuji; pinning TLS dibuktikan lewat kode SNI dan tes HTTP lokal.
- Jalur pinned memakai HTTP/1.1 satu koneksi per request tanpa pooling.
  Beban tinggi perlu benchmark sebelum klaim throughput apa pun.
- Daily digest hanya berguna bila operator menyalinnya ke WORM
  eksternal. Tanpa itu penulisan ulang rantai tidak terdeteksi.
- Envelope v1 lama tidak dapat dibuka jalur produksi. Data lama wajib
  dimigrasi eksplisit dengan allow_legacy di luar jalur request.

## 5. Berhenti

Batch B tidak dikerjakan. Menunggu konfirmasi Rafie.
