#!/usr/bin/env bash
# One encrypted copy of the database and the photos. Needs DATABASE_URL and BACKUP_PASSPHRASE.
set -euo pipefail
: "${DATABASE_URL:?}" "${BACKUP_PASSPHRASE:?}"
dir=${BACKUP_DIR:-/backups}
keep=${BACKUP_KEEP_DAYS:-30}
umask 077
mkdir -p "$dir"
stamp=$(date -u +%Y%m%dT%H%M%SZ)

# Written under a temporary name and renamed only when the whole pipeline succeeded, so that a
# failed or half-written file is never taken for a backup.
trap 'rm -f "$dir"/*.part' EXIT
seal() {
  openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass env:BACKUP_PASSPHRASE >"$dir/$1.part"
}
keep_file() {
  mv "$dir/$1.part" "$dir/$1"
  (cd "$dir" && sha256sum "$1" >"$1.sha256")
}

db="db-$stamp.dump.enc"
pg_dump --format=custom --no-owner "$DATABASE_URL" | seal "$db"
keep_file "$db"
if [ -d "${MEDIA_DIR:-}" ]; then
  photos="media-$stamp.tar.gz.enc"
  tar -C "$MEDIA_DIR" -czf - . | seal "$photos"
  keep_file "$photos"
fi

# Reached only when the new backup succeeded, so old ones are never the last thing removed.
find "$dir" -maxdepth 1 \( -name 'db-*.enc*' -o -name 'media-*.enc*' \) -mtime +"$keep" -delete
echo "backup $stamp done"
