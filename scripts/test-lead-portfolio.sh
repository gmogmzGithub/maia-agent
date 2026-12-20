#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/../backend"
evidence="${MAIA_PORTFOLIO_EVIDENCE:-$(mktemp -d)}"
mkdir -p -- "$evidence"
export MAIA_PORTFOLIO_EVIDENCE="$(cd "$evidence" && pwd)"
echo "Bitácora de prospectos en $MAIA_PORTFOLIO_EVIDENCE"
container=$(docker run -d --rm -e POSTGRES_USER=maia_lab -e POSTGRES_PASSWORD=maia_lab \
    -e POSTGRES_DB=cartera -p 127.0.0.1::5432 postgres:17-alpine)
trap 'docker stop "$container" >/dev/null' EXIT
for _ in {1..30}; do
    if docker exec "$container" pg_isready -U maia_lab -d cartera >/dev/null; then break; fi
    sleep 1
done
endpoint=$(docker port "$container" 5432/tcp)
export DATABASE_URL="postgresql://maia_lab:maia_lab@$endpoint/cartera"
export PYTHON_DOTENV_DISABLED=1
.venv/bin/pytest -q scripts/check_lead_portfolio.py tests/test_lead_attention.py "$@"
