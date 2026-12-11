from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SandboxConfig(BaseModel):
    """Configuration model for the sandboxed execution environment.

    Uses an allowlist approach: only imports listed in
    :attr:`authorized_imports` are permitted; everything else is rejected by
    default. Extra fields are allowed via :class:`pydantic.ConfigDict` so
    subclasses (such as ``Sandbox``) can attach additional state.

    Attributes:
        authorized_imports: List of authorized module names. Entries may be
            plain module names (e.g. ``"math"``) or wildcard forms
            (e.g. ``"math.*"``) which authorize the module and its submodules.
        allowed_directories: List of host directories mounted into (and
            accessible from) the sandbox container.
        max_execution_time_seconds: Maximum wall-clock time, in seconds,
            allowed for a single execution.
        max_memory_mb: Maximum memory, in megabytes, allocated to the sandbox
            container.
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
    """Error raised when a sandbox rule is violated (e.g. an unauthorized
    import is detected).

    Attributes:
        error: The underlying error payload or message describing the
            violation.
    """

    def __init__(self, error: Any) -> None:
        self.error = error


class FinalAnswer(Exception):
    """Control-flow exception raised when the executed code produces a final
    answer.

    It carries the answer payload so the caller can terminate execution and
    propagate the result.

    Attributes:
        answer: The final answer produced by the sandboxed code.
    """

    def __init__(self, answer: str) -> None:
        self.answer = answer


class PathNotAllowed(Exception):
    """Error raised when access to a path outside the allowed directories is
    attempted."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args)


class ToolError(Exception):
    """Error raised when an MCP tool invocation fails."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args)


class CodeEmpty(Exception):
    """Error raised when the code to execute is empty."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args)
