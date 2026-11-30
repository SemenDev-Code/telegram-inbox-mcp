import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

UPDATE_KINDS = ("message", "channel_post")
SQLITE_MAX_INT = (1 << 63) - 1
MAX_MESSAGE_LENGTH = 4096
OFFSET_MAX_AGE = 5 * 24 * 60 * 60

SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS messages (
    update_id INTEGER NOT NULL UNIQUE,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    sent_at INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS messages_by_date ON messages (sent_at DESC, update_id DESC);
CREATE TABLE IF NOT EXISTS poll_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    next_offset INTEGER NOT NULL,
    observed_at INTEGER NOT NULL
);
COMMIT;
"""


class UpdateError(ValueError):
    pass


@dataclass(frozen=True)
class Checkpoint:
    offset: int | None = None
    observed_at: int = 0

    def offset_at(self, now: int) -> int | None:
        if 0 <= now - self.observed_at < OFFSET_MAX_AGE:
            return self.offset
        return None


@dataclass(frozen=True)
class Message:
    chat_id: int
    message_id: int
    sent_at: int
    text: str


def _integer(value: object, minimum: int, maximum: int = SQLITE_MAX_INT) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _extract(update: dict, allowed: set[int]) -> Message | None:
    for kind in UPDATE_KINDS:
        if kind in update:
            message = update[kind]
            break
    else:
        return None

    if not isinstance(message, dict) or not isinstance(message.get("chat"), dict):
        raise UpdateError("A Telegram message is missing its chat")
    chat_id = message["chat"].get("id")
    if not _integer(chat_id, -SQLITE_MAX_INT) or chat_id == 0:
        raise UpdateError("A Telegram message has an invalid chat ID")
    if chat_id not in allowed:
        return None

    text = message.get("text", message.get("caption"))
    if text is None or text == "":
        return None
    message_id, sent_at = message.get("message_id"), message.get("date")
    if not isinstance(text, str) or not _integer(message_id, 0) or not _integer(sent_at, 0):
        raise UpdateError("A Telegram message has invalid text, ID or date")
    if message_id == 0:
        return None
    return Message(chat_id, message_id, sent_at, text[:MAX_MESSAGE_LENGTH])


class Inbox:
    def __init__(self, path: Path):
        self.path = path.resolve()

    def initialize(self) -> None:
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)

    def _read_only(self) -> sqlite3.Connection:
        return sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True)

    @staticmethod
    def _checkpoint(db: sqlite3.Connection) -> Checkpoint:
        row = db.execute("SELECT next_offset, observed_at FROM poll_state WHERE id = 1").fetchone()
        return Checkpoint(*row) if row else Checkpoint()

    def checkpoint(self) -> Checkpoint:
        with closing(self._read_only()) as db:
            return self._checkpoint(db)

    def ingest(self, updates: list, allowed: set[int], checkpoint: Checkpoint, *, now: int) -> int:
        if not updates:
            return 0

        saved = 0
        highest = 0
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._checkpoint(db) != checkpoint:
                raise UpdateError("Another collector moved the checkpoint. Run one collector per bot.")

            for update in updates:
                update_id = update.get("update_id") if isinstance(update, dict) else None
                if not _integer(update_id, 1, SQLITE_MAX_INT - 1):
                    raise UpdateError("Telegram returned an invalid update ID")
                highest = max(highest, update_id)
                message = _extract(update, allowed)
                if message is None:
                    continue
                saved += db.execute(
                    """INSERT INTO messages (update_id, chat_id, message_id, sent_at, text)
                       VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                    (update_id, message.chat_id, message.message_id, message.sent_at, message.text),
                ).rowcount

            active_offset = checkpoint.offset_at(now)
            if active_offset is None or highest + 1 > active_offset:
                db.execute(
                    """INSERT INTO poll_state (id, next_offset, observed_at) VALUES (1, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET next_offset = excluded.next_offset,
                           observed_at = excluded.observed_at""",
                    (highest + 1, now),
                )
        return saved

    def list_messages(self, limit: int, chat_id: int | None = None) -> list[Message]:
        return self._query(limit, chat_id)

    def search_messages(self, query: str, limit: int, chat_id: int | None = None) -> list[Message]:
        return self._query(limit, chat_id, query.casefold())

    def _query(self, limit: int, chat_id: int | None, query: str | None = None) -> list[Message]:
        with closing(self._read_only()) as db:
            db.create_function("casefold", 1, str.casefold, deterministic=True)
            rows = db.execute(
                """SELECT chat_id, message_id, sent_at, text FROM messages
                   WHERE (? IS NULL OR chat_id = ?) AND (? IS NULL OR instr(casefold(text), ?) > 0)
                   ORDER BY sent_at DESC, update_id DESC LIMIT ?""",
                (chat_id, chat_id, query, query, limit),
            )
            return [Message(*row) for row in rows]
