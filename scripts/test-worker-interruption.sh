#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

scenario="${1:-}"
case "$scenario" in
  conversation|conversation-queued|appointment|appointment-after|appointment-unknown|followup) ;;
  *) echo "Uso: bash scripts/test-worker-interruption.sh conversation|conversation-queued|appointment|appointment-after|appointment-unknown|followup" >&2; exit 2 ;;
esac

project="maia-rc-f2-$scenario-$$"
compose=(docker compose --env-file /dev/null -f compose.e2e.yaml -p "$project")
cleanup() {
  "${compose[@]}" unpause model >/dev/null 2>&1 || true
  "${compose[@]}" down -v
}
trap cleanup EXIT

query() {
  "${compose[@]}" exec -T db psql -XqAt -U maia_e2e -d maia_e2e -v ON_ERROR_STOP=1 -c "$1"
}

provider_count() {
  local inspect='import json, sys; from urllib.request import urlopen; print(len(json.load(urlopen("http://127.0.0.1:8080/audit/" + sys.argv[1], timeout=4))[sys.argv[2]]))'
  "${compose[@]}" exec -T model python -c "$inspect" "$1" "$2"
}

"${compose[@]}" up -d --build --wait backend model worker
case "$scenario" in
  conversation|conversation-queued)
    "${compose[@]}" pause model
    "${compose[@]}" exec -T backend python manage.py shell <<'PY'
from uuid import uuid4
from datalayer.models import Conversation
from datalayer.conversations import receive_message

row = Conversation.objects.create(browser_id=uuid4())
receive_message(row.pk, row.browser_id, "Busco casa F2 tras el corte del worker.", uuid4())
PY
    before_sql="SELECT e.status || '|' || j.status FROM core_execution e JOIN procrastinate_jobs j
                ON j.args->>'conversation_id' = e.conversation_id::text WHERE j.task_name='attend_conversation'"
    before_expected="running|doing"
    after_sql="SELECT c.revision || '|' || c.answered_revision || '|' || e.status || '|' || j.status
               FROM core_execution e JOIN core_conversation c ON c.id=e.conversation_id
               JOIN procrastinate_jobs j ON j.args->>'conversation_id'=c.id::text
               WHERE j.task_name='attend_conversation' ORDER BY e.id DESC, j.id DESC LIMIT 1"
    after_expected="1|1|failed|failed"
    if [[ "$scenario" == conversation-queued ]]; then
      after_sql="SELECT c.revision || '|' || c.answered_revision || '|' || old.error_code || '|' || current.status
                 FROM core_conversation c JOIN core_execution old ON old.conversation_id=c.id AND old.revision=1
                 JOIN core_execution current ON current.conversation_id=c.id AND current.revision=2"
      after_expected="2|2|worker_interrupted|completed"
    fi
    ;;
  appointment|appointment-after|appointment-unknown)
    "${compose[@]}" exec -T backend python manage.py shell < frontend/e2e/seed.py
    if [[ "$scenario" == appointment ]]; then
      "${compose[@]}" pause model
    else
      mode=accepted
      if [[ "$scenario" == appointment-unknown ]]; then mode=unknown; fi
      hold="import json, sys; from urllib.request import Request, urlopen; urlopen(Request('http://127.0.0.1:8080/audit/calendar', data=json.dumps({'hold_create': sys.argv[1]}).encode()), timeout=4)"
      "${compose[@]}" exec -T model python -c "$hold" "$mode"
    fi
    "${compose[@]}" exec -T backend python manage.py shell < frontend/e2e/f2_visit.py
    before_sql="SELECT status FROM core_appointmentoperation"
    before_expected="running"
    after_sql="SELECT a.status || '|' || o.status FROM core_appointment a
               JOIN core_appointmentoperation o ON o.appointment_id=a.id"
    after_expected="confirmed|completed"
    if [[ "$scenario" == appointment-unknown ]]; then after_expected="review|review"; fi
    ;;
  followup)
    "${compose[@]}" exec -T backend python manage.py shell <<'PY'
from uuid import uuid4
from datalayer.models import Conversation
from datalayer.followups import maintain, set_permission
from followup_seed import prepare

row = Conversation.objects.create(browser_id=uuid4())
prepare(row.pk, False)
row.refresh_from_db()
set_permission(row, True)
maintain()
PY
    before_sql="SELECT status FROM core_whatsappdelivery"
    before_expected="sending"
    after_sql="SELECT a.status || '|' || d.status FROM core_followupattempt a
               JOIN core_whatsappdelivery d ON a.delivery_id=d.id WHERE a.day=5"
    after_expected="uncertain|uncertain"
    ;;
esac

deadline=$((SECONDS + 30))
while (( SECONDS < deadline )); do
  if [[ $(query "$before_sql") == "$before_expected" ]]; then
    case "$scenario" in
      followup) [[ $(provider_count followup receipts) == 1 ]] && break ;;
      appointment-after) [[ $(provider_count calendar events) == 1 ]] && break ;;
      appointment-unknown) [[ $(provider_count calendar creates) == 1 ]] && break ;;
      *) break ;;
    esac
  fi
  sleep 1
done
(( SECONDS < deadline ))
echo "Antes del corte: $before_expected"
if [[ "$scenario" == conversation-queued ]]; then
  "${compose[@]}" exec -T backend python manage.py shell <<'PY'
from uuid import uuid4
from django.test import Client
from datalayer.models import Conversation

row = Conversation.objects.get()
browser = Client(HTTP_HOST="backend")
session = browser.session
session["browser_id"] = str(row.browser_id)
session.save()
response = browser.post(f"/api/conversations/{row.pk}/messages", {
    "text": "Consulta posterior a la reanudación. Busco otra casa.",
    "client_message_id": str(uuid4()),
}, content_type="application/json")
assert response.status_code == 200 and response.json()["processing"], response.content
PY
  [[ $(query "SELECT count(*) FROM procrastinate_jobs WHERE task_name='attend_conversation' AND status='todo'") == 1 ]]
  echo "Segundo mensaje en cola antes del corte"
fi
"${compose[@]}" kill -s SIGKILL worker
if [[ "$scenario" == followup ]]; then
  release="from urllib.request import Request, urlopen; urlopen(Request('http://127.0.0.1:8080/audit/followup/release-receipt', data=b'{}'), timeout=4)"
  "${compose[@]}" exec -T model python -c "$release"
elif [[ "$scenario" == appointment-after || "$scenario" == appointment-unknown ]]; then
  "${compose[@]}" exec -T model python -c "from urllib.request import Request, urlopen; urlopen(Request('http://127.0.0.1:8080/audit/calendar', data=b'{\"release_create\": true}'), timeout=4)"
else
  "${compose[@]}" unpause model
fi
"${compose[@]}" up -d --wait --scale "worker=${MAIA_F2_WORKERS:-2}" worker

start=$SECONDS
while :; do
  state=$(query "$after_sql")
  if [[ "$state" == "$after_expected" ]]; then break; fi
  if (( SECONDS - start >= 180 )); then break; fi
  sleep 3
done
echo "Después de $((SECONDS - start)) s: $state"
case "$scenario" in
  appointment|appointment-after|appointment-unknown)
    events=$(provider_count calendar events)
    creates=$(provider_count calendar creates)
    echo "Eventos: $events; solicitudes de creación: $creates"
    expected_events=1
    if [[ "$scenario" == appointment-unknown ]]; then expected_events=0; fi
    [[ "$state" == "$after_expected" && "$events" == "$expected_events" && "$creates" == 1 ]]
    "${compose[@]}" exec -T -e "MAIA_F2_EXPECTED=$after_expected" backend python manage.py shell < frontend/e2e/f2_visit.py
    [[ $(provider_count calendar creates) == 1 && $(provider_count calendar events) == "$expected_events" ]] ;;
  followup)
    receipts=$(provider_count followup receipts)
    echo "Transmisiones aceptadas: $receipts"
    [[ "$state" == "$after_expected" && "$receipts" == 1 ]] ;;
  conversation-queued)
    [[ "$state" == "$after_expected" ]]
    "${compose[@]}" exec -T backend python manage.py shell <<'PY'
from django.test import Client
from datalayer.models import Conversation

row = Conversation.objects.get()
browser = Client(HTTP_HOST="backend")
session = browser.session
session["browser_id"] = str(row.browser_id)
session.save()
response = browser.get(f"/api/conversations/{row.pk}")
assert response.status_code == 200, response.content
view = response.json()
assert not view["processing"]
assert [item["role"] for item in view["messages"]] == ["user", "user", "assistant"]
assert view["messages"][-1]["text"] == "Retomamos la búsqueda."
assert not view["messages"][-1]["is_error"]
PY
    echo "El segundo mensaje conservó una sola respuesta sin mostrar un error del turno anterior" ;;
  conversation)
    [[ "$state" == "$after_expected" ]]
    [[ $(query "SELECT count(*) FROM core_message WHERE role='assistant' AND is_error") == 1 ]]
    "${compose[@]}" exec -T backend python manage.py shell <<'PY'
from uuid import uuid4
from django.test import Client
from datalayer.models import Conversation
from datalayer.conversations import receive_message

row = Conversation.objects.get()
browser = Client(HTTP_HOST="backend")
session = browser.session
session["browser_id"] = str(row.browser_id)
session.save()
view = browser.get(f"/api/conversations/{row.pk}").json()
assert not view["processing"]
assert view["messages"][-1]["is_error"] and "otro mensaje" in view["messages"][-1]["text"]
receive_message(row.pk, row.browser_id, "Consulta posterior a la reanudación. Busco otra casa.", uuid4())
PY
    deadline=$((SECONDS + 30))
    while (( SECONDS < deadline )); do
      if [[ $(query "SELECT count(*) FROM core_message WHERE role='assistant' AND NOT is_error") == 1 ]]; then
        echo "El siguiente turno contestó una vez"
        exit 0
      fi
      sleep 1
    done
    exit 1 ;;
esac
