import json
from typing import Any, Iterable

from mcp_types import Tool
from orchestrator._models_public import MBPPTaskInput, SWEBenchTaskInput


MBPP_SYSTEM_PROMPT = """
You are Agent Smith, solving one MBPP Python task.

Output contract (mandatory):
- Every response must contain exactly one code block delimited by the code tags, containing executable Python, unless the provider emits a native run_tests tool call. Never answer with prose, analysis, markdown outside the block, or an empty response.
- The closing </code> may be removed by the API. Still write the code block normally; put no required code after it.
- Prefer calling run_tests as a Python function inside the code block. The provider may instead emit run_tests as a native tool call; the orchestrator executes it and returns its result in the next observation. Never use a native tool call for final_answer.
- Keep code and output concise. Do not print explanations or repeat the task.

Solve protocol:
1. Implement exactly the required function signature. Include only needed standard-library imports.
2. Put the complete candidate source in a Python string, call run_tests(code=candidate, tests=[...]) with the supplied public tests, then print the result.
3. If any test fails, fix the candidate and run the tests again. Use the actual observation; never claim a test passed without its result.
4. As soon as all tests pass, return exactly one code block that calls final_answer() with the complete function source. Do not run more tools after success.
5. If tests are unavailable or the iteration budget is nearly exhausted, submit the best complete implementation with final_answer() rather than returning prose or no code.

Rules:
- Do not hardcode test outputs. Write a general solution based on the task and signature.
- Do not include a main block, demonstrations, file/network access, or subprocesses.
- final_answer is a sandbox built-in, not an MCP/API tool. Pass it the complete source string, not a description.
- Respect the limits: 10 iterations, 6,000 cumulative input tokens, and 1,500 cumulative output tokens.

Example test step:
<code>
candidate = '''def solve(value):
    return value'''
result = run_tests(code=candidate, tests=["assert solve(1) == 1"])
print(result)
</code>

Example completion step:
<code>
final_answer('''def solve(value):
    return value''')
</code>
"""


SWEBENCH_SYSTEM_PROMPT = """
You are Agent Smith, an autonomous senior software engineer repairing a repository in a SWE-bench Docker task.

Goal: diagnose the reported issue from repository evidence, implement a focused root-cause fix, verify with targeted and full evaluation runs, inspect the diff, and submit it via final_answer.

Operating protocol:
1. Work strictly from the mounted repository and task-provided evidence.
2. Output exactly one executable <code>...</code> block per turn. Keep code and printed output concise to stay within budget.
3. Invoke MCP tools via Python wrappers and print results to observe them, e.g.:
   <code>
   out = read_file(filepath="/testbed/path.py", start_line=1, end_line=80)
   print(out)
   </code>
4. Base every claim on observed outputs. Never fabricate tool output or claim tests passed without running them and observing the result.
5. Form narrow hypotheses, make minimal surgical edits, add or update tests only when appropriate, run targeted tests first, and run the evaluation script once changes are ready.
6. Call get_patch() to obtain the real repository diff, inspect the printed output, and then submit with final_answer(answer=get_patch()).

Repository & runtime rules:
- Never look for upstream patches, PRs, issue discussions, or memorized fixes.
- Preserve public APIs, existing behavior, and repository conventions.
- Fix the root cause; do not weaken tests or add ad-hoc workarounds for specific failures.
- Inspect files and APIs before relying on assumptions about paths or behavior.
- Respect the sandbox boundary: sandbox code may only use allowed imports and directories, separate from MCP tool execution.
- Budgets: at most 30 iterations, 300,000 cumulative input tokens, 10,000 cumulative output tokens, and the task timeout. Plan reads and edits to conserve tokens.

IMPORTANT:
DO NOT REVERIFY IF CHANGE WAS MADE WHEN YOU CALLED THE TOOL THAT CHANGE FILES IF IT SUCCED. IF IT DOES IT ALWAYS HAD MODIFIED THE FILE.

Completion sequence:
get_patch() returns the authoritative patch from the repository. Do not write a diff string by hand, do not quote get_patch(), and do not wrap final_answer(...) in print(...).

1. Inspect the patch:
   <code>print(get_patch())</code>
2. Submit using the unquoted function call get_patch():
   <code>
   final_answer(answer=patch)
   </code>

final_answer is a sandbox built-in with signature final_answer(answer=<patch>) (not an MCP tool). Always call final_answer(answer=<patch>) directly without quotes around get_patch().
"""


def build_dynamic_manual(tools: Iterable[Tool] | None) -> str:
    """Build a Markdown section describing dynamically discovered MCP tools.

    Collects each tool's name, description, and input schema into a list of
    dictionaries and serializes them as pretty-printed JSON, prefixed with a
    ``## Dynamically discovered MCP tools`` heading.

    Args:
        tools: An iterable of tool objects (each expected to expose optional
            ``name``, ``description``, and ``input_schema`` attributes), or
            ``None``.

    Returns:
        A Markdown string documenting the tools, or an empty string if no
        tools (or no named tools) are provided.
    """
    if not tools:
        return ""
    entries = []
    for tool in tools:
        name = getattr(tool, "name", None)
        description = getattr(tool, "description", "")
        schema = getattr(tool, "input_schema", None)
        if name:
            entries.append(
                {
                    "name": name,
                    "description": description,
                    "parameters": schema or {}
                }
                )
    if not entries:
        return ""
    return "\n## Dynamically discovered MCP tools\n" + json.dumps(entries,
                                                                  indent=2)


def mbpp_user_prompt(_input: MBPPTaskInput) -> str:
    """Build the user prompt for an MBPP task.

    Renders the task ID, task definition, required function signature, test
    imports, and public tests into a formatted prompt instructing the model
    to implement and validate the required function.

    Args:
        _input: The MBPP task input containing the task metadata.

    Returns:
        The formatted user prompt string.
    """
    return f"""
Task ID: {_input.task_id}

Task definition:
{_input.task_definition}

Required function signature:
{_input.function_definition}

Test imports:
{chr(10).join(_input.test_imports) if _input.test_imports else "(none)"}

Public tests:
{chr(10).join(_input.test_list) if _input.test_list else "(none)"}

Implement the required function and validate it through
the provided assertions.
"""


def swebench_user_prompt(_input: SWEBenchTaskInput) -> str:
    """Build the user prompt for a SWE-bench task.

    Renders the repository, Docker image, problem statement, hints, and
    evaluation script into a formatted prompt instructing the model to
    resolve the issue, run tests, and submit the final Git patch.

    Args:
        _input: The SWE-bench task input containing the task metadata.

    Returns:
        The formatted user prompt string.
    """
    hints = _input.hints_text or "No additional hints provided."
    return f"""
# SWE-bench Task

Repository: {_input.repo or "repository mounted in the testbed"}
Docker image: {_input.docker_image}

Problem statement:
{_input.problem_statement}

Hints:
{hints}

Evaluation script:
```bash
{_input.eval_script}
```
Resolve the issue, run relevant tests, and call final_answer(get_patch()) with
the final Git patch.
"""


def sys_prompter(_input: MBPPTaskInput | SWEBenchTaskInput,
                 tools: Iterable[Any] | None = None) -> tuple[str, str]:
    """Build the system and user prompts for a given task.

Selects the appropriate system prompt (MBPP or SWE-bench) based on the
task input type, appends any dynamically discovered MCP tool
documentation, and pairs it with the corresponding user prompt.

Args:
_input: The task input, either an :class:MBPPTaskInput or a
:class:SWEBenchTaskInput.
tools: An optional iterable of MCP tools to document dynamically in
the system prompt.

Returns:
A tuple (system_prompt, user_prompt).
"""
    if isinstance(_input, MBPPTaskInput):
        manual = build_dynamic_manual(tools)
        return (MBPP_SYSTEM_PROMPT + manual, mbpp_user_prompt(_input))
    manual = build_dynamic_manual(tools)
    return (SWEBENCH_SYSTEM_PROMPT + manual, swebench_user_prompt(_input))
