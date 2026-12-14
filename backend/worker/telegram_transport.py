"""One private-chat Telegram adapter for team alerts, independent of their storage."""

import httpx
from django.conf import settings


def send(payload, *, client=None):
    owned = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=False)
    sending = False
    try:
        base = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}"
        check = client.post(base + "/getChat", json={"chat_id": payload["chat_id"]}).json()
        if not check.get("ok"):
            return "failed", "private_chat_unavailable", ""
        chat = check.get("result", {})
        if chat.get("type") != "private" or str(chat.get("id")) != str(payload["chat_id"]):
            return "failed", "private_chat_required", ""
        sending = True
        result = client.post(base + "/sendMessage", json=payload).json()
        if result.get("ok") and result.get("result", {}).get("message_id"):
            return "sent", "", str(result["result"]["message_id"])
        if result.get("ok") is False and 400 <= result.get("error_code", 0) < 500:
            return "failed", f"telegram_{result['error_code']}", ""
        return "uncertain", "send_result_unknown", ""
    except httpx.ConnectError:
        return "failed", "connection_failed", ""
    except Exception as exc:
        # Neither provider bodies nor exception text are safe to log.
        return "uncertain" if sending else "failed", type(exc).__name__[:80], ""
    finally:
        if owned:
            client.close()
