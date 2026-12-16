# TODO: Add protection for the workdir so that
# it doesn't work outside '/workdir' for another
# layer of protection

import ast
import base64
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

import docker
from docker.models.containers import Container
from fastmcp import FastMCP

from sandbox.models import PathNotAllowed, ToolError
from sandbox.settings import DATA_FILE, SANDBOX_CONTAINER
from swebench_utils import ReferenceFinder

mcp = FastMCP("Swebench tools")


def _get_container() -> Container:
    """
    Retrieve the running sandbox Docker container.

    Connects to the local Docker daemon and looks up the container identified
    by :data:`SANDBOX_CONTAINER`.

    Returns:
        The :class:`docker.models.containers.Container` instance for the
        sandbox container.

    Raises:
        docker.errors.NotFound: If the sandbox container does not exist.
        docker.errors.DockerException: If the Docker daemon cannot be reached.
    """
    client = docker.from_env()
    container = client.containers.get(SANDBOX_CONTAINER)
    return container


def _get_workdir() -> str:
    """
    Return the configured working directory of the sandbox.

    Reads ``data.json`` (written by the sandbox at startup) and returns its
    ``workdir`` field, falling back to ``"/testbed"`` if the file is missing,
    unreadable, or does not contain the field.

    Returns:
        The sandbox workdir path as a string.
    """
    try:
        with open(DATA_FILE, mode="r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("workdir", "/testbed")
    except Exception:
        return "/testbed"


def _path_is_allowed(path: str) -> Any:
    """Verify if the given is allowed.

    Given a path, we verify if it is allowed or not
    by running the script bellow in the container
    to specify if it's a child of the allowed path.

    The check is performed by executing a small Python script inside the
    sandbox container, which resolves both the candidate path and each
    configured allowed directory, and tests containment via
    :meth:`pathlib.Path.is_relative_to`. The candidate is considered allowed
    if it is relative to at least one of the directories listed in
    ``data.json`` under ``directories``.

    Args:
        path: The path to validate (absolute or relative to the base
            directory being checked).

    Returns:
        ``True`` if the path is within one of the allowed directories,
        ``False`` if it is not, or a descriptive error string if an
        unexpected exception occurred.
    """
    python_code_stream: str = """
from pathlib import Path
import sys


def main() -> None:
    try:
        base = Path(__BASEDIR__).resolve()
    except Exception as e:
        print(e, file=sys.stderr)
    try:
        target = (base / __TARGETPATH__).resolve()
    except Exception as e:
        print(e, file=sys.stderr)
    try:
        print(target.is_relative_to(base))
    except Exception:
        print(False)

main()
    """
    try:
        container = _get_container()
        python_code_stream = python_code_stream.replace(
            "__TARGETPATH__", repr(path)
        )
        with open(DATA_FILE, mode="r", encoding="utf-8") as f:
            data = json.load(f)
        for _, directory in enumerate(data.get('directories', ["/testbed"])):
            script: str = python_code_stream.replace(
                "__BASEDIR__", repr(directory)
            )
            try:
                task = container.exec_run(
                    cmd=["python", "-c", script],
                    demux=True
                )
                stdout, _ = task.output
                # print(stdout, stderr)
                ouptut = stdout.decode(encoding="utf-8").strip()  # type: ignore
                if ouptut == 'True':
                    return True
            except Exception:
                pass
        return False
    except Exception as e:
        return f"Something unexpected happened during code execution {e}"


@mcp.tool()
def read_file(filepath: str, start_line: int, end_line: int) -> str:
    """Read a slice of text lines from a file within the allowed workspace.

    Use this tool to inspect a specific line range of a text or code file
    instead of loading an entire file at once. Line numbers are 1-based and
    inclusive on both ends. If `end_line` exceeds the total number of lines
    in the file, reading stops at the last line without error.

    Args:
        filepath (str): Path to the target file (relative to the workspace root
            or an allowed path).
        start_line (int): 1-based line number to start reading from
        (inclusive).
            Must be greater than or equal to 1.
        end_line (int): 1-based line number to stop reading at (inclusive).
            Must be greater than or equal to `start_line`.

    Returns:
        str: The requested lines from the file, or an error message if the path
            does not exist, is a directory, cannot be decoded as text, or has
            invalid line bounds.
    """
    if not _path_is_allowed(filepath):
        return f"{filepath} isn't allowed"

    python_code_stream: str = """import sys

filepath = sys.argv[1]
start_line = int(sys.argv[2])
end_line = int(sys.argv[3])

try:
    with open(filepath, mode="r", encoding="utf-8") as f:
        lines = f.readlines()
except Exception as e:
    print(e, file=sys.stderr)
    sys.exit(1)

start_idx = max(0, start_line - 1)
end_idx = min(len(lines), end_line)

for idx in range(start_idx, end_idx):
    line = lines[idx].rstrip("\\r\\n")
    print(f"{idx + 1}: {line}")
"""
    try:
        container = _get_container()
        task = container.exec_run(
            cmd=[
                "python",
                "-c",
                python_code_stream,
                filepath,
                str(start_line),
                str(end_line),
            ],
            demux=True,
        )
        stdout, stderr = task.output
        out_str = stdout.decode(  # type: ignore
            encoding="utf-8",
            errors="replace") if stdout else ""
        err_str = stderr.decode(  # type: ignore
            encoding="utf-8",
            errors="replace") if stderr else ""

        if task.exit_code != 0:
            return err_str or out_str
        return out_str if out_str else err_str
    except Exception as e:
        return f"Something unexpected happened; verify: {e}"


@mcp.tool()
def run_command(
    command: str,
    workdir: str = _get_workdir()
) -> dict[str, Any] | Any:
    """Execute a shell command in a specified directory and return its output.

    Runs the command in a shell environment rooted at `cwd`. Use this for
    build, test, inspection, or CLI tasks when dedicated file or search
    tools are not sufficient. Commands can modify files, system state,
    or external resources, so verify targets and prefer non-interactive
    flags.

    Args:
        command (str): Shell command string to execute. Avoid interactive
        prompts that wait for user input, as they can block until timeout.
        workdir (str): Working absolute directory path in which to run
        the command. Must exist and be a directory; otherwise execution fails.

    Returns:
        dict | str: Execution result containing stdout, stderr, and the
        numeric exit code (where 0 typically indicates success), or an
        error message if the working directory is invalid or the command
        cannot start.
    """
    try:
        if not _path_is_allowed(workdir):
            return f"Can't open {workdir}"
        if not Path(workdir).is_absolute():
            return f"workdir must be absolute path, you gave: {workdir}"
        container = _get_container()
        task = container.exec_run(
            cmd=["/bin/bash", "-lc", command],
            workdir=workdir,
            demux=True
        )
        try:
            stdout, stderr = task.output
            output = error = None
            try:
                output = stdout.decode(encoding="utf-8")  # type: ignore
            except (ValueError, AttributeError):
                output = ""
            try:
                error = stderr.decode("utf-8")  # type: ignore
            except (ValueError, AttributeError):
                error = ""
        except TypeError as e:
            return f"Some error occured during tool execution {e}"
        return {"stdout": output, "stderr": error, "status": task.exit_code}
    except Exception as e:
        return f"Error occured during tool execution {e}"


@mcp.tool()
def edit_file(filepath: str, old_str: str, new_str: str) -> str:
    """Replace an exact occurrence of a string in a file with a new string.

    Performs a literal string replacement in the target file, preserving
    surrounding indentation and line endings. Include enough surrounding
    context in `old_str` so the match is unique within the file. Set `new_str`
    to an empty string `""` only when intentionally deleting `old_str`.

    Args:
        filepath (str): Path to the file to edit.
        old_str (str): Exact text to find in the file, including indentation,
            spacing, and newlines. Must match uniquely unless the tool is
            configured to replace all occurrences.
        new_str (str): Replacement text to insert in place of `old_str` (use
            `""` to delete `old_str`).

    Returns:
        str | dict: Confirmation of the edit (and updated state or summary), or
            an error if the file is missing, `old_str` is not found, or
            `old_str` matches more than once ambiguously.
    """
    try:
        if not _path_is_allowed(filepath):
            raise PathNotAllowed(f"Can't open file: {filepath}")

        payload_b64 = base64.b64encode(
            json.dumps({
                "filepath": filepath,
                "old_str": old_str,
                "new_str": new_str,
            }).encode("utf-8")
        ).decode("ascii")

        script = f"""
import base64, json, sys

try:
    data = json.loads(base64.b64decode("{payload_b64}").decode("utf-8"))
    path = data["filepath"]
    old_s = data["old_str"]
    new_s = data["new_str"]

    with open(path, mode="r", encoding="utf-8") as f:
        content = f.read()

    if old_s not in content:
        print("Target string not found in file", file=sys.stderr)
        sys.exit(1)

    updated = content.replace(old_s, new_s, 1)
    with open(path, mode="w", encoding="utf-8") as f:
        f.write(updated)

    print("File updated")
except Exception as e:
    print(e, file=sys.stderr)
    sys.exit(1)
""".strip()

        container = _get_container()
        task = container.exec_run(
            cmd=["python", "-c", script],
            demux=True,
        )
        stdout, stderr = task.output
        out_str = stdout.decode(  # type: ignore
            "utf-8").strip() if stdout else ""
        err_str = stderr.decode(  # type: ignore
            "utf-8").strip() if stderr else ""

        if task.exit_code != 0 or err_str:
            raise ToolError(err_str or out_str or "Tool execution failed")

        return out_str or "File updated"
    except ToolError:
        raise
    except Exception as e:
        raise ToolError(
            f"Some error occurred during tool execution: {e}") from e


@mcp.tool()
def list_files(directory: str, pattern: str = "*.py") -> Any:
    """List files matching a pattern within a directory.

    Searches `directory` for entries matching `pattern` (typically glob syntax
    such as `*.py` or `**/*.ts`, depending on server implementation). Clarify
    whether traversal is recursive or limited to the top level, and how hidden
    files or subdirectories are treated.

    Args:
        directory (str): Target directory path to search within. Must exist
            and be a directory.
        pattern (str): Match pattern (such as a glob expression like `*.json`
            or `*` to match all entries).

    Returns:
        list[str] | str: Matching file paths (relative to `directory` or full
            paths, as returned by the tool), or an error message if the
            directory does not exist or cannot be accessed.
    """

    directory = directory.strip() or "."
    with open(DATA_FILE, mode="r", encoding="utf-8") as f:
        data = json.load(f)

    workdir = data.get("TEST_BED", "/testbed")
    try:
        if not _path_is_allowed(directory):
            return f"Can't open directory: '{directory}'"

        clean_pattern = pattern.strip()
        if not clean_pattern:
            clean_pattern = "*"

        if "/" in clean_pattern or "**" in clean_pattern:
            normalized = clean_pattern.lstrip("./")
            if normalized.startswith("**/"):
                sub_pat = normalized[3:]
                match_args = [
                    "(",
                    "-path", f"{directory.rstrip('/')}/{sub_pat}",
                    "-o",
                    "-path", f"{directory.rstrip('/')}/**/{sub_pat}",
                    ")",
                ]
            else:
                match_args = ["-path", f"{directory.rstrip('/')}/{normalized}"]
        else:
            match_args = ["-name", clean_pattern]

        cmd = [
            "find",
            directory,
            "-type",
            "f",
            "-not",
            "-path",
            "*/.git/*",
            "-not",
            "-path",
            "*/__pycache__/*",
            *match_args,
            "-exec",
            "realpath",
            "{}",
            "+",
        ]

        container = _get_container()
        task = container.exec_run(
            cmd=cmd,
            workdir=workdir,
            demux=False,
        )
        raw_out = task.output or b""
        return raw_out.decode(  # type: ignore
            "utf-8", errors="replace"
        )
    except Exception:
        raise RuntimeError(
            "Something unexpected happen, verify your parameters"
        )


@mcp.tool()
def search_code(file_pattern: str, pattern: str = "*.py") -> Any:
    """Search for a text or regex pattern across matching files in the
    codebase.

    Scans files matching `file_pattern` for lines matching `pattern`.
    Use this to locate symbols, strings, or usages across the
    repository without reading whole files manually. Specify in your
    implementation notes whether `pattern` is treated as a regular
    expression or literal string, whether matching is case-sensitive,
    and whether ignored directories (such as `.git` or `node_modules`)
    are skipped.

    Args:
        file_pattern (str): Glob or path filter selecting which files to search
            (for example, `*.py`, `src/**/*.ts`, or `*` for all searchable
            files).
        pattern (str): Search pattern to match against file contents (regex or
            literal text, depending on server configuration).

    Returns:
        str | list[dict]: Matching lines with file paths and line numbers (and
            any truncation notice if results exceed limits), or a message/error
            if no matches are found or the pattern/filter is invalid.
    """
    with open(DATA_FILE, mode="r", encoding="utf-8") as f:
        data = json.load(f)

    workdir = data.get("TEST_BED", "/testbed")
    try:
        container = _get_container()
        task = container.exec_run(
            cmd=[
                "/bin/bash",
                "-c",
                """
                pat="$1"
                regex="$2"
                [ -z "$pat" ] && pat="*"

                if [[ "$pat" == *"/"* || "$pat" == *"**"* ]]; then
                    norm="${pat#./}"
                    if [[ "$norm" == "**/"* ]]; then
                        sub="${norm#**/}"
                        find_match=( "(" -path "./$sub" -o
                        -path "./**/$sub" ")" )
                    else
                        find_match=( -path "./$norm" )
                    fi
                else
                    find_match=( -name "$pat" )
                fi

                find . -type f \
                    -not -path '*/.git/*' \
                    -not -path '*/__pycache__/*' \
                    -not -path '*/.venv/*' \
                    -not -path '*/venv/*' \
                    "${find_match[@]}" \
                    -exec grep -rn -e "$regex" /dev/null {} + |
                while IFS=: read -r filepath lineno rest; do
                    resolved=$(realpath "$filepath"
                    2>/dev/null) || resolved="$filepath"
                    printf '%s:%s:%s\n' "$resolved" "$lineno"
                    "$rest"
                done
                """,
                "search_code",
                file_pattern,
                pattern,
            ],
            workdir=workdir,
            demux=True,
        )
        output, err = task.output
        stdout = output.decode(  # type: ignore
            errors="replace") if output else ""
        stderr = err.decode(  # type: ignore
            errors="replace") if err else ""

        if task.exit_code == 1 and not stderr:
            return ""
        return stdout if stdout else stderr
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def search_function_or_class_definition_in_code(name: str) -> Any:
    """Find where a function or class is defined in the codebase.

    Searches for the definition site of a named function or class rather than
    every reference or call site. Use this to jump directly to implementations
    when you already know the symbol name. Specify in your server notes whether
    qualified names (such as `ClassName.method`), overloaded definitions, or
    multiple matching symbols across files are supported.

    Args:
        name (str): Name of the function or class to locate (for example,
            `parse_config` or `UserSession`).

    Returns:
        str | list[dict]: Definition location(s) including file path and line
            number (plus signature or snippet if provided), or a message/error
            if no definition is found or the symbol index is unavailable.
    """

    with open(DATA_FILE, mode="r", encoding="utf-8") as f:
        data = json.load(f)

    workdir = data.get("TEST_BED", "/testbed")
    escaped = re.escape(name.strip())

    if name.strip().startswith("class "):
        cls_name = re.escape(name.strip()[6:].strip())
        regex_pattern = rf"\bclass[[:space:]]+{cls_name}\b"
    elif name.strip().startswith(("def ", "async def ")):
        fn_name = re.escape(
            re.sub(r"^(async[[:space:]]+)?def[[:space:]]+",
                   "", name.strip()).strip())
        regex_pattern = (rf"\b(async[[:space:]]+)?def[[:"
                         rf"space:]]+{fn_name}[[:space:]]*\(")
    else:
        regex_pattern = (rf"\b(class[[:space:]]+{escaped}\b|("
                         rf"async[[:space:]]+)?def[[:space:]]"
                         rf"+{escaped}[[:space:]]*\()")

    try:
        container = _get_container()
        shell_cmd = (
            f"grep -rnEI --include='*.py' "
            f"--exclude-dir={{.git,__pycache__,.venv,venv,.tox,build,dist}} "
            f"-- {shlex.quote(regex_pattern)} \"$(pwd)\""
        )
        task = container.exec_run(
            cmd=["/bin/bash", "-c", shell_cmd],
            workdir=workdir,
            demux=True,
        )
        output, err = task.output
        stdout = output.decode(  # type: ignore
            errors="replace") if output else ""
        stderr = err.decode(  # type: ignore
            errors="replace") if err else ""

        if task.exit_code == 1 and not stderr:
            return ""
        return stdout if stdout else stderr
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def find_references(name: str, file_path: str, line: int) -> Any:
    """Find usages of a symbol (function or class) anchored at a line in
    a file.

    Locates references to the named symbol associated with the given file and
    line position. Use this after locating a definition or inspecting a
    line to see where the symbol is referenced or called. Clarify in your
    server notes whether results are scoped to `file_path` or span the wider
    project, and whether `line` identifies the symbol's location or
    disambiguates overloaded or shadowed symbols.

    Args:
        name (str): Name of the function or class whose usages to find.
        file_path (str): Path to the file containing the symbol or target line.
        line (int): 1-based line number in `file_path` anchoring the symbol
            lookup.

    Returns:
        str | list[dict]: Matching reference locations (typically file path,
            line number, and surrounding context or snippet), or a
            message/error if no usages are found or the file, line, or
            symbol index is invalid.
    """
    if not _path_is_allowed(file_path):
        raise PathNotAllowed()
    if not Path(file_path).is_absolute():
        return "Path must be absolute"
    with open(DATA_FILE, mode="r", encoding="utf-8") as f:
        data = json.load(f)
    workdir = data.get("TEST_BED", "/testbed")
    script: str = """
from typing import Any
import sys

def main() -> Any:
    with open(FILE_PATH, mode="r", encoding="utf-8") as f:
        data = f.readlines()
    print("".join(data))

try:
    main()
except Exception as e:
    print(e, file=sys.stderr)
    """
    try:
        container = _get_container()
        task = container.exec_run(
            cmd=["python", "-c", script.replace("FILE_PATH", repr(file_path))],
            workdir=workdir,
            demux=True
        )
        output, _ = task.output
        python_code = output.decode(  # type: ignore
            "utf-8", errors="replace"
        )
    except Exception as e:
        raise ToolError(e)
    finder = ReferenceFinder(name, python_code)
    try:
        tree = ast.parse(python_code)
    except Exception as e:
        raise ToolError(e)
    finder.visit(tree)
    refs: list[str] = []
    for lineno, offset, line_content in finder.refs:
        refs.append(f"{file_path}:{lineno} {line_content}")
    return "\n".join(refs)


@mcp.tool()
def run_tests() -> Any:
    """Execute the evaluation script and return benchmark or test results.

    Runs the configured evaluation harness to score outputs, models, or
    tasks. Use this after making changes or generating artifacts that need
    verification. Clarify in your server notes what script or entrypoint is
    invoked, whether execution is deterministic or uses fixed seeds, and
    whether it writes report files or mutates environment state.

    Returns:
        dict | str: Evaluation summary including metrics or scores, pass/fail
            status, logs or output paths, and exit status, or an error message
            if the script fails to start or times out.
    """

    with open(DATA_FILE, mode="r", encoding="utf-8") as f:
        data = json.load(f)
    workdir = data.get("TEST_BED", "/testbed")
    if not data.get('eval_script'):
        raise ToolError("Script for evaluation is emtpy.")
    try:
        container = _get_container()
        task = container.exec_run(
            cmd=["/bin/bash", "-c", data['eval_script']],
            workdir=workdir,
            demux=True
        )
        output, _ = task.output
        return output.decode("utf-8")  # type: ignore
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def get_patch() -> Any:
    """Return the unified git diff for repository changes.

    Use to inspect recent edits before committing or verifying work. Check
    whether unstaged, staged, or `HEAD` changes are included and whether large
    diffs are truncated.

    Returns:
        str: Unified diff text, empty/no-changes note, or a git error message.
    """

    try:
        with open(DATA_FILE, mode="r", encoding="utf-8") as f:
            data = json.load(f)

        workdir = data.get("TEST_BED") or "/testbed"
        container = _get_container()

        task = container.exec_run(
            cmd=["git", "diff", "HEAD"],
            workdir=workdir,
            demux=True,
        )

        stdout_bytes, stderr_bytes = task.output if task.output else (b"", b"")
        stdout = (stdout_bytes or b"").decode(  # type: ignore
            "utf-8", errors="replace")
        stderr = (stderr_bytes or b"").decode(  # type: ignore
            "utf-8", errors="replace")

        return stdout if stdout else stderr
    except Exception as e:
        raise ToolError(str(e)) from e


def main() -> None:
    """
    Start the SWE-bench tools MCP server.

    Reads the transport selection from the command line: if a single
    positional argument ``"http"`` is provided, the server runs with the
    streamable HTTP transport on port 8000; otherwise it runs with the
    default (stdio) transport.
    """
    client_type: list[str] = sys.argv
    if len(client_type) == 2 and client_type[1] == "http":
        mcp.run(transport="streamable-http", port=8000, show_banner=False)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
