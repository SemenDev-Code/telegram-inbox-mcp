import argparse
import asyncio
import json
import os
import sqlite3
import sys
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from .fixture import seed_fixture
from .store import Inbox
from .telegram import TelegramError, get_updates, parse_allowlist, poll_once


def _collect(path: Path, *, once: bool) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise TelegramError("Set TELEGRAM_BOT_TOKEN in the collector environment")
    allowed = parse_allowlist(os.environ.get("TELEGRAM_ALLOWED_CHAT_IDS", ""))
    inbox = Inbox(path)
    inbox.initialize()
    fetch = partial(get_updates, token)
    while True:
        saved = poll_once(inbox, allowed, fetch)
        if saved or once:
            print(f"Stored {saved} new messages", file=sys.stderr)
        if once:
            return


async def _demo() -> None:
    from mcp import Client, StdioServerParameters

    server = StdioServerParameters(
        command=sys.executable, args=["-m", "telegram_inbox_mcp", "serve", "--fixture"]
    )
    async with Client(server, read_timeout_seconds=10) as client:
        for tool, arguments in (("list_messages", {"limit": 2}), ("search_messages", {"query": "coffee"})):
            result = await client.call_tool(tool, arguments)
            if result.is_error or result.structured_content is None:
                raise RuntimeError(f"Fixture MCP call failed for {tool}")
            print(json.dumps({"tool": tool, **result.structured_content}, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Collect Telegram bot messages and read them over local MCP stdio"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="Long-poll the Telegram Bot API")
    collect.add_argument("--db", type=Path, required=True)
    collect.add_argument("--once", action="store_true", help="Process one batch, then exit")
    serve_parser = commands.add_parser("serve", help="Run the read-only stdio MCP server")
    source = serve_parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--db", type=Path)
    source.add_argument("--fixture", action="store_true", help="Use an isolated synthetic inbox")
    commands.add_parser("demo", help="Exercise both tools over stdio with synthetic data")
    args = parser.parse_args()

    try:
        if args.command == "collect":
            _collect(args.db, once=args.once)
        elif args.command == "demo":
            asyncio.run(_demo())
        else:
            from .mcp_server import serve

            if args.fixture:
                with TemporaryDirectory() as directory:
                    inbox = Inbox(Path(directory) / "fixture.sqlite3")
                    seed_fixture(inbox)
                    serve(inbox)
            else:
                serve(Inbox(args.db))
    except (TelegramError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    except sqlite3.Error:
        print(
            "SQLite inbox operation failed. Check the database path and access permissions.", file=sys.stderr
        )
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
