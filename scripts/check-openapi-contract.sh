#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
generated=$(mktemp -d)
trap 'rm -rf -- "$generated"' EXIT

PYTHON_DOTENV_DISABLED=1 DJANGO_DEBUG=true uv run --frozen --directory "$root/backend" \
  python manage.py export_openapi > "$generated/openapi.json"
pnpm --dir "$root/frontend" exec openapi-typescript "$generated/openapi.json" \
  -o "$generated/api-schema.d.ts"

stale=0
for path in openapi.json src/shared/lib/api-schema.d.ts; do
  if ! cmp -s "$generated/${path##*/}" "$root/frontend/$path"; then
    printf 'Contrato desactualizado en frontend/%s\n' "$path" >&2
    stale=1
  fi
done
exit "$stale"
