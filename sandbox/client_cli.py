import ast
import subprocess
from typing import Any, TextIO, cast

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def tool_caller(
    mcp_stdio: str | None,
    request: dict[str, Any],
    server_url: str | None = None
) -> Any:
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
        tool_result = result.content[0].text  # type: ignore
        try:
            return ast.literal_eval(tool_result)
        except Exception:  # noqa: BLE001
            return tool_result


async def expose_tools(mcp_stdio: str | None) -> Any:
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
