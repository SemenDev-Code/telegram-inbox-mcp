from .store import Inbox

FIXTURE_CHAT_ID = 41001


def seed_fixture(inbox: Inbox) -> None:
    messages = (
        (FIXTURE_CHAT_ID, "The practice garden opens at noon."),
        (41002, "This synthetic message is outside the allowlist."),
        (FIXTURE_CHAT_ID, "Board game night moved to Friday."),
        (FIXTURE_CHAT_ID, "Coffee bean delivery arrived at the test kitchen."),
    )
    updates = [
        {
            "update_id": 50000 + index,
            "message": {
                "chat": {"id": chat_id},
                "message_id": index,
                "date": 1770120000 + index * 60,
                "text": text,
            },
        }
        for index, (chat_id, text) in enumerate(messages, start=1)
    ]
    inbox.initialize()
    inbox.ingest(updates, {FIXTURE_CHAT_ID}, inbox.checkpoint(), now=1770120300)
