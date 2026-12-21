"""Optional notification stubs.

Nothing is ever fake-sent: when Telegram/SMTP env vars are absent the result is
"skipped: not configured"; when present this demo build still does not send and
says so. Wire a real sender (or an n8n workflow) before production use.
"""
from .config import settings


def notify(event: str, message: str) -> dict:
    results = {}
    if settings.telegram_bot_token and settings.telegram_chat_id:
        results["telegram"] = "configured but not sent (demo stub)"
    else:
        results["telegram"] = "skipped: not configured"
    if settings.smtp_host and settings.smtp_from and settings.notify_email_to:
        results["email"] = "configured but not sent (demo stub)"
    else:
        results["email"] = "skipped: not configured"
    return {"event": event, "message": message, "channels": results}
