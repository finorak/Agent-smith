import subprocess

from .models import SandboxError
from .script import code_audit
from .settings import SANDBOX_CONTAINER_RUNTIME_CHECKER
from typing import Any


class SandboxTest:
    """Runtime import checker for code executed inside the sandbox.

    Runs a lightweight, read-only, network-isolated Docker container that
    instruments the user's code (via :func:`code_audit`) so that every
    dynamic import performed at runtime is reported on stderr with a known
    prefix. The collected module names are then returned so the caller can
    validate them against the allowlist.

    Attributes:
        max_memory_mb: Memory limit (in MB) applied to the checker container.
        max_execution_time_seconds: Wall-clock timeout (in seconds) for the
            checker run.
        image: Docker image used to run the checker.
        allowed_dirs: Directories mounted into the checker container.
    """

    def __init__(
            self, max_memory: int,
            max_execution_time_seconds: int,
            image: str,
            allowed_dirs: Any,
    ) -> None:
        """
        Create a :class:`SandboxTest` instance.

        Args:
            max_memory: Memory limit in megabytes for the checker container.
            max_execution_time_seconds: Timeout in seconds for the checker
                subprocess.
            image: Docker image to use for the checker container.
            allowed_dirs: Directories to mount into the checker container.
        """
        self.max_memory_mb: int = max_memory
        self.max_execution_time_seconds: int = max_execution_time_seconds
        self.image: str = image
        self.allowed_dirs = allowed_dirs

    def runtime_code_checker(
            self, code: str, wrappers: dict[str, str]
    ) -> list[str]:
        """
        Detect the modules imported at runtime by the given code.

        The code is instrumented by :func:`code_audit` (which injects MCP tool
        wrappers), then executed in a restricted, read-only Docker container.
        Every module imported during execution is reported on stderr with the
        ``__SANDBOXIMPORT__:`` prefix; the method parses those lines and
        returns the corresponding module names.

        Args:
            code: The user's Python source code to analyze. Must not be empty.
            wrappers: Mapping of tool wrappers injected by ``code_audit``.

        Returns:
            A list of module names imported dynamically by ``code``.

        Raises:
            ValueError: If ``code`` is empty.
            SandboxError: If the checker container hit the memory limit
                (exit code 137), if the extraction failed, or if a subprocess
                error occurred.
            RuntimeError: If the checker run exceeded
                ``max_execution_time_seconds``.
        """
        if not code:
            raise ValueError("Code is empty.")
        cmd: list[str] = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--name",
            SANDBOX_CONTAINER_RUNTIME_CHECKER,
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=64",
            f"--memory={self.max_memory_mb}m",
            f"--memory-swap={self.max_memory_mb}m",
            "--cpus=1",  # this should be enabled but
            "--user=65534:65534",
            "--ipc=private",
        ]
        for allowed_dir in self.allowed_dirs:
            cmd.extend(["-v", allowed_dir])
        cmd.extend([self.image, "python", "-"])
        try:
            task = subprocess.run(
                cmd,
                input=code_audit(code, wrappers),
                capture_output=True,
                text=True,
                check=False,
                timeout=self.max_execution_time_seconds,
            )
            if task.returncode == 137:
                raise SandboxError("Memory limit reached. Can't continue")
            if task.returncode == 124:
                raise SandboxError("Command timed out")
            prefix: str = "__SANDBOXIMPORT__:"
            return [
                module.strip()[len(prefix):]
                for module in task.stderr.split("\n")
                if module.strip().startswith(prefix)
            ]
        except subprocess.TimeoutExpired:
            raise RuntimeError("Couldn't finish task due to time error")
        except subprocess.SubprocessError:
            raise SandboxError("An error occured during imports extraction")
