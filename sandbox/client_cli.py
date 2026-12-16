import ast
import subprocess
import sys
from typing import Any, TextIO, cast

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def tool_caller(
    mcp_stdio: str | None,
    request: dict[str, Any],
    server_url: str | None = None
) -> Any:
    """Call a tool exposed by an MCP server launched over stdio.

    Spawns the MCP server described by ``mcp_stdio`` (a single string of the
    form ``"<command> <arg1> <arg2> ..."``), opens a client session, and
    invokes the tool identified by ``request['name']`` with the arguments in
    ``request['args']``.

    The tool's textual result (first content block) is parsed with
    :func:`ast.literal_eval` when possible so callers receive native Python
    values; otherwise the raw string is returned. If the server returns no
    usable text content, a generic error string is returned instead.

    Args:
        mcp_stdio: Command line used to start the MCP server over stdio, e.g.
            ``"python -m my_server"``. If ``None``, the function returns
            ``None`` immediately.
        request: The tool invocation request, expected to contain a ``"name"``
            key (tool name) and an ``"args"`` key (arguments mapping).
        server_url: Optional MCP server URL. Currently unused, kept for
            interface compatibility with the HTTP-based caller.

    Returns:
        The parsed tool result when it can be obtained, the raw textual
        result if parsing fails, or ``None`` when ``mcp_stdio`` is ``None``.
    """
    if mcp_stdio is None:
        return
    command, args = mcp_stdio.split(maxsplit=1)
    server_params = StdioServerParameters(
        command=command, args=args.split()
    )
    devnull = cast(TextIO, subprocess.DEVNULL)
    async with stdio_client(
        server_params, errlog=devnull
    ) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool(
            request['name'], arguments=request['args']
        )
        try:
            tool_result = result.content[0].text  # type: ignore
        except Exception:
            tool_result = "Error occured during tool calling"
        try:
            return ast.literal_eval(tool_result)
        except Exception:  # noqa: BLE001
            return tool_result


async def expose_tools(mcp_stdio: str | None) -> Any:
    """List the tools exposed by an MCP server launched over stdio.

    Starts the MCP server described by ``mcp_stdio`` (a single string of the
    form ``"<command> <arg1> <arg2> ..."``), opens a client session, and
    retrieves the list of tools advertised by the server.

    Args:
        mcp_stdio: Command line used to start the MCP server over stdio, e.g.
            ``"python -m my_server"``. If ``None``, the function returns
            ``None`` immediately.

    Returns:
        A list of ``Tool`` objects describing the server's tools, or ``None``
        when ``mcp_stdio`` is ``None``.
    """
    if mcp_stdio is None:
        return
    command, args = mcp_stdio.split(maxsplit=1)
    server_params = StdioServerParameters(
        command=command, args=args.split()
    )
    devnull = cast(TextIO, subprocess.DEVNULL)
    async with stdio_client(  # noqa: SIM117
        server_params, errlog=devnull
    ) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            return tools.tools
