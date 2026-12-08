import ast
import sys
from typing import Any

import docker
from docker.models.containers import Container
from fastmcp import FastMCP

from sandbox.settings import SANDBOX_CONTAINER

mcp = FastMCP("MBPP TOOLS")


def _get_container() -> Container:
    client = docker.from_env()
    container = client.containers.get(SANDBOX_CONTAINER)
    return container


@mcp.tool()
def run_tests(code: str, tests: list[str]) -> dict[str, Any]:
    """Execute candidate Python code against test assertions in an isolated runner.

    Use this tool to verify whether a candidate implementation passes a set of
    assertions before finalizing a solution.

    Args:
        code: Candidate Python source code to evaluate.
        tests: List of Python test statements or assertions (for example,
            ["assert add(1, 2) == 3"]) executed after `code`.

    Returns:
        A JSON-encoded object string with:
        - success (bool): True if `code` ran and all assertions passed;
          False if execution failed or any assertion failed.
        - output (str): Captured stdout/stderr or failure/error details.
    """

    def _get_success_count(assertion_response: dict[str, str]) -> int:
        counter: int = 0
        for value in assertion_response.values():
            if value is True:
                counter += 1
        return counter

    if not code:
        return {
            "stdout": "",
            "stderr": "code can't be empty",
            "exit_code": -1
        }
    assertion_str_wrapper: str = "\n".join(tests)
    python_code_stream: str = """
import traceback
import sys

test_raw = __TEST__
test_assersion_list = test_raw.split("\\n")

results: dict[str, str] = {}
try:
    exec(PLACE_HOLDER)
except Exception:
    results['place_holder_error'] = traceback.format_exc()
    sys.exit(1)
try:
    test_raw: str = __TEST__
except Exception:
    results['tests_errors'] = traceback.format_exc()
    sys.exit(1)
def main():
    for index, test in enumerate(test_assersion_list):
        try:
            exec(test)
            results[index] = True
        except Exception as e:
            results[index] = False
    return results
res = main()
print(res)
    """
    python_code_stream = python_code_stream.replace(
        "PLACE_HOLDER", repr(code)
    )
    python_code_stream = python_code_stream.replace(
        "__TEST__", repr(assertion_str_wrapper)
    )
    try:
        container = _get_container()
        task = container.exec_run(
            cmd=["python", "-c", python_code_stream],
            demux=True
        )
        assertion_response: dict[str, str] | Any = {}
        stdout, stderr = task.output
        try:
            assertion_response = ast.literal_eval(
                stdout.decode('utf-8')  # type: ignore
            )
        except (ValueError, SyntaxError):
            assertion_response = stdout
        except Exception:
            raise ValueError(stderr)
        return {
            "success": (
                _get_success_count(assertion_response) >= len(tests)
                if isinstance(assertion_response, dict) else "Uknown"
            ),
            "output": assertion_response,
        }
    except Exception as e:
        return {
            "error": str(e),
            "output": None,
        }


def main() -> None:
    #    HTTP!
    client_type: list[str] = sys.argv
    if len(client_type) != 2:
        print("Client not found", file=sys.stderr)
    if len(client_type) == 2 and client_type[1] == "http":
        mcp.run(transport="streamable-http", port=8000, show_banner=False)
    else:
        mcp.run()

        
if __name__ == "__main__":
    main()
