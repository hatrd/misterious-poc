#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  poc_batch.sh [--jobs N] [--refresh] [--scheme http|https] targets.txt

Options:
  --jobs N     Max concurrent poc_dump.sh processes (default: 4)
  --refresh    Delete existing data/<safe_base> and rerun
  --scheme S   Default scheme to add when missing (default: http)
  -h, --help   Show this help

Input:
  targets.txt should contain one host per line, e.g. 116.118.45.49:8080
  Lines starting with # or blank lines are ignored.
EOF
}

JOBS=4
REFRESH=0
SCHEME="http"
LIST_FILE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --jobs)
      JOBS="${2:-}"
      shift
      ;;
    --refresh)
      REFRESH=1
      ;;
    --scheme)
      SCHEME="${2:-}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      LIST_FILE="$1"
      ;;
  esac
  shift
done

if [[ -z "$LIST_FILE" ]]; then
  echo "Missing input file." >&2
  usage >&2
  exit 1
fi

if [[ ! -f "$LIST_FILE" ]]; then
  echo "Input file not found: $LIST_FILE" >&2
  exit 1
fi

if ! [[ "$JOBS" =~ ^[0-9]+$ ]] || (( JOBS < 1 )); then
  echo "Invalid --jobs value: $JOBS" >&2
  exit 1
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
data_dir="$script_dir/data"
mkdir -p "$data_dir"

trim() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  s="${s%"${s##*[![:space:]]}"}"
  printf '%s' "$s"
}

normalize_base_url() {
  local raw="$1"
  if [[ "$raw" == *"://"* ]]; then
    printf '%s' "${raw%/}"
  else
    printf '%s' "${SCHEME}://${raw%/}"
  fi
}

safe_base_for() {
  local base_url="$1"
  local safe="${base_url%/}"
  safe="${safe//\//_}"
  safe="${safe//:/_}"
  printf '%s' "$safe"
}

todo=()
while IFS= read -r line || [[ -n "$line" ]]; do
  line="$(trim "$line")"
  if [[ -z "$line" || "$line" == \#* ]]; then
    continue
  fi

  base_url="$(normalize_base_url "$line")"
  safe_base="$(safe_base_for "$base_url")"
  out_dir="$data_dir/$safe_base"

  if [[ -d "$out_dir" && "$REFRESH" -eq 0 ]]; then
    echo "skip $line (cache hit: $out_dir). Use --refresh to refresh cache."
    continue
  fi

  if [[ -d "$out_dir" && "$REFRESH" -eq 1 ]]; then
    if [[ -z "$safe_base" || "$safe_base" == "." || "$safe_base" == ".." || "$safe_base" == *"/"* ]]; then
      echo "Refusing to delete unsafe path: $out_dir" >&2
      exit 1
    fi
    rm -rf "$out_dir"
  fi

  todo+=("$base_url")
done < "$LIST_FILE"

if (( ${#todo[@]} == 0 )); then
  echo "No targets to run."
  exit 0
fi

pids=()
failures=0

prune_pids() {
  local live=()
  local pid
  for pid in "${pids[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then
      live+=("$pid")
    fi
  done
  pids=("${live[@]}")
}

for base_url in "${todo[@]}"; do
  echo "run $base_url"
  "$script_dir/poc_dump.sh" "$base_url" &
  pids+=("$!")
  if (( ${#pids[@]} >= JOBS )); then
    if ! wait -n; then
      failures=1
    fi
    prune_pids
  fi
done

for pid in "${pids[@]}"; do
  if ! wait "$pid"; then
    failures=1
  fi
done

exit "$failures"
