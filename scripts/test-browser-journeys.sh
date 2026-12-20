#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

journey="${1:?Elige capture, capture-auto, capture-auto-stress, capture-reconnect, visit o visit-stress}"
case "$journey" in
  capture|capture-auto|capture-auto-stress|capture-reconnect|visit|visit-stress) ;;
  *) exit 2 ;;
esac
project="maia-browser-test-$$"
compose=(docker compose --env-file /dev/null -f compose.e2e.yaml -p "$project")
override=""
if [[ "$journey" == visit-stress || -n "${MAIA_F4_DB_CONNECTIONS:-}${MAIA_F4_DB_POOL_MAX:-}" ]]; then
  [[ "$journey" == capture-auto-stress || "$journey" == visit-stress ]]
  connections="${MAIA_F4_DB_CONNECTIONS:-100}"
  default_pool=0
  if [[ "$journey" == visit-stress ]]; then default_pool=40; fi
  pool_max="${MAIA_F4_DB_POOL_MAX:-$default_pool}"
  [[ "$connections" =~ ^[0-9]{1,3}$ && "$pool_max" =~ ^[0-9]{1,3}$ ]]
  override=$(mktemp)
  printf 'services:\n  db:\n    command: [postgres, -c, max_connections=%s]\n  backend:\n    environment:\n      MAIA_E2E_DB_POOL_MAX: "%s"\n' "$connections" "$pool_max" > "$override"
  if [[ "$journey" == visit-stress ]]; then
    cat >> "$override" <<'YAML'
    volumes:
      - ./frontend/e2e/lab_web.py:/app/lab_web.py:ro
    command: sh -ec "python manage.py migrate --noinput && python /app/lab_web.py"
YAML
  fi
  compose+=(-f "$override")
fi
cleanup() {
  if [[ -n "${MAIA_F4_LOG_DIR:-}" ]]; then
    mkdir -p -- "$MAIA_F4_LOG_DIR"
    for service in web backend db worker; do
      "${compose[@]}" logs --no-color --timestamps "$service" > "$MAIA_F4_LOG_DIR/$service.log" 2>&1 || true
    done
    "${compose[@]}" exec -T backend cat /proc/net/netstat > "$MAIA_F4_LOG_DIR/backend-netstat.txt" 2>&1 || true
  fi
  "${compose[@]}" down -v
  if [[ -n "$override" ]]; then rm -f -- "$override"; fi
}
trap cleanup EXIT

"${compose[@]}" up -d --build --wait web worker </dev/null
"${compose[@]}" exec -T -e MAIA_PROFILE_WRITES=seed backend python manage.py shell < frontend/e2e/http_profile.py
(
  cd frontend
  MAIA_E2E_PROJECT="$project" MAIA_F4_JOURNEY="$journey" node e2e/browser_journeys.mjs
)
