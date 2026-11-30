# Telegram Inbox MCP

A local inbox for messages a Telegram bot receives from a chat allowlist. The collector writes to SQLite. A separate, read-only MCP server lists and searches those messages over stdio.

## Run the synthetic demo

From the repository root, create and activate a Python 3.12 virtual environment.

```sh
python -m venv .venv
source .venv/bin/activate
```

In Windows PowerShell, use `.\.venv\Scripts\Activate.ps1` to activate the environment. Then run the demo.

```sh
python -m pip install -e .
python -m telegram_inbox_mcp demo
```

The demo launches a real MCP subprocess with a temporary SQLite database and calls both tools using the official Python SDK. Listing returns the two newest fixture messages. Searching for `coffee` returns one message about a delivery to the test kitchen. Everything runs offline after dependency installation. [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/get-started/)

## Connect an MCP client

Use the absolute path to the Python executable in the environment where you installed the project. This example uses the synthetic inbox.

```json
{
  "mcpServers": {
    "telegram-inbox": {
      "command": "YOUR_VENV_PYTHON_ABSOLUTE_PATH",
      "args": ["-m", "telegram_inbox_mcp", "serve", "--fixture"]
    }
  }
}
```

| Tool | Arguments | Result |
| --- | --- | --- |
| `list_messages` | Optional `limit` and `chat_id` | Newest messages first |
| `search_messages` | Required `query`, optional `limit` and `chat_id` | Newest literal substring matches first, with Unicode case folding |

Both tools return `messages` containing `chat_id`, `message_id`, `sent_at` (Unix seconds, UTC) and `text`. The limit defaults to 10 and accepts 1–25. Search accepts up to 160 characters and trims surrounding whitespace.

## Collect from a bot

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOWED_CHAT_IDS` in the collector process environment. The allowlist is a comma-separated list of numeric chat IDs. Use one collector and one database per bot. Polling requires a bot without an active webhook. [Telegram Bot API](https://core.telegram.org/bots/api#getupdates)

```sh
python -m telegram_inbox_mcp collect --db inbox.sqlite3
```

Add `--once` to process one polling batch. To read that database, replace `--fixture` in the client configuration with `--db` and the absolute database path. Only pair a live database with a trusted local client. SQLite stores message text in plaintext, and changing the collection allowlist leaves existing rows in the database.

The collector stores the first text or caption it sees for each new message or channel post in an allowed chat. It skips edits, media files and updates from other chats. It uses the update ID and the `(chat_id, message_id)` pair to deduplicate retries and commits the next offset in the same transaction as the messages. The next poll uses that committed offset to acknowledge the processed batch. A checkpoint older than five days is omitted because Telegram can reset update IDs after a week of inactivity. Collection covers only messages Telegram delivers to the bot under its chat permissions and update retention. [Telegram update delivery](https://core.telegram.org/bots/api#getting-updates)

## Checks

```sh
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check .
python -m unittest discover -s tests -v
```
