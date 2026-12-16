def code_prompt(code: str, wrappers: dict[str, str], ipc_path: str) -> str:
    """Bootstrap code to run inside docker.

    Builds the full Python source that is executed inside the sandbox
    container. The generated program:

    - Restricts the available builtins to a safe allowlist
      (``safe_builtins``), including type constructors, common builtins,
      a few exception types, and ``__import__``.
    - Defines ``send_request``, which forwards tool invocations to the host
      over a Unix domain socket located at ``ipc_path`` and returns the host's
      response (parsed with :func:`ast.literal_eval` when possible). Calls to
      the special ``final_answer`` tool short-circuit by printing the request
      and exiting.
    - Injects the given ``wrappers`` (MCP tool wrapper functions) into the
      execution namespace via ``exec``.
    - Injects and executes the user-supplied ``code`` in the same namespace.

    Args:
        code: The user's Python source code to execute.
        wrappers: Mapping of tool wrapper names to their source code. The
            wrapper sources are concatenated and executed in the namespace so
            the user code can call the corresponding tools.
        ipc_path: Filesystem path of the Unix domain socket used to
            communicate with the host.

    Returns:
        The complete bootstrap source code as a string, ready to be passed to
        the container's Python interpreter.
    """
    code_stream: str = """
import ast
import json
import builtins
from typing import Any
import os
import socket as _socket
import sys

socket_path: str = __IPC_PATH__

def send_request(tool_name: str, kwargs) -> Any:
    # logic to send request to host goes here
    request: dict[str, Any] = {
        "name": tool_name,
        "args": kwargs,
        'response': None
    }
    # Quiting because we already found all the value we need.
    if request['name'] == 'final_answer':
        print(request)
        sys.exit(0)
    with _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM) as client:
        client.connect(socket_path)

        encoded_data: str = json.dumps(request) + "\\n"

        client.sendall(encoded_data.encode("utf-8"))
        chunks: list[Any] = []
        while True:
            chunk = client.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
            if b'\\n' in chunk:
                break
    response = b"".join(chunks)
    response_value: Any = response.decode("utf-8").strip()
    try:
        filtered_data = json.loads(response.decode())
    except Exception:
        filtered_data = response.decode()
    response_value: Any = filtered_data
    try:
        return ast.literal_eval(response_value['response'])
    except Exception:
        return response_value

safe_builtins: dict[str, Any] = {
    # test start
    "bytearray": builtins.bytearray,
    # test end
    # imports
    "__import__": builtins.__import__,

    # Variable Tyes
    "bool": builtins.bool,
    "bytearray": builtins.bytearray,
    "bytes": builtins.bytes,
    "complex": builtins.complex,
    "dict": builtins.dict,
    "float": builtins.float,
    "frozenset": builtins.frozenset,
    "int": builtins.int,
    "list": builtins.list,
    "object": builtins.object,
    "set": builtins.set,
    "slice": builtins.slice,
    "str": builtins.str,
    "tuple": builtins.tuple,

    # Mathematic logigs
    "abs": builtins.abs,
    "all": builtins.all,
    "any": builtins.any,
    "bin": builtins.bin,
    "divmod": builtins.divmod,
    "hex": builtins.hex,
    "max": builtins.max,
    "min": builtins.min,
    "oct": builtins.oct,
    "pow": builtins.pow,
    "round": builtins.round,
    "sum": builtins.sum,

    # ITeration
    "enumerate": builtins.enumerate,
    "filter": builtins.filter,
    "iter": builtins.iter,
    "len": builtins.len,
    "map": builtins.map,
    "next": builtins.next,
    "range": builtins.range,
    "reversed": builtins.reversed,
    "sorted": builtins.sorted,
    "zip": builtins.zip,

    # REpresentation utilities
    "ascii": builtins.ascii,
    "chr": builtins.chr,
    "format": builtins.format,
    "ord": builtins.ord,

    # Type checking
    "print": builtins.print,
    "isinstance": builtins.isinstance,
    "issubclass": builtins.issubclass,
    "hash": builtins.hash,
    "id": builtins.id,

    # Error handling
    "Exception": builtins.Exception,
    "ValueError": builtins.ValueError,
    "TypeError": builtins.TypeError,
    "IndexError": builtins.IndexError,
    "KeyError": builtins.KeyError,
    "ZeroDivisionError": builtins.ZeroDivisionError,
    "StopIteration": builtins.StopIteration,
    "MemoryError": builtins.MemoryError,
}

namespace: dict[str, Any] = {"__builtins__": safe_builtins}

namespace["send_request"] = send_request
# tool redefinition start
exec(__WRAPPERS__, namespace)

# tool redefinition end

exec(__PLACEHOLDER__, namespace)
"""
    code_wrappers: str = "\n".join(wrappers.values())
    code_stream = code_stream.replace("__IPC_PATH__", repr(ipc_path))
    code_stream = code_stream.replace("__WRAPPERS__", repr(code_wrappers))
    code_stream = code_stream.replace("__PLACEHOLDER__", repr(code))
    return code_stream


def code_audit(code: str, wrappers: dict[str, str]) -> str:
    """
    Build an instrumented version of ``code`` that logs runtime imports.

    Wraps the user code with a custom ``__import__`` hook that prints a line
    of the form ``__SANDBOXIMPORT__:<module>`` to stderr for every module
    imported from the user's file (identified by the ``<user_code>``
    filename). This output is later parsed by
    :meth:`SandboxTest.runtime_code_checker` to enforce the import allowlist.

    Note:
        The current implementation does not actually use the ``wrappers``
        argument; it is kept for signature compatibility with
        :func:`code_prompt`.

    Args:
        code: The user's Python source code to instrument.
        wrappers: Mapping of tool wrapper names to their source code.
            Currently unused, accepted for interface consistency.

    Returns:
        A Python source string that, when executed, sets up the import
        logger and runs ``code``.
    """
    code_stream = """
import builtins as _builtins
import sys as _sys
import socket as _socket

socket_dir: str = "/ipc/app.sock"

def _setup_import_logger():
    seen = set()
    orig_import = _builtins.__import__

    def _custom_import(name, globals=None, locals=None, fromlist=(), level=0):
        frame = _sys._getframe(1)

        if frame.f_code.co_filename == "<user_code>":
            if name not in seen:
                seen.add(name)
                print(
                    f"\\n__SANDBOXIMPORT__:{name}\\n",
                    file=_sys.stderr, flush=True
                )

        return orig_import(name, globals, locals, fromlist, level)

    _builtins.__import__ = _custom_import

_setup_import_logger()

exec(USER_CODE, "<user_code>", "exec")
"""

    return code_stream.replace("USER_CODE", repr(code))

def memory_limit_audit(max_memory: int) -> str:
    """
    Generate a Python script that enforces a memory limit on the process.

    The generated script uses the `resource` module to set the process's
    RLIMIT_AS (virtual address space) soft and hard limits to the specified
    memory allowance.

    Args:
        max_memory: Maximum allowed virtual memory in megabytes.

    Returns:
        A Python script as a string that applies the configured memory limit.

    Note:
        RLIMIT_AS limits virtual address space, not necessarily physical
        memory usage. This mechanism is platform-dependent and is primarily
        supported on Unix-like operating systems.
    """

    script: str = """
import resource
mem_bytes = int("__PLACEHOLDER__") * 1024 * 1024

resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    """
    return script.replace("__PLACEHOLDER__", str(max_memory))
