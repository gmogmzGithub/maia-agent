"""One operational decision for capture lists, counters and pending work."""

from datalayer.publication_authorization import publication_work


def capture_work(capture):
    actions = []

    def add(action, reason, since, priority=0, **metadata):
        actions.append(
            {"action": action, "reason": reason, "since": since, "priority": priority, **metadata}
        )

    if capture.pending_request:
        add(
            "resolve_request",
            "Resolver la solicitud del propietario",
            capture.pending_request.get("created_at") or capture.updated_at,
        )
    if capture.status == "submitted":
        add("review", "Revisar solicitud", capture.submitted_at or capture.updated_at)
    publication = publication_work(capture)
    if publication and publication["pending"]:
        add(
            "publish",
            publication["reason"],
            capture.updated_at,
            publication["priority"],
            property_id=capture.property_id,
            ready=publication["ready"],
        )
    if capture.status == "expired":
        add("renew", "Revisar y renovar exclusividad", capture.updated_at)
    from datalayer.deliveries import incident

    failures = [notice for notice in capture.deliveries.all() if incident(notice)]
    if failures:
        add(
            "notification",
            "Revisar avisos: " + "; ".join(f"Aviso {row.pk}, {row.channel}: {row.status}" for row in failures),
            min(row.created_at for row in failures),
        )
    base = {
        "submitted": "review",
        "approved": "process",
        "accepted": "process",
        "published": "published",
    }.get(capture.status, "all")
    tabs = (["review"] if actions else []) + (
        [base]
        if base != "all" and base != "review" and (capture.status != "accepted" or not actions)
        else []
    )
    return {
        "actions": actions,
        "publication": publication,
        "tab": tabs[0] if tabs else "all",
        "tabs": tabs,
    }
