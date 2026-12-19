"""Navigation indices derived from the same operational decisions as the inbox."""

from datalayer.easybroker.work import pending_imports  # noqa: F401 - compatibility for existing callers
from datalayer.pending_work import work_items


def attention(actor, session_hash):
    items = work_items(actor, session_hash)
    indices = {
        "inventory": {},
        "captures": {},
        "prospects": {},
        "prospect_ids": {},
        "advisors": {},
        "appointments": {},
        "easybroker": {},
        "connection_warnings": {},
    }
    for item in items:
        for index, identity in item.attention.items():
            indices[index][identity] = None

    return {
        "pending": [item.payload for item in items],
        **{index: list(records) for index, records in indices.items() if index != "connection_warnings"},
        "connection_warnings": len(indices["connection_warnings"]),
    }
