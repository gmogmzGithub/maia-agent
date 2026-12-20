#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

project="maia-browser-test-$$"
compose=(docker compose --env-file /dev/null -f compose.e2e.yaml -p "$project")
trap '"${compose[@]}" down -v' EXIT

"${compose[@]}" up -d --build --wait web
"${compose[@]}" exec -T -e MAIA_PROFILE_WRITES=seed backend python manage.py shell < frontend/e2e/http_profile.py
if [[ "${1:-}" == catalog ]]; then
  (
    cd frontend
    MAIA_E2E_PROJECT="$project" node e2e/browser_catalog_profile.mjs
  )
  exit
fi
"${compose[@]}" exec -T backend python manage.py shell <<'PY'
from datalayer.models import User

User.objects.create_user(
    "admin@maia-e2e.invalid", "only-for-maia-e2e", is_staff=True, crm_role="admin",
)
PY
(
  cd frontend
  MAIA_E2E_PROJECT="$project" node e2e/browser_profile.mjs
)
