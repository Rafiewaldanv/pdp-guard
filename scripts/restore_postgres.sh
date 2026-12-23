#!/usr/bin/env bash
# Restore PostgreSQL PDP-Guard memakai pg_restore dari backup format custom.
#
# Environment wajib:
#   RESTORE_FILE      path file .dump hasil backup_postgres.sh
#   CONFIRM_RESTORE   harus persis "yes" sebagai pengaman dari restore tak sengaja
# Koneksi, pilih salah satu cara:
#   DATABASE_URL                 URL koneksi dari secret manager operator, atau
#   PGHOST PGDATABASE PGUSER     plus PGPASSWORD atau file ~/.pgpass
# Environment opsional:
#   PGPORT            default 5432
#   PGSSLMODE         misalnya require atau verify-full
#
# PERINGATAN: pg_restore berjalan dengan --clean --if-exists dalam satu
# transaksi. Objek yang ada di database tujuan dan juga ada di backup akan
# dihapus lalu dibuat ulang. Jalankan pertama kali ke database staging.
# Script gagal bila environment kosong. Secret tidak dicetak dan tidak
# diteruskan sebagai argumen baris perintah.
set -euo pipefail
set +x
umask 077

fail() {
  printf 'restore_postgres: %s\n' "$1" >&2
  exit 1
}

[ -n "${RESTORE_FILE:-}" ] || fail "RESTORE_FILE kosong"
[ -f "$RESTORE_FILE" ] || fail "RESTORE_FILE tidak ditemukan"
[ -s "$RESTORE_FILE" ] || fail "RESTORE_FILE kosong isinya"
[ "${CONFIRM_RESTORE:-}" = "yes" ] || fail "isi CONFIRM_RESTORE=yes untuk melanjutkan restore"

if [ -z "${DATABASE_URL:-}" ]; then
  [ -n "${PGHOST:-}" ] || fail "PGHOST kosong dan DATABASE_URL tidak diisi"
  [ -n "${PGDATABASE:-}" ] || fail "PGDATABASE kosong dan DATABASE_URL tidak diisi"
  [ -n "${PGUSER:-}" ] || fail "PGUSER kosong dan DATABASE_URL tidak diisi"
  if [ -z "${PGPASSWORD:-}" ] && [ ! -f "${PGPASSFILE:-$HOME/.pgpass}" ]; then
    fail "PGPASSWORD kosong dan file pgpass tidak ditemukan"
  fi
fi

command -v pg_restore >/dev/null 2>&1 || fail "pg_restore tidak ditemukan di PATH"

# Verifikasi checksum bila file pendamping tersedia di direktori yang sama.
restore_dir="$(dirname "$RESTORE_FILE")"
restore_name="$(basename "$RESTORE_FILE")"
if [ -f "${RESTORE_FILE}.sha256" ] && command -v sha256sum >/dev/null 2>&1; then
  (cd "$restore_dir" && sha256sum --check "${restore_name}.sha256" >/dev/null) \
    || fail "checksum backup tidak cocok, restore dibatalkan"
  printf 'Checksum backup cocok.\n'
fi

printf 'Restore dimulai ke database tujuan dari environment koneksi.\n'

if [ -n "${DATABASE_URL:-}" ]; then
  command -v python3 >/dev/null 2>&1 || fail "python3 dibutuhkan untuk mengurai DATABASE_URL"
  RESTORE_FILE="$RESTORE_FILE" python3 - <<'PYEOF'
import os
import subprocess
import sys
from urllib.parse import unquote, urlparse

url = urlparse(os.environ["DATABASE_URL"])
if url.scheme not in {"postgres", "postgresql"} or not url.hostname:
    print("restore_postgres: DATABASE_URL tidak valid", file=sys.stderr)
    raise SystemExit(1)

env = dict(os.environ)
env.pop("DATABASE_URL", None)
env["PGHOST"] = url.hostname
env["PGPORT"] = str(url.port or 5432)
env["PGDATABASE"] = unquote(url.path.lstrip("/"))
if url.username:
    env["PGUSER"] = unquote(url.username)
if url.password:
    env["PGPASSWORD"] = unquote(url.password)
if not env.get("PGDATABASE") or not env.get("PGUSER"):
    print("restore_postgres: DATABASE_URL tidak memuat database atau user", file=sys.stderr)
    raise SystemExit(1)

result = subprocess.run(
    [
        "pg_restore",
        "--dbname=" + env["PGDATABASE"],
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-acl",
        "--single-transaction",
        "--exit-on-error",
        os.environ["RESTORE_FILE"],
    ],
    env=env,
    check=False,
)
raise SystemExit(result.returncode)
PYEOF
else
  PGPORT="${PGPORT:-5432}" pg_restore --dbname="$PGDATABASE" \
    --clean \
    --if-exists \
    --no-owner \
    --no-acl \
    --single-transaction \
    --exit-on-error \
    "$RESTORE_FILE"
fi

printf 'Restore selesai. Verifikasi skema, RLS, jumlah baris audit metadata, dan health gateway sebelum membuka trafik.\n'
