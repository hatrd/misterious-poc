#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-${1:-}}"
if [[ -z "${BASE_URL}" ]]; then
  echo "Usage: BASE_URL=http://127.0.0.1:3000 [PROXY_URL=...] [TOKEN=...] [PAGE_SIZE=1000] [PAGE_COUNT=1] [OUT_DIR=...] $0 [BASE_URL]" >&2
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

PAGE_SIZE="${PAGE_SIZE:-1000}"
PAGE_COUNT="${PAGE_COUNT:-1}"

SAFE_BASE="${BASE_URL//\//_}"
SAFE_BASE="${SAFE_BASE//:/_}"
OUT_DIR="${OUT_DIR:-data/$SAFE_BASE}"

CURL_OPTS=(-sS)
if [[ -n "${PROXY_URL:-}" ]]; then
  CURL_OPTS+=(-x "$PROXY_URL")
fi

umask 077
mkdir -p "$OUT_DIR"

{
  echo "BASE_URL=$BASE_URL"
  echo "TOKEN=$TOKEN"
  echo "PAGE_SIZE=$PAGE_SIZE"
  echo "PAGE_COUNT=$PAGE_COUNT"
  echo "GENERATED_AT=$(date -u +\"%Y-%m-%dT%H:%M:%SZ\")"
} >"$OUT_DIR/meta.txt"

request() {
  local method="$1"
  local path="$2"
  local out_base="$3"

  mkdir -p "$(dirname "$out_base")"
  curl "${CURL_OPTS[@]}" -X "$method" "$BASE_URL$path" \
    -H "Authorization: Bearer $TOKEN" \
    -D "${out_base}.headers.txt" \
    -o "${out_base}.body"
}

echo "BASE_URL=$BASE_URL"
echo "TOKEN=$TOKEN"
echo "OUT_DIR=$OUT_DIR"

echo "== refresh =="
request "POST" "/web/auth/refresh" "$OUT_DIR/web/refresh"

echo "== admin/claude-relay-config =="
request "GET" "/admin/claude-relay-config" "$OUT_DIR/admin/claude-relay-config"

echo "== admin/dashboard =="
request "GET" "/admin/dashboard" "$OUT_DIR/admin/dashboard"

proxy_endpoints=(
  "/admin/claude-accounts"
  "/admin/claude-console-accounts"
  "/admin/gemini-accounts"
  "/admin/gemini-api-accounts"
  "/admin/openai-accounts"
  "/admin/azure-openai-accounts"
  "/admin/openai-responses-accounts"
  "/admin/ccr-accounts"
  "/admin/droid-accounts"
  "/admin/bedrock-accounts"
)

for path in "${proxy_endpoints[@]}"; do
  name="${path#/}"
  echo "== $name =="
  request "GET" "$path" "$OUT_DIR/$name"
done

for page in $(seq 1 "$PAGE_COUNT"); do
  page_pad="$(printf "%03d" "$page")"

  echo "== admin/api-keys page $page =="
  request "GET" "/admin/api-keys?pageSize=$PAGE_SIZE&page=$page" "$OUT_DIR/admin/api-keys/page-$page_pad"

  echo "== users page $page =="
  request "GET" "/users?pageSize=$PAGE_SIZE&page=$page" "$OUT_DIR/users/page-$page_pad"
done
