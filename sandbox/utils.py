import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
from collections.abc import Callable

# from functools import wraps
from typing import Any

from mcp import Tool

from .settings import DATA_FILE, HOST_SOCKET_PATH, SANDBOX_CONTAINER


def parse_argument() -> argparse.Namespace:
    """Parse argument given at runtime.

    Given a consecutive argument, we parse it
    so that we can use it to configure our settings.

    The parser defines a mutually exclusive group for the MCP transport
    options (``--mcp-stdio`` and ``--mcp-server``), plus an optional
    positional ``template`` argument.

    Returns:
        arguments (Namespace): the arguments we parsed.
    """
    parser = argparse.ArgumentParser(
        description="How do you want to run the sandbox.",
    )

    group = parser.add_mutually_exclusive_group()
    group.add_argument("--mcp-stdio", default=None, type=str)
    group.add_argument("--mcp-server", default=None, type=str)

    parser.add_argument("template", nargs="?")
    return parser.parse_args()


def get_template_from_input(file_name: str) -> Any:
    """
    Load a JSON template file and return its parsed content.

    Args:
        file_name: Path to a JSON file. If ``None``, an empty dict is
            returned without touching the filesystem.

    Returns:
        The parsed JSON content (usually a dict), or an empty dict when
        ``file_name`` is ``None``.
    """
    if file_name is None:
        return {}
    with open(file_name, mode="r", encoding="utf-8") as f:
        data = json.load(f)
    return data


def build_tool_wrapper(tool_results: list[Tool]) -> dict[str, str]:
    """
    Generate Python wrapper functions for MCP tools.

    For each tool in ``tool_results``, a small function is generated that
    forwards its keyword arguments to ``send_request`` using the tool's name.
    A special ``final_answer`` wrapper is always added so executed code can
    signal a final answer and terminate the run.

    Args:
        tool_results: List of :class:`mcp.Tool` objects (or plain strings
            used as tool names).

    Returns:
        A mapping from tool name to the source code of its wrapper function.
    """
    tool_wrapper: dict[str, str] = {}
    for tool in tool_results:
        if isinstance(tool, Tool):
            tool_name: str = tool.name
        else:
            tool_name = tool
        wrapper: str = f"""
def {tool_name}(**kwargs):
    return send_request("{tool_name}", kwargs)
        """
        tool_wrapper[tool_name] = wrapper
    tool_wrapper["final_answer"] = """
def final_answer(answer):
    return send_request("final_answer", {"answer": answer})
    """
    return tool_wrapper


def handle_connection(
    conn: socket.socket,
    handle_state: Callable,
    mcp_url: str,
    mcp_stdio: str,
    tool_caller: Any,
) -> None:
    """
    Serve a single client connection on the IPC Unix socket.

    Reads newline-delimited JSON requests from ``conn``, dispatches each one
    to the appropriate MCP tool caller (stdio-based if ``mcp_stdio`` is set,
    HTTP-based otherwise), and writes back the JSON-encoded result followed
    by a newline. The function returns when the client closes the
    connection.

    Args:
        conn: The accepted client socket.
        handle_state: Callback used to determine whether processing should
            continue. Passed through to the caller context.
        mcp_url: URL of the HTTP MCP server, if any.
        mcp_stdio: Command line of the stdio MCP server, if any.
        tool_caller: The tool-calling coroutine function (either the stdio or
            HTTP variant).
    """
    with conn.makefile("r", encoding="utf-8") as reader:
        for line in reader:
            request = json.loads(line.strip())
            if mcp_stdio:
                mcp_result = asyncio.run(
                    tool_caller(
                        mcp_stdio=mcp_stdio,
                        server_url=mcp_url,
                        request=request
                    )
                )
            else:
                mcp_result = asyncio.run(
                    tool_caller(
                        server_url=mcp_url,
                        request=request
                    )
                )
            try:
                conn.sendall((json.dumps(mcp_result) + "\n").encode("utf-8"))
            except Exception as e:
                print(e, file=sys.stderr)


def connection_handler(
    handle_state: Callable,
    mcp_url: str,
    tool_caller: Any,
    mcp_stdio: str,
    event_start: threading.Event,
) -> None:
    """Handle connection between client and server over mcp.

    This will be lanched in a separate thread so that we can communicate \
with the mcp server as the docker call for an mcp tool

    The handler removes any stale socket file, binds a new Unix domain socket
    at ``HOST_SOCKET_PATH``, listens for a single client at a time, and
    serves each accepted connection via :func:`handle_connection`. The
    ``event_start`` event is set once the socket is ready to accept
    connections, so the caller knows when it is safe to proceed. The socket
    file is removed in all cases on exit.

    Args:
        handle_state: Callback used to determine whether processing should
            continue.
        mcp_url: URL of the HTTP MCP server, if any.
        tool_caller: The tool-calling coroutine function.
        mcp_stdio: Command line of the stdio MCP server, if any.
        event_start: Event set once the socket is bound and listening.
    """
    # this ensure  that the socket conection we establish
    # is a fresh new one
    if os.path.exists(HOST_SOCKET_PATH):
        os.remove(HOST_SOCKET_PATH)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            # server.settimeout(5)
            server.bind(HOST_SOCKET_PATH)
            os.chmod(HOST_SOCKET_PATH, 0o666)
            server.listen(1)
            event_start.set()
            while True:
                try:
                    conn, _addr = server.accept()
                except socket.timeout:
                    continue
                with conn:
                    handle_connection(
                        conn, handle_state, mcp_url, mcp_stdio, tool_caller)
    finally:
        if os.path.exists(HOST_SOCKET_PATH):
            os.remove(HOST_SOCKET_PATH)


def cleanup(process: Any) -> None:
    """
    Best-effort cleanup of sandbox resources.

    Stops and force-removes the sandbox Docker container (ignoring errors),
    then deletes the IPC socket file and the ``data.json`` file if they
    exist. The ``process`` argument is accepted for signature compatibility
    with :func:`atexit.register` callers but is otherwise unused.

    Args:
        process: The sandbox subprocess, if any (currently unused).
    """
    subprocess.run(
        ["docker", "stop", SANDBOX_CONTAINER], check=False, capture_output=True
    )
    subprocess.run(
        ["docker", "rm", "-f", SANDBOX_CONTAINER], check=False,
        capture_output=True
    )
    if os.path.exists(HOST_SOCKET_PATH):
        os.remove(HOST_SOCKET_PATH)
    if os.path.exists(DATA_FILE):
        os.remove(DATA_FILE)


def custom_timer(timer: int) -> Callable:
    """
    Decorator factory intended to time the wrapped function.

    Note:
        This is currently a stub: the returned decorator replaces the
        wrapped function with ``count_time``, which does nothing (it returns
        ``None``) and does not call ``func``. ``timer`` is unused.

    Args:
        timer: The timing value, in seconds (currently unused).

    Returns:
        A decorator that wraps a callable into ``count_time``.
    """
    def wrapper(func: Callable) -> Callable:
        def count_time(*args: Any, **kwargs: Any) -> Any:
            ...
        return count_time
    return wrapper


def reduce_output_token(string: str | Any) -> str:
    """
    Truncate a string (or stringifiable value) to at most 2000 characters.

    Args:
        string: The value to truncate. Non-string values are sliced as-is
            after the function's own slicing, relying on the caller to pass
            a string-like object.

    Returns:
        The first 2000 characters of ``string``.
    """
    string = string[:2000]
    return string
