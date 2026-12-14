"""Navigation indices derived from the same operational decisions as the inbox."""

from datalayer.easybroker.work import pending_imports  # noqa: F401 - compatibility for existing callers
from datalayer.pending_work import pending_work


def attention(actor, session_hash):
    tasks = pending_work(actor, session_hash)

    def records(actions):
        return list(dict.fromkeys(task["record_id"] for task in tasks if task["action"] in actions))

    return {
        "pending": tasks,
        "inventory": list(
            dict.fromkeys(
                task["property_id"]
                for task in tasks
                if task["action"] == "publish" and task.get("ready")
            )
        ),
        "captures": records({"review", "resolve_request", "publish", "renew", "notification"}),
        "prospects": list(
            dict.fromkeys(
                task.get("conversation_id", task["record_id"])
                for task in tasks
                if task["action"] in {"attend", "whatsapp", "team_notification"}
                and not task.get("appointment_id")
            )
        ),
        "prospect_ids": list(
            dict.fromkeys(task["prospect_id"] for task in tasks if task.get("prospect_id"))
        ),
        "advisors": [int(value) for value in records({"calendar_confirm"})],
        "appointments": list(
            dict.fromkeys(
                task.get("appointment_id") or task["record_id"]
                for task in tasks
                if task["action"] in {"review_visit", "visit_result"}
                or (task["action"] == "team_notification" and task.get("appointment_id"))
            )
        ),
        "easybroker": records({"review_import"}),
        "connection_warnings": len(records({"connection"})),
    }
