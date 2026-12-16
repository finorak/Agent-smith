_This project has been part of the 42 curriculum made by mrazakam, finorako, irraheri_

# Agent smith

<!--toc:start-->
- [Agent smith](#agent-smith)
  - [Description](#description)
  - [Instructions](#instructions)
    - [Prerequisites](#prerequisites)
    - [1. Installation](#1-installation)
    - [2. Environment Configuration](#2-environment-configuration)
    - [3. Running the Sandbox](#3-running-the-sandbox)
      - [4. Running the MBPP Agent](#4-running-the-mbpp-agent)
    - [5. Running the SWE-bench Agent](#5-running-the-swe-bench-agent)
    - [6. Development Commands](#6-development-commands)
    - [7. Cleanup](#7-cleanup)
  - [Resource](#resource)
    - [AI Usage](#ai-usage)
  - [System architecture](#system-architecture)
  - [Agent loop explanation](#agent-loop-explanation)
  - [Sandbox design](#sandbox-design)
  - [Tool implementation details](#tool-implementation-details)
    - [MCP discovery and wrappers](#mcp-discovery-and-wrappers)
    - [MBPP tools](#mbpp-tools)
    - [SWE-bench tools](#swe-bench-tools)
  - [Benchmark Results and Analysis](#benchmark-results-and-analysis)
    - [Results](#results)
      - [SWE-bench](#swe-bench)
      - [MBPP](#mbpp)
    - [Ablation Study](#ablation-study)
    - [Conclusion](#conclusion)
  - [MODELS](#models)
  - [BEST MODEL](#best-model)
<!--toc:end-->

## Description

**Agent Smith** is an AI-powered autonomous coding agent designed to solve programming challenges through reasoning, code generation, execution, and continuous improvement.

The main goal of this project is to build an agentic framework capable of autonomously solving coding problems by interacting with its environment through executable Python code. Unlike traditional AI systems that simply generate a final answer, Agent Smith follows an iterative **Thought → Code → Observation** loop, allowing it to analyze problems, generate solutions, execute code in a controlled environment, evaluate results, and refine its approach until a valid solution is found.

The project focuses on two major coding benchmarks:

- **MBPP (Mostly Basic Python Problems):** Evaluates the agent's ability to solve algorithmic programming challenges by generating Python functions and validating them against test cases.
- **SWE-bench:** Evaluates the agent's ability to understand real-world software repositories, investigate bugs, modify source code, run tests, and generate patches to fix existing issues.

To achieve this, Agent Smith integrates several key components:

- **Agentic Framework:** Manages the autonomous reasoning loop, communicates with LLM providers, extracts executable code, and processes execution results.
- **Sandbox Environment:** Provides a controlled and configurable environment for executing AI-generated Python code while enforcing security restrictions such as import permissions, filesystem access, execution time, and memory limits.
- **MCP Integration:** Uses the Model Context Protocol (MCP) to connect the sandbox to external tools, allowing the agent to explore files, search code, edit source files, and execute tests.
- **Multi-Provider LLM Support:** Supports multiple language model providers and models through a unified interface, with API key rotation, retry mechanisms, and usage tracking.
- **Benchmarking and Evaluation:** Measures the agent's performance through success rates, execution time, token consumption, API reliability, and iteration efficiency.

Beyond simply generating code, this project explores how autonomous AI agents can interact with real development environments while maintaining security, reliability, and transparency.

The ultimate objective is to develop a robust, modular, and extensible coding agent capable of solving both isolated programming exercises and complex software engineering tasks.

## Instructions

### Prerequisites

Before running the project, make sure you have installed:

- **Python 3.10**
- **uv** – Python package and project manager
- **Git**
- **Docker** – Required for SWE-bench evaluation.

You also need an API key from a supported LLM provider.

### 1. Installation

Install all project dependencies:

```bash
make install
```
Or directly:


```bash
uv sync
```

### 2. Environment Configuration
Create a `.env` file at the project root and configure your LLM provider credentials.
Example:

```env
OPENROUTER_API_KEY=your_api_key
```
Also, don't forget to copy_paste the api.json file

### 3. Running the Sandbox
Launch the sandbox using the default HTTP MCP server:

```bash
make run-sandbox
```

By default, it connects to:

```text
http://localhost:8000/mcp
```

To connect to an MCP server using stdio:

```bash
make run-sandbox MCP_TOOLS="python mcp_tools_mbpp.py"
```

For the SWE-bench MCP server:

```bash
make run-sandbox MCP_TOOLS="python mcp_tools_swebench.py"
```

#### 4. Running the MBPP Agent
The MBPP agent solves algorithmic programming challenges by generating Python solutions and validating them against test cases.

Run the agent with:

```bash
uv run python -m agent_mbpp \
    --task-file <path> \
    --output <path> \
    --model-name <model> \
    --provider-url <url>
```

Parameters:
  - --`task-file`: Path to the JSON file containing the MBPP task.
  - --`output`: Path where the solution JSON will be saved.
  - --`model-name`: Name of the LLM model to use.
  - --`provider-url`: Base URL of the LLM API provider.

### 5. Running the SWE-bench Agent
The SWE-bench agent analyzes real-world repositories, investigates reported issues, modifies source code, executes tests, and generates Git patches.

Run the agent with:

```bash
uv run python -m agent_swebench \
    --task-file <path> \
    --output <path> \
    --model-name <model> \
    --provider-url <url>
```

Parameters:
  - --`task-file`: Path to the JSON file containing the SWE-bench task.
  - --`output`: Path where the solution JSON will be saved.
  - --`model-name`: Name of the LLM model to use.
  - --`provider-url`: Base URL of the LLM API provider.

### 6. Development Commands

The project provides several Makefile commands:

| Command | Description |
|---|---|
| `make install` | Install dependencies using uv. |
| `make run-sandbox` | Launch the sandbox with an MCP connection. |
| `make debug` | Start the Python debugger. |
| `make flake` | Run Flake8 code analysis. |
| `make lint` | Run linting checks. |
| `make clean` | Remove Python cache files. |
| `make fclean` | Remove cache files and the virtual environment. |
| `make re` | Clean the project and reinstall dependencies. |

### 7. Cleanup

Remove Python cache files:

```bash
make clean
```

Remove cache files and the virtual environment:

```bash
make fclean
```

Clean and reinstall dependencies:

```bash
make re
```

**Note**: Both agents require a valid task JSON file and an accessible LLM provider. SWE-bench additionally requires a properly configured Docker environment.

## Resource

- [Importance of sandbox](https://medium.com/ai-engineering-simplified/ai-agents-need-sandboxes-the-security-mistake-most-developers-ignore-b5ce4fbac676)
- [freecodecamp.org](https://www.freecodecamp.org/news/build-an-ai-coding-agent-with-python-and-gemini/)
- [Provide CPU time and memory to subprocess](https://stackoverflow.com/questions/68424336/provide-cpu-time-and-memory-to-subprocess)
- [Subprocess Module](https://docs.python.org/3/library/subprocess.html)
- [Return a list of imported Python modules used in a script](https://stackoverflow.com/questions/2572582/return-a-list-of-imported-python-modules-used-in-a-script)
- [NetworkChuks](https://www.youtube.com/watch?v=GuTcle5edjk)
- [Building and Exposing MCP Servers with FastMCP](https://medium.com/@anil.goyal0057/building-and-exposing-mcp-servers-with-fastmcp-stdio-http-and-sse-ace0f1d996dd)
- [GeeksForGeeks](https://www.geeksforgeeks.org/python/exec-in-python/)
- [Why python sandox isn't enough](https://gist.github.com/mavdol/2c68acb408686f1e038bf89e5705b28c.pibb)
- [ICP Docker and host machine](https://medium.com/techanic/docker-containers-ipc-using-sockets-part-1-2ee90885602c)
- [stackoverflow connection](https://stackoverflow.com/questions/42263167/read-and-write-from-unix-socket-connection-with-python)
- [Python function redifintion not error](https://stackoverflow.com/questions/23154893/python-why-redefinition-of-a-function-is-not-an-error-is-there-a-hackish-way-t)
- [Python exec vs eval](https://medium.com/@brusooo27/python-exec-vs-eval-ea949931ee8f)
- [Docker SDK for PYTHON](https://docker-py.readthedocs.io/en/stable/containers.html)
- [Progress bar with rich](https://stackoverflow.com/questions/65896588/how-to-capture-docker-pull-status)
- [Catch exception raised by another thread](https://stackoverflow.com/questions/2829329/catch-a-threads-exception-in-the-caller-thread)
- [Docker exec](https://docs.docker.com/reference/cli/docker/container/exec/)
- [Docker forcefully remove container](https://labex.io/tutorials/docker-how-to-forcefully-remove-docker-container-418046)
- [Reduce Input Tokens](https://compresr.ai/blog/reduce-input-tokens-cut-llm-costs)
- [How swebench changed the way we test AI coders](https://www.youtube.com/watch?v=uamd4C7AFXo)
- [Nvidia NIM free API key](https://www.youtube.com/watch?v=Yp9oQYl2KoQ)
- [How to Force or Disable Tool Use](https://ai-tldr.dev/learn/llm-apis/function-calling/forcing-tool-use/)
- [Ai Coding Agent Guardrails](https://dev.to/shivang_4857/ai-codingagent-guardrailshow-i-stopped-mine-from-running-rm-rf-387p)
- [Python resources](https://docs.python.org/3/library/resource.html)

### AI Usage

AI tools were used as assistants during the development of this project:

- **Debugging:** Helped identify errors and suggest possible solutions.
- **English Proofreading:** Corrected grammar and improved the README's readability.
- **Concept Explanation:** Helped understand key concepts such as MBPP, SWE-bench, Sandbox, MCP, and Code Agents.

## System architecture

Agent Smith is organized as an orchestrator, an isolated execution sandbox, and one or more MCP servers.

```text
LLM provider
     │  prompt + provider tool schemas
     ▼
Orchestrator / Agent loop

     │  extracted Python code
     ▼
Docker sandbox ── Unix socket IPC ── Host MCP bridge
     │                                      │
     │                                      ▼
     │                              MCP server (stdio or HTTP)
     │                                      │
     └──────── tool request/result ─────────┘
                                             │
                                             ▼
                                  Docker task / repository
```

The main implementation components are:

- **Orchestrator:** [`orchestrator/orchestrator.py`](orchestrator/orchestrator.py) loads the benchmark task, initializes the model and sandbox, executes the agent loop, and writes a structured solution/result file.
- **Benchmark entry points:** [`agent_mbpp.py`](orchestrator/agent_mbpp.py) and [`agent_swebench.py`](orchestrator/agent_swebench.py) select the MBPP or SWE-bench agent.
- **LLM providers and prompts:** [`orchestrator/utils/llm_loader.py`](orchestrator/utils/llm_loader.py) and [`orchestrator/utils/system_prompt.py`](orchestrator/utils/system_prompt.py) build provider requests, native tool schemas, and dynamically discovered MCP tool documentation.
- **Sandbox:** [`sandbox/app.py`](sandbox/app.py) performs validation and runs untrusted code in Docker.
- **MCP servers:** [`mcp_tools_mbpp.py`](mcp_tools_mbpp.py) exposes MBPP test execution; [`mcp_tools_swebench.py`](mcp_tools_swebench.py) exposes repository and test operations.

The two benchmark paths share the same orchestration and sandbox mechanisms. MBPP uses a general Python container and `run_tests`; SWE-bench uses the task-specific Docker image and repository tools.

## Agent loop explanation

The loop implements a **Thought → Code → Observation** cycle:

1. The orchestrator builds a system prompt containing the benchmark instructions and a dynamically generated manual of discovered MCP tools.
2. The model generates one executable Python action inside `<code>...</code>`. [`orchestrator/utils/code_extractor.py`](orchestrator/utils/code_extractor.py) extracts this code; it also accepts some native provider tool calls and converts them into Python calls.
3. The orchestrator sends the code to `Sandbox.execute()`.
4. The sandbox statically validates imports, optionally audits runtime imports, executes the code in Docker, and returns stdout, stderr, and status as an observation.
5. The observation becomes the next model prompt. Native provider tool calls are also converted to executable wrappers and run through the MCP bridge.
6. The loop repeats until `final_answer(answer)` is called or the iteration limit is reached.

MBPP defaults to 10 iterations; SWE-bench defaults to 30 iterations. The configured limit is capped at the benchmark default. Each step records its model output, sandbox input/output, token usage, request time, retry count, and cumulative success metrics in the result file.

`final_answer` is injected directly by the sandbox and is not an MCP tool. It raises `FinalAnswer`, which stops the orchestrator loop and supplies the complete MBPP source or the SWE-bench Git patch. `KeyboardInterrupt` and `SystemExit` are not swallowed.

## Sandbox design

[`sandbox/models.py`](sandbox/models.py) defines the Pydantic `SandboxConfig`:

- Default authorized imports: standard-library modules such as `math`, `collections`, `itertools`, `re`, `json`, `typing`, `functools`, `operator`, `heapq`, `bisect`, `copy`, `string`, `random`, `datetime`, `array`, and `cmath`.
- Allowed directories: `/testbed` and `/tmp/agent` by default.
- Execution timeout: 30 seconds by default.
- Memory limit: 512 MB by default.

Before Docker execution, [`sandbox/app.py`](sandbox/app.py) parses generated code with `ast.parse()` and an AST visitor checks every import against the allowlist. [`sandbox/sandbox_test.py`](sandbox/sandbox_test.py) then performs a second runtime import audit in a separate Docker container. Both static and runtime imports must be authorized.

The execution container is isolated with:

- `--network=none` to disable network access.
- `--cap-drop=ALL` and `--security-opt=no-new-privileges` to remove Linux capabilities and privilege escalation paths.
- `--pids-limit=64` and memory plus swap limits to bound resources.
- `--ipc=private` to separate IPC namespaces.
- Allowed directories mounted into the container; the task workdir is `/testbed`.

For runtime communication, generated code receives a restricted builtin namespace and dynamically generated MCP wrappers. The wrappers call `send_request()` over a Unix-domain socket mounted into Docker. The host-side socket handler forwards requests to the selected MCP server and returns the serialized result. Tool execution is therefore outside the sandbox namespace, while imports, builtins, filesystem directories, timeout, and memory remain sandbox constraints.

The Docker bridge is implemented in [`sandbox/script.py`](sandbox/script.py) and [`sandbox/utils.py`](sandbox/utils.py). A timeout exit or a 137/124 status is converted into a sandbox observation so the agent can continue or stop safely.

## Tool implementation details

Both MCP server implementations use FastMCP and support stdio plus streamable HTTP transports.

### MCP discovery and wrappers

- [`sandbox/client_cli.py`](sandbox/client_cli.py) starts an MCP server from a stdio command, initializes a session, lists its tools, and calls tools.
- [`sandbox/client_http.py`](sandbox/client_http.py) provides equivalent discovery and calls through a streamable HTTP endpoint.
- [`sandbox/utils.py`](sandbox/utils.py) converts each discovered MCP schema into a Python function such as `read_file(...)`. Each wrapper sends a name and argument dictionary over the Unix socket.
- [`orchestrator/utils/system_prompt.py`](orchestrator/utils/system_prompt.py) renders discovered tool names, descriptions, and JSON parameter schemas into the LLM manual dynamically.

This means tool availability changes with the connected MCP server, but `final_answer` remains a sandbox-provided function.

### MBPP tools

[`mcp_tools_mbpp.py`](mcp_tools_mbpp.py) exposes:

- `run_tests(code, tests)` — wraps candidate source and assertion strings in a Python runner, executes them in the sandbox container, and returns success plus captured assertion results or errors.

### SWE-bench tools

[`mcp_tools_swebench.py`](mcp_tools_swebench.py) exposes repository tools that execute inside the task container:

- `read_file(filepath, start_line, end_line)` — returns 1-based, inclusive line slices.
- `edit_file(filepath, old_str, new_str)` — replaces an exact string in a file.
- `list_files(directory, pattern)` — lists matching workspace paths.
- `search_code(pattern, file_pattern)` — searches text and formats matches as `path:line content`.
- `search_function_or_class_definition_in_code(name)` — searches function and class definitions.
- `find_references(name, file_path, line)` — finds symbol references using AST and source context.
- `run_tests()` — executes the benchmark's configured evaluation script.
- `get_patch()` — returns `git diff HEAD` for the repository.
- `run_command(command, workdir)` — executes a shell command with `/bin/bash -lc` in an allowed directory.

File-oriented tools validate paths against the allowed directories recorded in `data.json` before accessing the container. Commands and patches operate against `/testbed` or the configured task workdir. MCP tool failures are serialized back to the agent as output or error observations, allowing the next loop iteration to adapt.

## Benchmark Results and Analysis

We evaluated five LLMs from three providers (NVIDIA, Groq and OpenRouter)
on two coding benchmarks: SWE-bench and MBPP.

### Results

#### SWE-bench

We used the `django__django-13363` task to evaluate the models'
ability to explore repositories, identify bugs and implement fixes.

| Model | Result | Iterations | Time (s) |
|---|---|---:|---:|
| Nemotron 3.5 Super VL 120B | Pass | 24 | 92.42 |
| GPT-OSS 120B | Fail | 30 | 354.81 |
| GPT-OSS 20B | Fail | 30 | 245.10 |
| Nemotron 3 Ultra 550B | Sometimes | 30 | 167.91 |
| LFM 3.1 1.7B | Fail | 30 | 197.86 |

Nemotron 3.5 Super VL 120B was the only model to successfully
complete the SWE-bench task. Other models struggled mainly with
transitioning from repository exploration to code modification
and finalization.

#### MBPP

We used task 65, a mathematical programming problem.

| Model | Result | Iterations |
|---|---|---:|
| Nemotron 3.5 Super VL 120B | Pass | 3 |
| GPT-OSS 120B | Pass | 2 |
| GPT-OSS 20B | Pass | 3 |
| LFM 3.1 1.7B | Fail | 10 |
| Nemotron 3 Ultra 550B | Fail | 10 |

GPT-OSS 120B and Nemotron 3.5 Super VL 120B demonstrated the
best results on MBPP. This shows that models can perform
differently depending on the complexity and nature of the task.

### Ablation Study

We improved our system prompt through three iterations:

- **Initial version:** The model explored the repository but never modified files.
- **Update 1.0:** The model started editing files but incorrectly called
  `final_answer()` in some cases.
- **Update 2.0:** The model correctly retrieved the patch using
  `get_patch()` and submitted it through `final_answer()`.

This demonstrated how important clear tool documentation and
precise system prompts are for agent reliability.

### Conclusion

We selected different models depending on the benchmark:

- **SWE-bench:** Nemotron 3.5 Super VL 120B, due to its ability
  to explore repositories, modify code and correctly finalize solutions.
- **MBPP:** GPT-OSS 120B, because it solved the task in only
  two iterations.

Our experiments showed that a good coding model is not
necessarily a good autonomous coding agent. Tool usage,
repository exploration and iteration management are equally important.

## MODELS

```
api_url: https://api.groq.com/openai/v1/chat/completions
models_name: [ openai/gpt-oss-20b ]
```
```
api_url: https://openrouter.ai/api/v1/chat/completions
models_name: [ liquid/lfm-3-1.7b:free ]
```
```
api_url: https://integrate.api.nvidia.com/v1/chat/completions
models_name: [ openai/gpt-oss-20b ]
```
```
api_url: https://api.cohere.com/v2/chat
models_name: [ command-a-plus-05-2026 ]
```
```
api_url: https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model_name}
models_name: [ @cf/meta/llama-3.1-8b-instruct ]
```


## BEST MODEL
- nvidia/nemotron-3.5-super-vl-120b-a12b: works best for swebench task provided by nvidia (url: https://integrate.api.nvidia.com/v1/chat/completions)
- openai/gpt-oss-20b: works best for mbpp task provided by groq (url: https://api.groq.com/openai/v1/chat/completions)
