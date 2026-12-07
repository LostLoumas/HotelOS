#!/usr/bin/env bash
# restore.sh <db-….dump.enc> <empty database URL>
set -euo pipefail
: "${BACKUP_PASSPHRASE:?}"
file=${1:?backup file}
target=${2:?target database URL}

(cd "$(dirname "$file")" && sha256sum --check --quiet "$(basename "$file").sha256")
tables=$(psql "$target" -tAc "select count(*) from pg_tables where schemaname = 'public'")
if [ "$tables" != "0" ]; then
  echo "Refusing to restore: the target database is not empty." >&2
  exit 1
fi
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass env:BACKUP_PASSPHRASE -in "$file" |
  pg_restore --no-owner --exit-on-error --single-transaction --dbname="$target"
echo "restored $(basename "$file")"
