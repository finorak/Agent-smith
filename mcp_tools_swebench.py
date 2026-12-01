# TODO: Add protection for the workdir so that
# it doesn't work outside '/workdir' for another
# layer of protection

import json
import os
import sys
from typing import Any

import docker
from docker.models.containers import Container
from fastmcp import FastMCP

from sandbox.models import PathNotAllowed, ToolError
from sandbox.settings import DATA_FILE, SANDBOX_CONTAINER

mcp = FastMCP("Swebench tools")


def get_container() -> Container:
    client = docker.from_env()
    container = client.containers.get(SANDBOX_CONTAINER)
    return container


def path_is_allowed(path: str) -> Any:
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
        container = get_container()
        python_code_stream = python_code_stream.replace(
            "__TARGETPATH__", repr(path)
        )
        with open(DATA_FILE, mode="r", encoding="utf-8") as f:
            data = json.load(f)
        for _, directory in enumerate(data.get('directories', ["/testbed"])):
            python_stream: str = python_code_stream.replace(
                "__BASEDIR__", repr(directory)
            )
            try:
                task = container.exec_run(
                    cmd=["python", "-c", python_stream],
                    demux=True
                )
                stdout, _ = task.output
                # print(stdout, stderr)
                ouptut = stdout.decode(encoding="utf-8").strip()  # type: ignore
                if ouptut == 'True':
                    return True
            except Exception as e:
                pass
        return False
    except Exception as e:
        return f"Something unexpected happened during code execution {e}"


@mcp.tool()
def read_file(file_path: str, start_line: int, end_line: int) -> str:
    python_code_stream: str = """ import sys

try:
    with open(FILE_PATH, mode="r", encoding="utf-8") as f:
        lines = f.readlines()
except Exception as e:
    print(e, file=sys.stderr)
while index < len(lines) and index < end_line:
    if index >= end_line:
        break
    if index >= START_LINE:
        print(index + 1, line)
    index += 1
    """
    try:
        if not path_is_allowed(file_path):
            f"{file_path} isn't allowed"
        container = get_container()
        task = container.exec_run(
            cmd=["python", "-c", python_code_stream], demux=True,
        )
        stdout, stderr = task.output
        return (
                stdout.decode(encoding="utf-8")  # type: ignore
                if not stderr else stderr.decode(  # type: ignore
                    encoding='utf-8'
                )
        )
    except Exception as e:
        return "Something unexpected happen verify {e}"


@mcp.tool()
def run_command(command: str, workdir: str) -> str:
    try:
        if not path_is_allowed(workdir):
            return f"Can't open {workdir}"
        container = get_container()
        task = container.exec_run(workdir=workdir, cmd=command, demux=True)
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
        return f"""\
"stdout": {output}\n"stderr": {error}\n"exit_code": {task.exit_code}\
"""
        stdout, stderr = task.output
        if stdout:
            return stdout.decode("utf-8")
        if stderr:
            return 
        return f"""
            "stdout": \
{stdout.decode("utf-8") if stdout else ""},  # type: ignore
            "stderr": \
{stderr.decode("utf-8") if stderr else ""},  # type: ignore
            "exit_code": {task.exit_code}
        """
    except Exception as e:
        return f"Error occured during tool execution {e}"


@mcp.tool()
def edit_file(file_path: str, old_str: str, new_str: str) -> Any:
    code_stream: str = """
import sys

try:
    with open(FILE_PATH, mode="r", encoding='utf-8') as f:
        raw_data = f.read()
    raw_data = raw_data.replace(OLD_STRING, NEW_STRING)
    with open(FILE_PATH, mode='w', encoding='utf-8') as f:
        f.write(raw_data)
except Exception as e:
    print(e, file=sys.stderr)
    """
    code_stream = code_stream.replace("FILE_PATH", repr(file_path))
    code_stream = code_stream.replace("OLD_STRING", repr(old_str))
    code_stream = code_stream.replace("NEW_STRING", repr(new_str))
    try:
        if not path_is_allowed(file_path):
            raise PathNotAllowed(f"Can't open file: {file_path}")
        container = get_container()
        task = container.exec_run(["python", "-c", code_stream], demux=True)
        stdout, stderr = task.output
        if stderr:
            return stderr.decode("utf-8") if stderr else "",  # type: ignore
        if stdout:
            return stdout.decode("utf-8") if stdout else "",  # type: ignore
        raise ToolError("An error occurd during tool execution")
    except Exception as e:
        return f"Some error occured during tool execution: {e}"


@mcp.tool()
def list_files(directory: str, pattern: str) -> Any:
    directory = directory if directory.strip() else "."
    workdir = os.environ.get("TEST_BED", "/testbed")
    try:
        if not path_is_allowed(directory):
            return f"Can't open directory: '{directory}'"
        container = get_container()
        task = container.exec_run(
            cmd=["find", directory, "-name", f"'{pattern}'"],
            workdir=workdir,
            demux=False
        )
        return task.output.decode("utf-8")  # type: ignore
    except Exception:
        raise RuntimeError(
            "Something unexpected happen, verify your parameters"
        )


@mcp.tool()
def search_code(file_pattern: str, pattern: str) -> Any:
    workdir = os.environ.get("TEST_BED", "/testbed")
    try:
        container = get_container()
        task = container.exec_run(
            cmd=["grep", "-rn", f"--include={file_pattern}", pattern],
            workdir=workdir
        )
        output, _ = task.output
        return output.decode("utf-8")  # type: ignore
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def search_function_or_class_definition_in_code(name: str) -> Any:
    workdir: str = os.environ.get("TEST_BED", "/testbed")
    regex_pattern = name
    if not name.startswith(("class", "def")):
        regex_pattern: str = rf'(class\s+{name}\b|def\s+{name}\s*\()'
    try:
        container = get_container()
        task = container.exec_run(
            cmd=[
                'grep',
                "-rnE",
                "--include='*.py'",
                regex_pattern,
                "|",
                "xargs",
                "realpath"
            ],
            workdir=workdir
        )
        output, _ = task.output
        return output.decode("utf-8")  # type: ignore
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def find_references(name: str, file_path: str, line: int) -> Any:
    workdir: str = os.environ.get("TEST_BED", "/testbed")
    regex_pattern = name
    if not name.startswith(("class", "def")):
        regex_pattern: str = rf'(class\s+{name}\b|def\s+{name}\s*\()'
    try:
        container = get_container()
        task = container.exec_run(
            cmd=["grep", "-rn", regex_pattern, file_path],
            workdir=workdir
        )
        output, _ = task.output
        return output.decode("utf-8")  # type: ignore
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def run_tests() -> Any:
    workdir: str = os.environ.get("TEST_BED", "/testbed")
    with open(DATA_FILE, mode="r", encoding="utf-8") as f:
        data = json.load(f)
    if not data.get('eval_script'):
        raise ToolError("Script for evaluation is emtpy.")
    try:
        container = get_container()
        task = container.exec_run(
            cmd=data['eval_script'],
            workdir=workdir,
            demux=True
        )
        output, _ = task.output
        return output.decode("utf-8")  # type: ignore
    except Exception as e:
        raise ToolError(e)


@mcp.tool()
def get_patch() -> Any:
    workdir: str = os.environ.get("TEST_BED", "/testbed")
    try:
        container = get_container()
        task = container.exec_run(
            cmd=["git", "diff", "HEAD"],
            workdir=workdir,
            demux=True
        )
        output, _ = task.output
        return output.decode("utf-8")  # type: ignore
    except Exception as e:
        raise ToolError(e)


def main() -> None:
    client_type: list[str] = sys.argv
    if len(client_type) == 2 and client_type[1] == "http":
        mcp.run(transport="streamable-http", port=8000, show_banner=False)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
