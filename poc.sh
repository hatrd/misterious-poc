#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-${1:-}}"
if [[ -z "${BASE_URL}" ]]; then
  echo "Usage: BASE_URL=http://127.0.0.1:3000 [PROXY_URL=...] [TOKEN=...] $0 [BASE_URL]" >&2
  exit 1
fi

BASE_URL="${BASE_URL%/}"

TOKEN="${TOKEN:-}"
if [[ -z "${TOKEN}" ]]; then
  if command -v openssl >/dev/null 2>&1; then
    TOKEN="$(openssl rand -hex 16)"
  else
    TOKEN="$(LC_ALL=C tr -dc 'a-f0-9' </dev/urandom | head -c 32)"
  fi
fi

CURL_OPTS=(-sS -i)
if [[ -n "${PROXY_URL:-}" ]]; then
  CURL_OPTS+=(-x "$PROXY_URL")
fi

echo "BASE_URL=$BASE_URL"
echo "TOKEN=$TOKEN"

echo "== refresh =="
curl "${CURL_OPTS[@]}" -X POST "$BASE_URL/web/auth/refresh" \
  -H "Authorization: Bearer $TOKEN"

echo
echo "== admin =="
curl "${CURL_OPTS[@]}" "$BASE_URL/admin/claude-relay-config" \
  -H "Authorization: Bearer $TOKEN"
