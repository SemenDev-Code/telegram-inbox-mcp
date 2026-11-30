import json
import re
import time
from collections.abc import Callable
from contextlib import closing
from http.client import HTTPException, HTTPSConnection

from .store import SQLITE_MAX_INT, UPDATE_KINDS, Inbox

POLL_SECONDS = 30
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class TelegramError(RuntimeError):
    pass


def parse_allowlist(value: str) -> set[int]:
    parts = [part.strip() for part in value.split(",")]
    if any(not re.fullmatch(r"-?[0-9]{1,19}", part) for part in parts):
        raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS must contain comma-separated chat IDs")
    chat_ids = {int(part) for part in parts}
    if any(chat_id == 0 or abs(chat_id) > SQLITE_MAX_INT for chat_id in chat_ids):
        raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS contains an invalid chat ID")
    return chat_ids


def get_updates(token: str, offset: int | None) -> list:
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        raise TelegramError("TELEGRAM_BOT_TOKEN must contain a Telegram bot token")
    parameters = {"limit": 100, "timeout": POLL_SECONDS, "allowed_updates": list(UPDATE_KINDS)}
    if offset is not None:
        parameters["offset"] = offset

    try:
        with closing(HTTPSConnection("api.telegram.org", timeout=POLL_SECONDS + 10)) as connection:
            connection.request(
                "POST",
                f"/bot{token}/getUpdates",
                body=json.dumps(parameters),
                headers={"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            if response.status != 200:
                raise TelegramError(f"Telegram getUpdates returned HTTP {response.status}")
            content = response.read(MAX_RESPONSE_BYTES + 1)
    except (OSError, HTTPException):
        raise TelegramError("Telegram getUpdates request failed") from None

    if len(content) > MAX_RESPONSE_BYTES:
        raise TelegramError("Telegram getUpdates response exceeded the 8 MiB limit")
    try:
        payload = json.loads(content)
    except (ValueError, RecursionError):
        raise TelegramError("Telegram getUpdates returned invalid JSON") from None
    if (
        not isinstance(payload, dict)
        or payload.get("ok") is not True
        or not isinstance(payload.get("result"), list)
    ):
        raise TelegramError("Telegram getUpdates returned an unexpected response")
    return payload["result"]


def poll_once(inbox: Inbox, allowed: set[int], fetch: Callable[[int | None], list]) -> int:
    checkpoint = inbox.checkpoint()
    updates = fetch(checkpoint.offset_at(int(time.time())))
    return inbox.ingest(updates, allowed, checkpoint, now=int(time.time()))
