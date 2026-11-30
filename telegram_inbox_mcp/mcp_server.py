from dataclasses import dataclass
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .store import SQLITE_MAX_INT, Inbox, Message

Limit = Annotated[int, Field(strict=True, ge=1, le=25)]
ChatID = Annotated[int, Field(strict=True, ge=-SQLITE_MAX_INT, le=SQLITE_MAX_INT)]
Query = Annotated[str, Field(strict=True, min_length=1, max_length=160)]


@dataclass
class InboxResult:
    messages: list[Message]


def serve(inbox: Inbox) -> None:
    inbox.checkpoint()
    server = MCPServer("telegram-inbox", log_level="WARNING")
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    @server.tool(annotations=read_only)
    def list_messages(limit: Limit = 10, chat_id: ChatID | None = None) -> InboxResult:
        """List stored Telegram messages newest first, optionally restricted to one chat."""
        return InboxResult(inbox.list_messages(limit, chat_id))

    @server.tool(annotations=read_only)
    def search_messages(query: Query, limit: Limit = 10, chat_id: ChatID | None = None) -> InboxResult:
        """Find a literal phrase in stored messages, case-insensitively, newest first."""
        phrase = query.strip()
        if not phrase:
            raise ToolError("Search query must contain non-whitespace characters")
        return InboxResult(inbox.search_messages(phrase, limit, chat_id))

    server.run(transport="stdio")
