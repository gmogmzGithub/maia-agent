#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

project="maia-worker-recovery-$$"
compose=(docker compose --env-file /dev/null -f compose.e2e.yaml -p "$project")
trap '"${compose[@]}" down -v' EXIT

"${compose[@]}" up -d --wait db
"${compose[@]}" build backend
"${compose[@]}" run --rm --no-deps -T backend sh -ec \
    'python manage.py migrate --noinput && python -m scripts.check_worker_recovery'
