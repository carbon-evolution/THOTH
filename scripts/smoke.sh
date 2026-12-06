#!/usr/bin/env bash
# End-to-end smoke test against a running stack: every endpoint answers with valid JSON.
set -euo pipefail
base="${1:-http://127.0.0.1:${WEB_PORT:-8787}}"
fail=0
check() {
  local path="$1" code
  code=$(curl -s -o /tmp/smoke.out -w '%{http_code}' "$base$path")
  if [[ "$code" == 200 ]] && python3 -c 'import json,sys; json.load(open("/tmp/smoke.out"))' 2>/dev/null; then
    echo "ok   $path"
  else
    echo "FAIL $path (HTTP $code)"; fail=1
  fi
}
for p in /readyz /api/meta "/api/overview?days=7" "/api/articles?days=7&limit=5" "/api/timeline?days=7" \
         "/api/heatmap?days=7" "/api/countries?days=7" "/api/cves?days=7" "/api/keywords?days=7" \
         "/api/sources" "/api/runs" "/api/articles?q=ransomware" "/api/articles?region=APAC&sort=score"; do
  check "$p"
done
# read the whole page first: `curl | grep -q` fails under pipefail when grep exits before curl has written everything
page=$(curl -fsS "$base/" || true)
[[ "$page" == *THOTH* ]] && echo "ok   / (dashboard)" || { echo "FAIL /"; fail=1; }
exit $fail
