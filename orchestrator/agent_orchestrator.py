import argparse
import asyncio
import json
import os
import sys
import time
import warnings
from abc import ABC
from pathlib import Path

from orchestrator._models_public import (MBPPTaskInput, SolutionOutput, StepMetrics,
                                         SWEBenchTaskInput)
from tqdm import TqdmExperimentalWarning
from tqdm.rich import tqdm
from orchestrator.utils.code_extractor import CodeExtractor
from orchestrator.utils.llm_loader import get_tools, load_model
from orchestrator.utils.system_prompt import sys_prompter

from sandbox import client_cli
from sandbox.app import Sandbox
from sandbox.models import FinalAnswer

warnings.filterwarnings("ignore", category=TqdmExperimentalWarning)


class Orchestrator(ABC):
    """Base orchestrator for running an LLM agent against a benchmark task.

    Loads a task input file, configures the LLM client and sandbox, and
    drives an iterative loop of: generate model output, extract executable
    code (including any native tool calls), execute it in the sandbox, and
    feed the resulting observation back to the model until a final answer
    is produced or the iteration limit is reached. Per-step metrics and a
    final solution record are written to the output file.
    """

    def __init__(self, _task_file: str, _output: str, _model_name: str,
                 _provider_url: str, benchmark: str,
                 max_iteration: int | None = None) -> None:
        """Initialize the orchestrator.

        Reads the task file, constructs the appropriate task input model,
        loads the LLM client, exposes the benchmark's MCP tools, sets up the
        sandbox, and initializes the code extractor, step list, and
        iteration limit.

        Args:
            _task_file: Path to the JSON task input file.
            _output: Path where the solution output JSON will be written.
            _model_name: The model identifier to use.
            _provider_url: The provider's chat completion endpoint URL.
            _benchmark: The benchmark name, either ``"mbpp"`` or
                ``"swebench"``.
            max_iteration: Optional cap on the number of iterations. If
                ``None`` or larger than the benchmark default, the default
                is used.

        Raises:
            ValueError: If the task input file cannot be parsed into the
                expected task input model.
        """
        self.benchmark = benchmark
        self._task_file = _task_file
        self._output = _output
        Path(self._output).parent.mkdir(parents=True, exist_ok=True)

        with open(_task_file, "r", encoding="utf-8") as task_file:
            task_data = json.load(task_file)
        try:
            self._input: MBPPTaskInput | SWEBenchTaskInput
            if benchmark == "mbpp":
                self._input = MBPPTaskInput(**task_data)
            else:
                self._input = SWEBenchTaskInput(**task_data)
        except Exception as error:
            raise ValueError(f"Invalid {benchmark} task input: {error}")

        self.model = load_model(_model_name, _provider_url)
        if benchmark == "swebench":
            assert isinstance(self._input, SWEBenchTaskInput)
            tools = asyncio.run(client_cli.expose_tools(
                "python mcp_tools_swebench.py"))
            self.sandbox = Sandbox(
                image=self._input.docker_image,
                mcp_stdio="python mcp_tools_swebench.py",
                agent="swebench",
                eval_script=self._input.eval_script
            )
            default_iterations = 30
        else:
            tools = asyncio.run(client_cli.expose_tools(
                "python mcp_tools_mbpp.py"))
            self.sandbox = Sandbox(
                mcp_stdio="python mcp_tools_mbpp.py",
                agent="mbpp",
            )
            default_iterations = 10

        requested_iterations = (max_iteration if max_iteration is not None
                                else default_iterations)
        self.max_iteration = min(requested_iterations, default_iterations)
        self.code_extractor = CodeExtractor()
        self.steps: list[StepMetrics] = []
        self.discovered_tools = tools or []

    def run(self) -> None:
        """Run the agent loop and write the solution output file.

        Builds the system and user prompts, then iterates up to
        ``max_iteration`` times. Each iteration sends the current prompt to
        the model, extracts executable code (converting native tool calls
        into Python calls when present), executes it in the sandbox, and
        uses the observation as the next prompt. A :class:`FinalAnswer`
        raised by the sandbox terminates the loop successfully. Per-step
        metrics are collected, and a :class:`SolutionOutput` record is
        serialized to the configured output path. The sandbox is always
        cleaned up.
        """
        started = time.perf_counter()
        sys_prompt, user_prompt = sys_prompter(
            self._input, self.discovered_tools)
        self.model.history.append({"role": "system", "content": sys_prompt})
        prompt = user_prompt
        feedback = ""
        done = False
        final_answer = ""
        step_count = 0

        try:
            for iteration in tqdm(range(self.max_iteration)):
                step_count = iteration + 1
                print("\niteration:", step_count)
                print("Generating llm output...")
                try:
                    self.model.interact(prompt, get_tools(self.benchmark))
                except Exception as e:
                    print(e, file=sys.stderr)
                    break
                message = self.model.answer.get("choices", [{}])[0].get(
                    "message", {})
                ans = message.get("content") or ""
                print("Extracting code from llm output...")
                code = self.code_extractor.extract_code(ans)

                tool_calls = message.get("tool_calls", [])
                native_calls: list[str] = []
                if tool_calls:
                    for tool_call in tool_calls:
                        function = tool_call.get("function", {})
                        tool_name = function.get("name")
                        try:
                            arguments = json.loads(function.get(
                                "arguments", "{}"))
                        except json.JSONDecodeError:
                            arguments = {}
                        if tool_name:
                            args = ", ".join(
                                f"{key}={value!r}"
                                for key, value in arguments.items())
                            native_calls.append(f"print({tool_name}({args}))")
                    if native_calls:
                        code = "\n".join(native_calls + (
                            [code] if code else []))
                    if not ans:
                        ans = json.dumps(tool_calls, ensure_ascii=False)

                try:
                    if not code.strip():
                        extraction = self.code_extractor.extract_code_info(ans)
                        feedback = (
                            "No executable Python code was found in the model"
                            " response "
                            f"({extraction.status}:"
                            f" {extraction.error or 'unknown format'}). "
                            "Return the next action as Python inside <code> "
                            "tags."
                        )
                        print(feedback, file=sys.stderr)
                    else:
                        print("Executing code and generating feedback...")
                        feedback = self.sandbox.execute(code)
                except FinalAnswer as error:
                    print("Extracting final answer...")
                    done = True
                    final_answer = error.answer
                    feedback = "Final answer captured."
                except (KeyboardInterrupt, SystemExit):
                    raise
                except Exception as error:
                    feedback = f"Something unexpected happened: {error}"
                    print(feedback, file=sys.stderr)
                    break

                usage = self.model.answer.get("usage") or {}
                input_tokens = usage.get("prompt_tokens")
                if input_tokens is None:
                    input_tokens = usage.get("input_tokens", 0)
                output_tokens = usage.get("completion_tokens")
                if output_tokens is None:
                    output_tokens = usage.get("output_tokens", 0)

                step_metric = {
                    "step": step_count,
                    "input_tokens": int(input_tokens or 0),
                    "output_tokens": int(output_tokens or 0),
                    "request_time_ms": float(self.model.request_time_ms),
                    "api_url": str(getattr(self.model.model, "api_url", "")),
                    "model_name": str(getattr(self.model.model, "model", "")),
                    "llm_output": ans,
                    "sandbox_input": code,
                    "sandbox_output": feedback,
                    "retries": int(getattr(self.model, "retries", 0)),
                }
                self.steps.append(StepMetrics(**step_metric))

                # total_input = sum(step.input_tokens for step in self.steps)
                # total_output = sum(step.output_tokens for step in self.steps)
                # input_limit = 6000 if self.benchmark == "mbpp" else 300000
                # output_limit = 1500 if self.benchmark == "mbpp" else 10000

                if done:
                    break
                # if total_input >= input_limit or total_output >=
                # output_limit:
                #     feedback = "Token limit reached before final_answer."
                #     print(feedback, file=sys.stderr)
                #     break
                prompt = feedback
        finally:
            end: float = time.perf_counter()
            try:
                self.sandbox.cleanup()
            except Exception:
                pass

        solution_output = {
            "task_id": str(self._input.task_id if isinstance(
                self._input, MBPPTaskInput) else self._input.instance_id),
            "benchmark": self.benchmark,
            "success": done,
            "solution": final_answer,
            "iterations": step_count,
            "total_requests": sum(i.retries + 1 for i in self.steps),
            "total_input_tokens": sum(i.input_tokens for i in self.steps),
            "total_output_tokens": sum(i.output_tokens for i in self.steps),
            "total_time_seconds": round(end - started, 3),
            "steps": self.steps,
            "system_prompt": sys_prompt,
            "error": None if done else (
                feedback or "Agent stopped before final_answer"),
        }
        s = SolutionOutput(**solution_output).model_dump()
        with open(self._output, 'w') as f:
            json.dump(s, f, indent=4)


class MBPP_Agent(Orchestrator):
    """Orchestrator specialization for MBPP tasks.

    Configures the base orchestrator with the ``"mbpp"`` benchmark.
    """

    def __init__(self, _task_file: str, _output: str,
                 _model_name: str, _provider_url: str,
                 max_iteration: int | None = None) -> None:
        """Initialize the MBPP agent.

        Args:
            _task_file: Path to the JSON task input file.
            _output: Path where the solution output JSON will be written.
            _model_name: The model identifier to use.
            _provider_url: The provider's chat completion endpoint URL.
            max_iteration: Optional cap on the number of iterations.
        """
        super().__init__(_task_file, _output, _model_name, _provider_url,
                         "mbpp", max_iteration)


class SweBench_Agent(Orchestrator):
    """Orchestrator specialization for SWE-bench tasks.

    Configures the base orchestrator with the ``"swebench"`` benchmark.
    """

    def __init__(self, _task_file: str, _output: str, _model_name: str,
                 _provider_url: str, max_iteration: int | None = None) -> None:
        """Initialize the SWE-bench agent.

        Args:
            _task_file: Path to the JSON task input file.
            _output: Path where the solution output JSON will be written.
            _model_name: The model identifier to use.
            _provider_url: The provider's chat completion endpoint URL.
            max_iteration: Optional cap on the number of iterations.
        """
        super().__init__(
            _task_file, _output, _model_name,
            _provider_url, "swebench", max_iteration)


def agent(mode: str) -> None:
    """Parse command-line arguments and run the specified agent.

    Accepts ``--task-file``, ``--output``, ``--model-name``,
    ``--provider-url``, and an optional ``--max-iterations`` (falling back
    to the ``MAX_ITERATIONS`` environment variable when omitted). Runs the
    SWE-bench agent if ``mode == "swebench"``, otherwise the MBPP agent.

    Args:
        mode: The benchmark mode to run; ``"swebench"`` selects the
            SWE-bench agent, any other value selects the MBPP agent.

    Raises:
        Exception: Re-raises any error encountered while running the agent
            after printing it to stderr.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--model-name", required=True)
    parser.add_argument("--provider-url", required=True)
    parser.add_argument("--max-iterations", type=int, default=None)
    args = parser.parse_args()

    if args.max_iterations is None:
        env_limit = os.getenv("MAX_ITERATIONS")
        args.max_iterations = int(env_limit) if env_limit else None

    try:
        if mode == "swebench":
            SweBench_Agent(args.task_file, args.output, args.model_name,
                           args.provider_url, args.max_iterations).run()
        else:
            MBPP_Agent(args.task_file, args.output, args.model_name,
                       args.provider_url, args.max_iterations).run()
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as error:
        print(f"ERROR OCCURRED: {error}", file=sys.stderr)
        raise


if __name__ == "__main__":
    agent("mbpp")
