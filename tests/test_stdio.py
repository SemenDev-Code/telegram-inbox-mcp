import sys
import unittest

from mcp import Client, StdioServerParameters


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_lists_and_searches_synthetic_inbox_over_stdio(self):
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "telegram_inbox_mcp", "serve", "--fixture"],
        )
        async with Client(parameters, read_timeout_seconds=10) as client:
            tools = (await client.list_tools()).tools
            self.assertEqual({tool.name for tool in tools}, {"list_messages", "search_messages"})
            self.assertTrue(all(tool.annotations.read_only_hint for tool in tools))
            listed = await client.call_tool("list_messages", {"limit": 2})
            self.assertFalse(listed.is_error)
            self.assertEqual(
                [row["text"] for row in listed.structured_content["messages"]],
                ["Coffee bean delivery arrived at the test kitchen.", "Board game night moved to Friday."],
            )

            found = await client.call_tool("search_messages", {"query": "  COFFEE  "})
            self.assertFalse(found.is_error)
            self.assertEqual(len(found.structured_content["messages"]), 1)
            self.assertIn("Coffee bean delivery", found.structured_content["messages"][0]["text"])

            for name, arguments in (
                ("list_messages", {"limit": 0}),
                ("list_messages", {"limit": 26}),
                ("list_messages", {"limit": "2"}),
                ("search_messages", {"query": "   "}),
                ("search_messages", {"query": "\x1c"}),
                ("search_messages", {"query": "x" * 161}),
            ):
                with self.subTest(arguments=arguments):
                    self.assertTrue((await client.call_tool(name, arguments)).is_error)
