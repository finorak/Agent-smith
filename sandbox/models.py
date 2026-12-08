from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SandboxConfig(BaseModel):
    """Sandbox configuration for student solutions.
    Uses allowlist approach: only imports in authorized_imports are allowed.
    Everything else is blocked by default.
    """

    model_config = ConfigDict(extra="allow")

    authorized_imports: list[str] = Field(
        default_factory=lambda: [
            "math",
            "math.*",
            "collections",
            "collections.*",
            "itertools",
            "re",
            "json",
            "typing",
            "typing.*",
            "functools",
            "operator",
            "heapq",
            "bisect",
            "copy",
            "string",
            "random",
            "datetime",
            "datetime.*",
            "array",
            "cmath",
        ]
    )
    allowed_directories: list[str] = Field(
        default_factory=lambda: ["/testbed", "/tmp/agent"]
    )
    max_execution_time_seconds: int = 30
    max_memory_mb: int = 512


class SandboxError(Exception):
    def __init__(self, error: Any) -> None:
        self.error = error


class FinalAnswer(Exception):
    def __init__(self, answer: str) -> None:
        self.answer = answer


class PathNotAllowed(Exception):
    def __init__(self, *args: object) -> None:
        super().__init__(*args)


class ToolError(Exception):
    def __init__(self, *args: object) -> None:
        super().__init__(*args)


class CodeEmpty(Exception):
    def __init__(self, *args: object) -> None:
        super().__init__(*args)
