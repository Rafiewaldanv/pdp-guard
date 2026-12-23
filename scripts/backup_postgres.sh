#!/usr/bin/env bash
# Backup PostgreSQL PDP-Guard memakai pg_dump format custom.
#
# Environment wajib, pilih salah satu cara:
#   DATABASE_URL                 URL koneksi dari secret manager operator, atau
#   PGHOST PGDATABASE PGUSER     plus PGPASSWORD atau file ~/.pgpass
# Environment opsional:
#   PGPORT            default 5432
#   PGSSLMODE         misalnya require atau verify-full
#   BACKUP_DIR        default ./backups
#   BACKUP_RETENTION_DAYS  hapus backup lama pola pdp-guard-*.dump bila diisi
#
# Script gagal bila environment kosong. Secret tidak dicetak dan tidak
# diteruskan sebagai argumen baris perintah. DATABASE_URL diurai di proses
# Python lalu diteruskan ke pg_dump lewat environment libpq.
set -euo pipefail
set +x
umask 077

fail() {
  printf 'backup_postgres: %s\n' "$1" >&2
  exit 1
}

if [ -z "${DATABASE_URL:-}" ]; then
  [ -n "${PGHOST:-}" ] || fail "PGHOST kosong dan DATABASE_URL tidak diisi"
  [ -n "${PGDATABASE:-}" ] || fail "PGDATABASE kosong dan DATABASE_URL tidak diisi"
  [ -n "${PGUSER:-}" ] || fail "PGUSER kosong dan DATABASE_URL tidak diisi"
  if [ -z "${PGPASSWORD:-}" ] && [ ! -f "${PGPASSFILE:-$HOME/.pgpass}" ]; then
    fail "PGPASSWORD kosong dan file pgpass tidak ditemukan"
  fi
fi

if [ -n "${BACKUP_RETENTION_DAYS:-}" ]; then
  case "$BACKUP_RETENTION_DAYS" in
    *[!0-9]*|"") fail "BACKUP_RETENTION_DAYS harus bilangan bulat" ;;
  esac
fi

command -v pg_dump >/dev/null 2>&1 || fail "pg_dump tidak ditemukan di PATH"

backup_dir="${BACKUP_DIR:-./backups}"
mkdir -p "$backup_dir"

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_name="pdp-guard-${timestamp}.dump"
backup_path="${backup_dir}/${backup_name}"
tmp_path="${backup_path}.tmp.$$"

cleanup() {
  rm -f "$tmp_path"
}
trap cleanup EXIT

# pg_dump menulis ke file sementara dulu. File final hanya muncul bila
# pg_dump selesai tanpa error, jadi backup setengah jadi tidak terpakai.
if [ -n "${DATABASE_URL:-}" ]; then
  command -v python3 >/dev/null 2>&1 || fail "python3 dibutuhkan untuk mengurai DATABASE_URL"
  TMP_PATH="$tmp_path" python3 - <<'PYEOF'
import os
import subprocess
import sys
from urllib.parse import unquote, urlparse

url = urlparse(os.environ["DATABASE_URL"])
if url.scheme not in {"postgres", "postgresql"} or not url.hostname:
    print("backup_postgres: DATABASE_URL tidak valid", file=sys.stderr)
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
    print("backup_postgres: DATABASE_URL tidak memuat database atau user", file=sys.stderr)
    raise SystemExit(1)

result = subprocess.run(
    [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-acl",
        "--file",
        os.environ["TMP_PATH"],
    ],
    env=env,
    check=False,
)
raise SystemExit(result.returncode)
PYEOF
else
  PGPORT="${PGPORT:-5432}" pg_dump \
    --format=custom \
    --no-owner \
    --no-acl \
    --file "$tmp_path"
fi

[ -s "$tmp_path" ] || fail "hasil pg_dump kosong"
mv "$tmp_path" "$backup_path"
trap - EXIT

if command -v sha256sum >/dev/null 2>&1; then
  (cd "$backup_dir" && sha256sum "$backup_name" > "${backup_name}.sha256")
fi

if [ -n "${BACKUP_RETENTION_DAYS:-}" ]; then
  find "$backup_dir" -maxdepth 1 -type f -name 'pdp-guard-*.dump' \
    -mtime "+${BACKUP_RETENTION_DAYS}" -delete
  find "$backup_dir" -maxdepth 1 -type f -name 'pdp-guard-*.dump.sha256' \
    -mtime "+${BACKUP_RETENTION_DAYS}" -delete
fi

printf 'Backup selesai: %s\n' "$backup_path"
printf 'Salin backup ke penyimpanan terenkripsi di luar host database dan uji restore berkala.\n'
