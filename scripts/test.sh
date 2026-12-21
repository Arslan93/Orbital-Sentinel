#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
"$repo_root/.venv/bin/python" -m pytest -q "$repo_root/services/api/tests"
(cd "$repo_root/apps/web" && npm run typecheck && npm run build)
