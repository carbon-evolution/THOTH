#!/usr/bin/env bash
# Restore a dump made by backup.sh (replaces existing objects).
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
file="${1:?usage: restore.sh backups/<file>.dump}"
read -r -p "Restore $file into $POSTGRES_DB (existing data is replaced)? [y/N] " a
[ "$a" = y ] || { echo aborted; exit 1; }
docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner < "$file"
docker compose exec -T redis redis-cli INCR cn:data_version >/dev/null
echo "restored $file"
