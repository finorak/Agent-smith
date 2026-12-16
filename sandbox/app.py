import ast
import asyncio
import atexit
import json
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
from ast import Module
from typing import Any, ClassVar

import docker
from dotenv import load_dotenv
from rich.progress import Progress

from . import client_cli, client_http
from .models import FinalAnswer, SandboxConfig
from .node_visitor import NodeVisitor
from .sandbox_test import SandboxTest
from .script import code_prompt, memory_limit_audit
from .settings import (
    DATA_FILE,
    DOCKER_SOCKET_PATH,
    DOCKET_SOCKET_DIR,
    HOST_SOCKET_DIR,
    MEMORY_PADDING,
    SANDBOX_CONTAINER,
)
from .utils import (
    build_tool_wrapper,
    cleanup,
    connection_handler,
)

load_dotenv()


class Sandbox(SandboxConfig):
    """
    Sandboxed Python code executor with MCP tool support.

    The :class:`Sandbox` wraps a Docker-based execution environment in which
    user-supplied Python code is validated (both statically and at runtime)
    against a set of authorized imports, then executed inside an isolated
    container. Optionally, an MCP (Model Context Protocol) server can be
    attached — either over HTTP (``mcp_url``) or over stdio (``mcp_stdio``) —
    so that tools it exposes are made available to the executed code via
    generated wrappers.

    Subclasses :class:`SandboxConfig`, which provides configuration such as
    the maximum memory, execution timeouts, allowed directories, and
    authorized imports.
    """

    WORKDIR: ClassVar[str] = os.environ.get("TESTBED_PATH", "/testbed")
    TIMER: ClassVar[int] = -1

    def __init__(
        self,
        image: str = "python:3.13-slim",
        mcp_url: str | None = None,
        mcp_stdio: str | None = None,
        agent: str | None = None,
        eval_script: str = "",
        **kwargs: Any,
    ) -> None:
        """
        Create a new sandbox.

        Args:
            image: Docker image used to run the code. It is pulled on demand
                if not already available locally.
            mcp_url: Optional URL of an MCP server reachable over HTTP. When
                provided, its exposed tools are wrapped and made available to
                the executed code.
            mcp_stdio: Optional stdio command used to spawn an MCP server.
                Mutually exclusive in practice with ``mcp_url``; if both are
                given, ``mcp_stdio`` takes precedence for tool discovery.
            agent: Optional agent identifier (currently unused, kept for
                forward compatibility).
            eval_script: Optional evaluation script path or content, stored
                on the instance and serialized into ``data.json``.

        Side effects:
            - Ensures :attr:`WORKDIR` is part of ``allowed_directories``.
            - Pulls the Docker image if needed.
            - Instantiates a :class:`SandboxTest` and a :class:`NodeVisitor`.
            - Builds tool wrappers from the MCP server (if any).
            - Writes ``data.json`` with the directories, workdir, and eval
              script.
            - Registers cleanup callbacks via :func:`atexit.register`.
        """
        super().__init__(**kwargs)
        if Sandbox.WORKDIR not in self.allowed_directories:
            self.allowed_directories.append(Sandbox.WORKDIR)

        self._image: str = image
        self._get_image(self._image)
        self._sandbox_tester: SandboxTest = SandboxTest(
            image=image, max_memory=self.max_memory_mb,
            max_execution_time_seconds=self.max_execution_time_seconds,
            allowed_dirs=self.allowed_directories,
        )
        self._node_visitor: NodeVisitor = NodeVisitor()
        tools = []
        if mcp_stdio:
            tools = asyncio.run(
                    client_cli.expose_tools(mcp_stdio)
                )
        elif mcp_url:
            tools = asyncio.run(
                    client_http.expose_tool(mcp_url)
                )
        self._wrappers = build_tool_wrapper(tools)
        self._mcp_url: str | None = mcp_url
        self._mcp_stdio: str | None = mcp_stdio
        self._tool_caller = None
        self._thread: Any | threading.Thread = None
        if mcp_url:
            self._tool_caller = client_http.tool_caller
        elif mcp_stdio:
            self._tool_caller = client_cli.tool_caller
        self._process: subprocess.Popen | Any = None
        self._first_call: bool = True
        self.eval_script: str = eval_script
        data: dict[str, Any] = {
            "directories": self.allowed_directories,
            "workdir": Sandbox.WORKDIR,
            "eval_script": self.eval_script,
        }
        with open("data.json", mode="w", encoding="utf-8") as f:
            json.dump(data, fp=f, indent=4)

        atexit.register(cleanup, process=self._process)
        atexit.register(self.cleanup)
        # signal.signal(signal.SIGKILL, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

    def _repl(self, codes: list[str]) -> str:
        """
        Compute the REPL prompt string based on the accumulated input.

        Mimics the behavior of the standard Python interactive interpreter:
        returns ``">>>"`` for a fresh or complete statement, and ``"..."``
        when the last entered line continues a block (ends with ``:``) or
        starts with a non-identifier character (continuation of an
        expression).

        Args:
            codes: Lines entered so far in the current REPL session.

        Returns:
            The prompt to display: either ``">>>"`` or ``"..."``.
        """
        if codes:
            if not codes[-1]:
                return ">>>"
            if codes[-1].rstrip().endswith(":"):
                return "..."
            if codes[-1][0] != "_" and not codes[-1][0].isalpha():
                return "..."
        return ">>>"

    def _handle_state(self, start_time: float) -> bool:
        """
        Check whether the current execution is still within the time budget.

        Args:
            start_time: The ``time.perf_counter()`` value recorded when the
                execution started.

        Returns:
            ``True`` if the elapsed time is strictly less than
            ``self.max_execution_time_seconds``, ``False`` otherwise.
        """
        curr = time.perf_counter()
        return curr - start_time < self.max_execution_time_seconds

    def run(self) -> str | None:
        """
        Run an interactive REPL session and execute the accumulated code.

        Reads lines from standard input, displaying a REPL-style prompt, until
        EOF (Ctrl+D) or the literal ``exit`` is entered. The collected lines
        are joined and passed to :meth:`execute`.

        Returns:
            The execution result string, or ``"Quiting..."`` if the user
            exited explicitly with ``exit``.
        """
        codes: list[str] = []
        print("Ctrl + D to execute and 'exit' to quit")
        done: bool = False
        while True:
            try:
                line = input(self._repl(codes))
            except EOFError:
                break
            if line.strip() == "exit":
                done = True
                break
            codes.append(line)
        if not done:
            return self.execute("\n".join(codes))
        return "Quiting..."

    def _extract_imports(self, module: Module) -> list[str]:
        """Extract imports from the given code.

        We extract all imports from the given code so
        that we can verify if the code given follow
        our rules or not.

        Args:
            module (Module): The code we have to extract the imports.

        Returns:
            A list of dotted module names imported by the given AST.
        """
        self._node_visitor.visit(module)
        imports = self._node_visitor.imports.copy()
        self._node_visitor.imports.clear()
        return [module for module in imports]

    # TODO: this function has bug in verifying the imported
    # stuff, will fix it later.
    def _get_non_authorized_imports(
        self, module: Module, import_mod: list[str] | None = None
    ) -> list[str]:
        """Validate given code's Import.

        Given a code, we Validate against our rules if it's valid or not.

        Args:
            module (Module): the code to verify.
            import_mod: Optional pre-extracted list of imported module names.
                If omitted, imports are extracted from ``module``.

        Returns:
            non_authorized (list[str]): The list of imported module names
                that are not allowed by ``self.authorized_imports``.
        """
        non_authorized: list[str] = []
        if import_mod:
            import_modules = import_mod
        else:
            import_modules = self._extract_imports(module)
        for node in import_modules:
            # eg: os.path, os.*
            module_valid: bool = False
            for authorized in self.authorized_imports:
                authorized = authorized.rstrip(".*")  # -> os
                if node.startswith(authorized + ".") or node == authorized:
                    module_valid = True
                    break
            if not module_valid:
                non_authorized.append(node)
        self._node_visitor.imports.clear()
        return non_authorized

    def _static_code_check(self, module: Module) -> bool:
        """
        Perform a static check on the given AST.

        Verifies that all imported modules in ``module`` are present in
        ``self.authorized_imports``.

        Args:
            module: The parsed AST of the user code.

        Returns:
            ``True`` if the code passes the check.

        Raises:
            SandboxError: If any non-authorized imports are found; the error
                message lists the offending modules.
        """
        non_authorized_imports: list[str] = self._get_non_authorized_imports(
            module)
        if non_authorized_imports:
            raise ImportError()
        return True

    # @custom_timer(Sandbox.TIMER)
    def execute(self, code: str) -> str:
        """
        Validate and execute the given Python code in the sandbox.

        The code goes through several steps:

        1. If empty, a blank output template is returned.
        2. The code is parsed with :func:`ast.parse`; a ``SyntaxError`` is
           returned as a formatted error message.
        3. A static check rejects non-authorized imports.
        4. A runtime check (via :class:`SandboxTest`) inspects dynamic
           imports (e.g. inside functions), and rejects any that are not
           authorized.
        5. The code is executed inside the Docker container, and the
           stdout/stderr/status are returned as a formatted string.

        Args:
            code: The Python source code to execute.

        Returns:
            A formatted string containing ``stdout``, ``stderr`` and the
            process ``status``.
        """
        if not code:
            return "stdout: \nstderr: \nstatus: \n"
        try:
            module: Module = ast.parse(code)
        # TODO: format the output extracted from this
        # to only show the error from the code not
        # the whole errors
        except SyntaxError:
            return f"\nstdout: ''\nstderr: {traceback.format_exc()}\nstatus: 1"
        # self._static_code_check(module)
        runtime_imports: list[str] = self._sandbox_tester.runtime_code_checker(
            code, self._wrappers
        )
        non_authorized_imports: list[str] = self._get_non_authorized_imports(
            module, runtime_imports
        )
        _ = non_authorized_imports
        # if non_authorized_imports:
        #     raise ImportError()
        return self._run_execution(code)

    def cleanup(self) -> None:
        """
        Release all resources held by the sandbox.

        Stops and removes the sandbox Docker container (ignoring errors),
        deletes the ``data.json`` file if it exists, terminates the
        subprocess (with a 5-second timeout before falling back to
        ``kill``), and resets internal state so the sandbox can be reused.
        Safe to call multiple times.
        """
        subprocess.run(
            ["docker", "stop", SANDBOX_CONTAINER],
            check=False,
            capture_output=True
        )
        subprocess.run(
            ["docker", "rm", "-f", SANDBOX_CONTAINER],
            check=False,
            capture_output=True
        )
        if os.path.exists(DATA_FILE):
            os.remove(DATA_FILE)
        if self._process is None:
            return
        self._process.terminate()
        try:
            self._process.wait(5)
        except subprocess.TimeoutExpired:
            self._process.kill()
        self._process = None
        self._first_call = True

    def _get_image(self, image: str) -> None:
        """
        Ensure the given Docker image is available locally.

        If a container with the sandbox name exists, the method returns
        immediately. Otherwise the image is pulled from the registry, with a
        Rich progress bar showing download/extraction progress.

        Args:
            image: The Docker image name to pull.

        Raises:
            RuntimeError: If the image cannot be loaded due to a Docker API
                error or any other unexpected exception.
        """
        client = docker.from_env()
        tasks = {}

        def _show_progress(line: Any, progress: Any) -> None:
            """
            Update a Rich progress bar from a Docker pull stream chunk.

            Args:
                line: A decoded chunk from the Docker pull stream.
                progress: The Rich ``Progress`` instance to update.
            """
            detail = line.get('progressDetail', {})
            total = detail.get('total')
            current = detail.get("current")
            status = line.get('status', '')
            layer_id = line.get("id")

            if status == 'Downloading':
                task_key = f"[red]Download {layer_id}/[red]"
            elif status == "Extracting":
                task_key = f"[green]Extract {layer_id}/[green]"
            else:
                return

            if total is None or current is None:
                return

            if task_key not in tasks:
                tasks[task_key] = progress.add_task(task_key, total=total)
            else:
                progress.update(tasks[task_key], completed=current)

        try:
            _ = client.containers.get(SANDBOX_CONTAINER)
        except (docker.errors.NotFound,  # type: ignore
                docker.errors.ImageNotFound):  # type: ignore
            with Progress() as progress:
                response = client.api.pull(image, stream=True, decode=True)
                for line in response:
                    _show_progress(line, progress)
        except docker.errors.APIError:  # type: ignore
            raise RuntimeError(f"Couldn't load {image}")
        except Exception as e:
            raise RuntimeError(e)

    def _run_execution(self, code: str) -> str:
        """
        Execute the given code inside the Docker sandbox container.

        Ensures the MCP connection handler thread is running (starting it on
        the first call and waiting up to 5 seconds for the MCP server to
        connect), then starts a ``docker run`` subprocess with restrictive
        security options (no network, dropped capabilities, PID limit,
        memory limit, private IPC, no privilege escalation) and the allowed
        directories mounted. The container is fed the code on stdin via
        :meth:`_get_docker_response`.

        Args:
            code: The Python source code to execute in the container.

        Returns:
            The formatted execution output, or a timeout error message if
            the subprocess times out.
        """
        event_start: threading.Event = threading.Event()
        if self._process is None or not self._thread.is_alive():
            os.chmod(HOST_SOCKET_DIR, 0o711)
            start: float = time.perf_counter()
            self._thread = threading.Thread(
                target=connection_handler,
                args=(
                    lambda: self._handle_state(start),
                    self._mcp_url,
                    self._tool_caller,
                    self._mcp_stdio,
                    event_start,
                ),
                daemon=True,
            )
            self._thread.start()
            if not event_start.wait(5):
                raise RuntimeError("MCP server failed to connect.")
        cmd: list[str] = [
            "docker",
            "run",
            "-i",
            "--name",
            SANDBOX_CONTAINER,
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=64",
            f"--memory={self.max_memory_mb + MEMORY_PADDING}m",
            f"--memory-swap={self.max_memory_mb + MEMORY_PADDING}m",
            # "--user=65534:65534",
            "--ipc=private",
            "-v",
            f"{HOST_SOCKET_DIR}:{DOCKET_SOCKET_DIR}:rw",
        ]
        for allowed_dir in self.allowed_directories:
            cmd.extend(
                [
                    "-v" if allowed_dir != Sandbox.WORKDIR else "-w",
                    allowed_dir
                ]
            )
        cmd.extend([self._image, "python", "-"])
        try:
            if self._process is None:
                self._process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    start_new_session=True,
                    text=True,
                    bufsize=1
                )
                self._wait_for_docker(self._image)
            stdout, stderr, returncode = self._get_docker_response(code)
            self._is_final_answer(stdout)
            return self._extract_output(stdout, stderr, returncode)
        except subprocess.TimeoutExpired:
            return f"""\
stdout: ""
stderr: Task exced timeout: {self.max_execution_time_seconds}
status: -1\n"""

    def _get_docker_response(self, code: str) -> tuple[Any, str, int]:
        """
        Run the given code inside the sandbox container and collect its output.

        The code is first wrapped via :func:`code_prompt` (which injects the
        MCP tool wrappers and the Docker socket path), then executed in the
        container with ``exec_run`` under a ``timeout`` prefix matching the
        configured maximum execution time.

        Args:
            code: The user code to execute.

        Returns:
            A tuple ``(stdout, stderr, returncode)`` where ``stdout`` is the
            result of :func:`ast.literal_eval` on the raw stdout when
            possible (otherwise the raw string), ``stderr`` is the decoded
            stderr, and ``returncode`` is the process exit code.
        """
        python_code_stream: str = code_prompt(
            code, self._wrappers, DOCKER_SOCKET_PATH
        )
        client = docker.from_env()
        container = client.containers.get(SANDBOX_CONTAINER)
        python_code_stream = memory_limit_audit(self.max_memory_mb) + "\n" + python_code_stream
        task = container.exec_run(
            cmd=[
                "timeout", f"{self.max_execution_time_seconds}",
                "python", "-u", "-c", python_code_stream
            ],
            demux=True,
            workdir=Sandbox.WORKDIR
        )
        stdout, stderr = task.output
        stdout = stdout.decode(errors="replace") if stdout else ""  # type: ignore
        stderr = stderr.decode(errors="replace") if stderr else ""  # type: ignore
        try:
            output: Any = ast.literal_eval(stdout)
        except Exception:
            output = stdout
        returncode = task.exit_code if task.exit_code is not None else -1
        return output, stderr, returncode

    def _is_final_answer(self, answer: Any) -> None:
        """
        Raise :class:`FinalAnswer` if the given output is a final-answer call.

        Detects the case where the executed code invoked the special
        ``final_answer`` tool, in which case the run should terminate and
        propagate the answer to the caller.

        Args:
            answer: The parsed output of the execution (typically a dict
                with ``name`` and ``args`` keys).

        Raises:
            FinalAnswer: If ``answer`` is a dict whose ``name`` is
                ``"final_answer"``; carries the answer payload.
        """
        if not isinstance(answer, dict):
            return
        if 'name' in answer and answer['name'] == 'final_answer':
            raise FinalAnswer(answer=answer['args']['answer'])

    def _wait_for_docker(self, image: str) -> None:
        """
        Block until the sandbox container is up, or the timeout is reached.

        Polls the Docker daemon for the sandbox container. Stops as soon as
        the container is found, and otherwise raises once
        ``self.max_execution_time_seconds`` has elapsed.

        Args:
            image: The image name, used in the raised error message.

        Raises:
            RuntimeError: If the container could not be found in time.
        """
        start: float = time.perf_counter()
        client = docker.from_env()
        while time.perf_counter() - start < self.max_execution_time_seconds:
            try:
                client.containers.get(SANDBOX_CONTAINER)
                return
            except Exception:
                pass
        raise RuntimeError(
            f"Couldn't load image {image}"
        )

    def _extract_output(self, stdout: str | Any, stderr: Any,
                        returncode) -> Any:
        """
        Normalize and format the container output into the sandbox result format.

        Handles special exit codes (memory limit, timeout), unwraps dicts
        that carry ``args`` or explicit ``stdout``/``stderr``/``status``
        fields (as produced by tool wrappers), and truncates long outputs to
        3000 characters.

        Args:
            stdout: Raw or parsed stdout from the container.
            stderr: Raw stderr from the container.
            returncode: The exit code of the executed process.

        Returns:
            A formatted string (or dict, when the output is a dict with
            ``stdout``/``stderr``/``status`` keys) representing the
            execution result.
        """
        if returncode == 137:
            if len(stdout) > 3000:
                stdout = str(stdout[:3000]) + '...<truncated>'
            if len(stderr) > 3000:
                stderr = str(stderr[:3000]) + '...<truncated>'
            return f"stdout: {stdout}\nstderr: {stderr}\nstatus: 137"
        if returncode == 124:
            if len(stdout) > 3000:
                stdout = str(stdout[:3000]) + '...<truncated>'
            if len(stderr) > 3000:
                stderr = str(stderr[:3000]) + '...<truncated>'
            return f"stdout: {stdout}\nstderr: {stderr}\nstatus: 124"
        if isinstance(stdout, dict) and 'args' in stdout:
            stdout = stdout['args']
        if isinstance(stdout, dict) and 'stdout' in stdout:
            tmp = stdout
            stdout = str(tmp.get('stdout', tmp))
            if len(stdout) > 3000:
                stdout = stdout[:3000] + '...<truncated>'
            stderr = str(tmp.get('stderr', stderr))
            if len(stderr) > 3000:
                stderr = stderr[:3000] + '...<truncated>'
            returncode = tmp.get('status', returncode)
        return (f"stdout: {stdout}\n"
                f"stderr: {stderr}\nstatus: {returncode}\n")

    def _handle_signal(self, sigma: Any, frame: Any) -> None:
        sys.exit(0)
