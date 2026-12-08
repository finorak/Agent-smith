import argparse
import asyncio
import json
import os
import socket
import subprocess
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


def get_template_from_input(file_name: str) -> dict[str, Any]:
    if file_name is None:
        return {}
    with open(file_name, mode="r", encoding="utf-8") as f:
        data = json.load(f)
    return data


def build_tool_wrapper(tool_results: list[Tool]) -> dict[str, str]:
    tool_wrapper: dict[str, str] = {}
    for tool in tool_results:
        if isinstance(tool, Tool):
            tool_name: str = tool.name  # type: ignore
        else:
            tool_name = tool
        wrapper: str = f"""
def {tool_name}(**kwargs):
    return send_request("{tool_name}", kwargs)
        """
        tool_wrapper[tool_name] = wrapper
    tool_wrapper["final_answer"] = """\\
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
            conn.sendall((json.dumps(mcp_result) + "\n").encode("utf-8"))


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

    Args:
        server_url (str): where to socket is stored.
        handle_state (Callable): function used to stop or continue tread
        mcp_url (str): the url of the mcp server
        tool_caller (Any): the function used to call the tool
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
                    handle_connection(conn, handle_state, mcp_url, mcp_stdio, tool_caller)
    finally:
        if os.path.exists(HOST_SOCKET_PATH):
            os.remove(HOST_SOCKET_PATH)


def cleanup(process: Any) -> None:
    subprocess.run(
        ["docker", "stop", SANDBOX_CONTAINER], check=False, capture_output=True
    )
    subprocess.run(
        ["docker", "rm", "-f", SANDBOX_CONTAINER], check=False, capture_output=True
    )
    if os.path.exists(HOST_SOCKET_PATH):
        os.remove(HOST_SOCKET_PATH)
    if os.path.exists(DATA_FILE):
        os.remove(DATA_FILE)


def custom_timer(timer: int) -> Callable:
    def wrapper(func: Callable) -> Callable:
        def count_time(*args: Any, **kwargs: Any) -> Any:
            ...
        return count_time
    return wrapper


def reduce_output_token(string: str | Any) -> str:
    string = string[:2000]
    return string
