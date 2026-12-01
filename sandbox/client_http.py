import ast
from typing import Any

from mcp import Client


async def tool_caller(
    server_url: str,
    request: dict[str, Any],
) -> Any:
    async with Client(server_url) as client:
        result = await client.call_tool(
            request["name"], arguments=request["args"]
        )
        tool_result: str = result.content[0].text  # type: ignore
        try:
            return ast.literal_eval(tool_result)
        except Exception:
            return tool_result


async def expose_tool(server_url: str) -> Any:
    async with Client(server_url) as client:
        tools_result = await client.list_tools()
        tools = tools_result.tools
        return tools
