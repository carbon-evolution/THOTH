#!/usr/bin/env bash
# pg_dump (custom format) of the cybernews database into backups/, keeping the newest 14.
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
mkdir -p backups
out="backups/cybernews-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$out"
echo "backup written: $out ($(du -h "$out" | cut -f1))"
# Rotation: delete dumps beyond the newest 14 (only files matching our own name pattern).
ls -1t backups/cybernews-*.dump | tail -n +15 | while read -r old; do rm -- "$old"; done
