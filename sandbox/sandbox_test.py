import subprocess

from .models import SandboxError
from .script import code_audit
from .settings import SANDBOX_CONTAINER_RUNTIME_CHECKER


class SandboxTest:
    def __init__(
            self, max_memory: int,
            max_execution_time_seconds: int,
            image: str,
            allowed_dirs,
    ) -> None:
        self.max_memory_mb: int = max_memory
        self.max_execution_time_seconds: int = max_execution_time_seconds
        self.image: str = image
        self.allowed_dirs = allowed_dirs

    def runtime_code_checker(
            self, code: str, wrappers: dict[str, str]
    ) -> list[str]:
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
