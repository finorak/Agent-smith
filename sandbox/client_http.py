import ast
from typing import Any

from mcp import Client


async def tool_caller(
    server_url: str,
    request: dict[str, Any],
) -> Any:
    """Call a tool exposed by an MCP server reachable over HTTP.

    Opens a client session against the MCP server at ``server_url`` and
    invokes the tool identified by ``request["name"]`` with the arguments in
    ``request["args"]``.

    The tool's textual result (first content block) is parsed with
    :func:`ast.literal_eval` when possible so callers receive native Python
    values; otherwise the raw string is returned. If the server returns no
    usable text content, a generic error string is returned instead.

    Args:
        server_url: URL of the MCP server to contact.
        request: The tool invocation request, expected to contain a
            ``"name"`` key (tool name) and an ``"args"`` key (arguments
            mapping).

    Returns:
        The parsed tool result when it can be obtained, the raw textual
        result if parsing fails, or an error string when the server returned
        no usable content.
    """
    async with Client(server_url) as client:
        result = await client.call_tool(
            request["name"], arguments=request["args"]
        )
        try:
            tool_result: str = result.content[0].text  # type: ignore
        except Exception:
            tool_result = "Error occured during tool calling."
        try:
            return ast.literal_eval(tool_result)
        except Exception:
            return tool_result


async def expose_tool(server_url: str) -> Any:
    """List the tools exposed by an MCP server reachable over HTTP.

    Opens a client session against the MCP server at ``server_url`` and
    retrieves the list of tools it advertises.

    Args:
        server_url: URL of the MCP server to contact.

    Returns:
        A list of ``Tool`` objects describing the server's tools.
    """
    async with Client(server_url) as client:
        tools_result = await client.list_tools()
        tools = tools_result.tools
        return tools
