#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
"$repo_root/scripts/test.sh"
python3 "$repo_root/scripts/benchmark.py" --url "${API_URL:-http://127.0.0.1:8000}" --samples 20
