import ast
import asyncio
import atexit
import json
import os
import subprocess
import threading
import time
import traceback
from ast import Module
from typing import Any, ClassVar

import docker
from dotenv import load_dotenv
from rich.progress import Progress

from . import client_cli, client_http
from .models import FinalAnswer, SandboxConfig, SandboxError
from .node_visitor import NodeVisitor
from .sandbox_test import SandboxTest
from .script import code_prompt
from .settings import (
    DATA_FILE,
    DOCKER_SOCKET_PATH,
    DOCKET_SOCKET_DIR,
    HOST_SOCKET_DIR,
    SANDBOX_CONTAINER,
)
from .utils import (
    build_tool_wrapper,
    cleanup,
    connection_handler,
)

load_dotenv()


class Sandbox(SandboxConfig):
    """Sandbox class."""

    WORKDIR: ClassVar[str] = os.environ.get("TEST_BED", "/testbed")
    TIMER: ClassVar[int] = -1

    def __init__(
        self,
        image: str = "python:3.13-slim",
        mcp_url: str | None = None,
        mcp_stdio: str | None = None,
        agent: str | None = None,
        eval_script: str = "",
    ) -> None:
        super().__init__()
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
        tools = None
        if mcp_stdio:
            tools = asyncio.run(
                    client_cli.expose_tools(mcp_stdio)
                )
        elif mcp_url:
            tools = asyncio.run(
                    client_http.expose_tool(mcp_url)
                )
        if tools:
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

    def _repl(self, codes: list[str]) -> str:
        if codes:
            if not codes[-1]:
                return ">>>"
            if codes[-1].rstrip().endswith(":"):
                return "..."
            if codes[-1][0] != "_" and not codes[-1][0].isalpha():
                return "..."
        return ">>>"

    def _handle_state(self, start_time: float) -> bool:
        curr = time.perf_counter()
        return curr - start_time < self.max_execution_time_seconds

    def run(self) -> str | None:
        codes: list[str] = []
        print("Ctrl+D or exit to execute...")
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
            code (Module): the code to verify.
        Returns:
            imports: (tuplle[bool, list[str]): A tuple where the \
first value tell us if it's valid or not, the second the non authorized \
imporsts.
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
        non_authorized_imports: list[str] = self._get_non_authorized_imports(
            module)
        if non_authorized_imports:
            raise SandboxError(
                f"Use of non authorized imports: {non_authorized_imports}"
            )
        return True

    # @custom_timer(Sandbox.TIMER)
    def execute(self, code: str) -> str:
        if not code:
            return "stdout: \nstderr: \nstatus: \n"
        try:
            module: Module = ast.parse(code)
        # TODO: format the output extracted from this
        # to only show the error from the code not
        # the whole errors
        except SyntaxError:
            return f"\nstdout: ''\nstderr: {traceback.format_exc()}\nstatus: 1"
        print("Executing...")
        try:
            self._static_code_check(module)
        except SandboxError as e:
            return (
                f"stdout: \nstderr: {e.error}.\nstatus: 1\n"
            )
        runtime_imports: list[str] = self._sandbox_tester.runtime_code_checker(
            code, self._wrappers
        )
        non_authorized_imports: list[str] = self._get_non_authorized_imports(
            module, runtime_imports
        )
        if non_authorized_imports:
            return (
                f"stdout: \nstderr: Use of non authorized imports: {non_authorized_imports}.\nstatus: 1\n"
            )
        return self._run_execution(code)

    def cleanup(self) -> None:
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

        def _show_progress(line: Any, progress: Any) -> None:
            nonlocal tasks
            if line['status'] == 'Downloading':
                id = f'[red][Download {line["id"]}'
            elif  line['status'] == 'Extracting':
                id = f'[green][Extract {line["id"]}'
            else:
                return
            if id not in tasks:
                tasks[id] = progress.add_task(f"{id}", total=line['progressDetail']['total'])
            else:
                progress.update(tasks[id], completed=line['progressDetail']['current'])

        client = docker.from_env()
        tasks = {}
        try:
            _ = client.containers.get(SANDBOX_CONTAINER)
        except (docker.errors.NotFound, docker.errors.ImageNotFound):  # type: ignore
            response = client.api.pull(image, stream=True, decode=True)
            with Progress() as progress:
                for line in response:
                    _show_progress(line, progress)
        except docker.errors.APIError:  # type: ignore
            raise RuntimeError(f"Couldn't load {image}")
        except Exception as e:
            raise RuntimeError(e)

    def _run_execution(self, code: str) -> str:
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
            f"--memory={self.max_memory_mb}m",
            f"--memory-swap={self.max_memory_mb}m",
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
        python_code_stream: str = code_prompt(
            code, self._wrappers, DOCKER_SOCKET_PATH
        )
        client = docker.from_env()
        container = client.containers.get(SANDBOX_CONTAINER)
        task = container.exec_run(
            cmd=[
                "timeout", f"{self.max_execution_time_seconds}",
                "python", "-c", python_code_stream
            ],
            demux=True,
            workdir=Sandbox.WORKDIR
        )
        stdout, stderr = task.output
        stdout = stdout.decode() if stdout else ""  # type: ignore
        stderr = stderr.decode() if stderr else ""  # type: ignore
        try:
            output: Any = ast.literal_eval(stdout)
        except Exception:
            output = stdout
        returncode = task.exit_code if task.exit_code is not None else -1
        return output, stderr, returncode

    def _is_final_answer(self, answer: Any) -> None:
        if not isinstance(answer, dict):
            return
        if 'name' in answer and answer['name'] == 'final_answer':
            raise FinalAnswer(answer=answer['args']['answer'])

    def _wait_for_docker(self, image: str) -> None:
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

    def _extract_output(self, stdout: Any, stderr: Any, returncode) -> Any:
        if returncode == 137:
            return "stdout: \nstderr: Memory limit reached.\nstatus: 137"
        if returncode == 124:
            return "stdout: \nstderr: Timed out.\nstatus: 124"
        if isinstance(stdout, dict) and 'args' in stdout:
            stdout = stdout['args']
        if isinstance(stdout, dict) and 'stdout' in stdout:
            tmp = stdout
            stdout = tmp['stdout']
            stderr = tmp['stderr']
            returncode = tmp['status']
        return f"stdout: {str(stdout)[:3000]}\nstderr: {str(stderr)[:3000]}\nstatus: {returncode}\n"
