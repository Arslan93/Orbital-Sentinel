#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
if [[ ! -x "$repo_root/.venv/bin/uvicorn" ]]; then
  echo "Install the backend with: python3 -m venv .venv && .venv/bin/pip install -e './services/api[test]'" >&2
  exit 1
fi
"$repo_root/.venv/bin/uvicorn" app.main:app --app-dir "$repo_root/services/api" --reload --port 8000 &
api_pid=$!
(cd "$repo_root/apps/web" && npm run dev) &
web_pid=$!
trap 'kill "$api_pid" "$web_pid" 2>/dev/null || true' EXIT INT TERM
wait
