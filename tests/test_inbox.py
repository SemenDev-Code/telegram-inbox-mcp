import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from telegram_inbox_mcp.store import Inbox, UpdateError
from telegram_inbox_mcp.telegram import poll_once


def message(update_id, chat_id, message_id, text, *, kind="message", content="text"):
    return {
        "update_id": update_id,
        kind: {
            "chat": {"id": chat_id},
            "message_id": message_id,
            "date": 1770120000 + message_id,
            content: text,
        },
    }


class InboxTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "inbox.sqlite3"
        self.inbox = Inbox(self.path)
        self.inbox.initialize()

    def test_allowlist_deduplication_and_persisted_offset(self):
        fetch = Mock(
            side_effect=[
                [
                    message(100, 42, 1, "First"),
                    message(101, 99, 1, "Private text outside the allowlist"),
                    message(100, 42, 2, "Duplicate update ID"),
                    message(102, 42, 1, "Duplicate message ID"),
                    message(103, 42, 3, "Synthetic caption", kind="channel_post", content="caption"),
                    {"update_id": 104, "edited_message": {}},
                    message(105, 42, 4, "Synthetic file ID", content="file_id"),
                ],
                [message(100, 42, 1, "Replayed"), {"update_id": 104, "edited_message": {}}],
            ],
        )

        self.assertEqual(poll_once(self.inbox, {42}, fetch), 2)
        reopened = Inbox(self.path)
        self.assertEqual(reopened.checkpoint().offset, 106)
        self.assertEqual(poll_once(reopened, {42}, fetch), 0)
        self.assertEqual(reopened.checkpoint().offset, 106)
        self.assertEqual([call.args for call in fetch.call_args_list], [(None,), (106,)])
        self.assertEqual([row.text for row in reopened.list_messages(10)], ["Synthetic caption", "First"])
        self.assertNotIn(b"Private text outside the allowlist", self.path.read_bytes())

    def test_unusable_message_id_is_skipped(self):
        fetch = Mock(return_value=[message(1, 42, 0, "Scheduled message")])

        self.assertEqual(poll_once(self.inbox, {42}, fetch), 0)
        self.assertEqual(self.inbox.checkpoint().offset, 2)

    def test_sql_failure_rolls_back_messages_and_checkpoint(self):
        batch = [message(100, 42, 1, "First"), message(101, 42, 2, "Second")]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TRIGGER reject_second BEFORE INSERT ON messages
                WHEN NEW.message_id = 2 BEGIN SELECT RAISE(ABORT, 'test'); END""")

        with self.assertRaises(sqlite3.IntegrityError):
            poll_once(self.inbox, {42}, Mock(return_value=batch))

        self.assertEqual(self.inbox.list_messages(10), [])
        self.assertIsNone(self.inbox.checkpoint().offset)

        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TRIGGER reject_second")
        self.assertEqual(poll_once(self.inbox, {42}, Mock(return_value=batch)), 2)
        self.assertEqual(self.inbox.checkpoint().offset, 102)

    def test_malformed_update_and_failed_fetch_preserve_checkpoint(self):
        valid = message(100, 42, 1, "First")
        poll_once(self.inbox, {42}, Mock(return_value=[valid]))

        with self.assertRaises(UpdateError):
            poll_once(self.inbox, {42}, Mock(return_value=[{"update_id": True}]))
        with self.assertRaises(TimeoutError):
            poll_once(self.inbox, {42}, Mock(side_effect=TimeoutError))

        self.assertEqual(self.inbox.checkpoint().offset, 101)
        self.assertEqual(len(self.inbox.list_messages(10)), 1)

    def test_idle_old_offset_is_omitted_and_a_lower_offset_can_be_saved(self):
        self.inbox.ingest([message(100, 42, 1, "First")], {42}, self.inbox.checkpoint(), now=1)
        fetch = Mock(return_value=[message(5, 42, 2, "After a long break")])

        self.assertEqual(poll_once(self.inbox, {42}, fetch), 1)

        fetch.assert_called_once_with(None)
        self.assertEqual(self.inbox.checkpoint().offset, 6)

    def test_literal_unicode_search_and_chat_filter(self):
        updates = [message(1, 42, 1, "СИРЕНЬ 50%_"), message(2, 99, 1, "Сирень 50abc")]
        self.inbox.ingest(updates, {42, 99}, self.inbox.checkpoint(), now=1)

        matches = self.inbox.search_messages("сирень 50%_", limit=5)

        self.assertEqual([row.chat_id for row in matches], [42])
        self.assertEqual(self.inbox.search_messages("сирень", limit=5, chat_id=101), [])
        self.assertEqual([row.chat_id for row in self.inbox.list_messages(5, chat_id=99)], [99])

    def test_reading_missing_database_does_not_create_it(self):
        missing = self.path.with_name("missing.sqlite3")

        with self.assertRaises(sqlite3.OperationalError):
            Inbox(missing).list_messages(10)

        self.assertFalse(missing.exists())
