#!/usr/bin/env bash
# Back up, restore into a scratch database and compare. Run while nobody is using the system.
set -euo pipefail
: "${DATABASE_URL:?}" "${BACKUP_PASSPHRASE:?}"
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
scratch="${DATABASE_URL%/*}/hotelos_drill"
admin="${DATABASE_URL%/*}/postgres"
cleanup() {
  psql "$admin" -qc "drop database if exists hotelos_drill" || true
  rm -rf "$work"
}
trap cleanup EXIT

BACKUP_DIR="$work" MEDIA_DIR="" bash "$here/backup.sh"
psql "$admin" -qc "drop database if exists hotelos_drill" -c "create database hotelos_drill"
bash "$here/restore.sh" "$work"/db-*.dump.enc "$scratch"
psql "$DATABASE_URL" -tA -f "$here/fingerprint.sql" >"$work/before"
psql "$scratch" -tA -f "$here/fingerprint.sql" >"$work/after"
diff "$work/before" "$work/after"
echo "restore drill passed: $(wc -l <"$work/after") checks match"
