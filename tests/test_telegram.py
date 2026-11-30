import json
import unittest
from unittest.mock import patch

from telegram_inbox_mcp.telegram import TelegramError, get_updates


class TelegramTests(unittest.TestCase):
    @patch("telegram_inbox_mcp.telegram.HTTPSConnection")
    def test_uses_get_updates_with_bounded_long_polling(self, https):
        connection = https.return_value
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"ok": true, "result": [{"update_id": 91}]}'

        self.assertEqual(get_updates("123:example-token", 90), [{"update_id": 91}])

        self.assertEqual(https.call_args.args, ("api.telegram.org",))
        method, path = connection.request.call_args.args
        self.assertEqual((method, path), ("POST", "/bot123:example-token/getUpdates"))
        self.assertEqual(
            json.loads(connection.request.call_args.kwargs["body"]),
            {"offset": 90, "limit": 100, "timeout": 30, "allowed_updates": ["message", "channel_post"]},
        )
        connection.close.assert_called_once()

    @patch("telegram_inbox_mcp.telegram.HTTPSConnection")
    def test_error_does_not_include_bot_token(self, https):
        connection = https.return_value
        response = connection.getresponse.return_value
        response.status = 409
        response.read.return_value = b'{"ok": false, "description": "123:example-token"}'

        with self.assertRaisesRegex(TelegramError, "^Telegram getUpdates returned HTTP 409$"):
            get_updates("123:example-token", None)
