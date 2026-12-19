#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

project="maia-browser-test-$$"
compose=(docker compose --env-file /dev/null -f compose.e2e.yaml -p "$project")
if [[ "${MAIA_E2E_VIDEO:-}" == 1 ]]; then
    compose+=(-f compose.e2e-video.yaml)
fi
cleanup() {
    "${compose[@]}" down -v
}
trap cleanup EXIT

"${compose[@]}" up -d --build --wait
"${compose[@]}" exec -T backend python manage.py shell < frontend/e2e/seed.py
(
    cd frontend
    MAIA_E2E_PROJECT="$project" pnpm exec playwright test "$@"
)
