import os
import sys
import json
import time
from enum import Enum
from typing import Any, Type

import requests


def _function_tool(name: str, description: str,
                   parameters: dict[str, Any]) -> dict[str, Any]:
    """Build an OpenAI-style function tool schema.

    Args:
        name: The function name exposed to the model.
        description: A human-readable description of what the function does.
        parameters: A JSON Schema object describing the function parameters.

    Returns:
        A dictionary in the form ``{"type": "function", "function": {...}}``
        suitable for inclusion in a chat completion ``tools`` list.
    """
    return {"type": "function", "function": {"name": name,
            "description": description, "parameters": parameters}}


MBPP_TOOLS = [_function_tool(
    "run_tests",
    "Run a candidate solution against the given test assertions.",
    {"type": "object", "properties": {
        "code": {"type": "string", "description": "The candidate Python solution."},  # noqa: E501
        "tests": {"type": "array", "items": {"type": "string"}, "description": "Test assertions to run."}},  # noqa: E501
     "required": ["code", "tests"], "additionalProperties": False},
)]

SWEBENCH_TOOLS = [
    _function_tool("read_file", "Read a range of lines from a file.", {"type":"object","properties":{"filepath":{"type":"string"},"start_line":{"type":"integer"},"end_line":{"type":"integer"}},"required":["filepath","start_line","end_line"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("edit_file", "Replace an exact string in a file.", {"type":"object","properties":{"filepath":{"type":"string"},"old_str":{"type":"string"},"new_str":{"type":"string"}},"required":["filepath","old_str","new_str"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("list_files", "List files in a directory matching a glob patter.", {"type":"object","properties":{"directory":{"type":"string"},"pattern":{"type":"string"}},"required":["directory","pattern"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("search_code", "Search code using a regex and file glob.", {"type":"object","properties":{"pattern":{"type":"string"},"file_pattern":{"type":"string"}},"required":["pattern","file_pattern"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("search_function_or_class_definition_in_code", "Find a function or class definition.", {"type":"object","properties":{"name":{"type":"string"}},"required":["name"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("find_references", "Find usages of a symbol.", {"type":"object","properties":{"name":{"type":"string"},"filepath":{"type":"string"},"line":{"type":"integer"}},"required":["name","filepath","line"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("run_tests", "Execute the SWE-bench evaluation script.", {"type":"object","properties":{},"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("run_command", "Run a shell command in a working directory.", {"type":"object","properties":{"command":{"type":"string"},"workdir":{"type":"string"}},"required":["command","workdir"],"additionalProperties":False}),  # noqa: E501, E231
    _function_tool("get_patch", "Retrieve the repository's current unified Git patch.", {"type":"object","properties":{},"additionalProperties":False}),  # noqa: E501, E231
]


def get_tools(benchmark: str) -> list[dict[str, Any]]:
    """Return the tool schemas for a given benchmark.

    Args:
        benchmark: The benchmark name, either ``"mbpp"`` or ``"swebench"``.

    Returns:
        The list of tool schema dictionaries appropriate for the benchmark.

    Raises:
        ValueError: If ``benchmark`` is not a supported benchmark name.
    """
    if benchmark == "mbpp":
        return MBPP_TOOLS
    if benchmark == "swebench":
        return SWEBENCH_TOOLS
    raise ValueError(f"Unsupported benchmark: {benchmark}")


def env_keys(*names: str) -> list[str]:
    """Collect and de-duplicate API keys from multiple environment variables.

    For each provided environment variable name, reads its value, splits it
    on commas or semicolons, strips whitespace, and drops empty entries.
    The combined list is de-duplicated while preserving order.

    Args:
        *names: One or more environment variable names to read.

    Returns:
        A list of unique, non-empty API key strings.
    """
    keys: list[str] = []
    for name in names:
        raw = os.getenv(name, "")
        if raw:
            keys.extend(
                part.strip() for part in raw.replace(
                    ";", ",").split(",") if part.strip())
    return list(dict.fromkeys(keys))


class Model:
    """Base class for LLM provider model configurations.

    Subclasses define the provider's ``api_url`` (and optionally ``model``)
    as class attributes.
    """
    pass


class Groq_Model(Model):
    """Model configuration for the Groq chat completions API."""

    api_url = "https://api.groq.com/openai/v1/chat/completions"


class OpenRouter_Model(Model):
    """Model configuration for the OpenRouter chat completions API."""

    api_url = "https://openrouter.ai/api/v1/chat/completions"


class Nvidia_Model(Model):
    """Model configuration for the NVIDIA integrate chat completions API."""

    api_url = "https://integrate.api.nvidia.com/v1/chat/completions"


class Llm7_Model(Model):
    """Model configuration for the LLM7 chat completions API."""

    api_url = "https://api.llm7.io/v1/chat/completions"


class Models(Enum):
    """Enumeration of the built-in provider model configurations."""

    GROQ = Groq_Model
    OPENROUTER = OpenRouter_Model
    NVIDIA = Nvidia_Model
    LLM7 = Llm7_Model


PROVIDER_KEYS = {
    Groq_Model.api_url: ("GROQ_API_KEY", "GROQ_API_KEYS"),
    OpenRouter_Model.api_url: ("OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"),
    Nvidia_Model.api_url: ("NVIDIA_API_KEY", "NVIDIA_API_KEYS"),
    Llm7_Model.api_url: ("LLM7_API_KEY", "LLM7_API_KEYS"),
}


class LLM:
    """Generic client for OpenAI-compatible chat completion providers.

    Handles conversation history, multi-key rotation, retry/backoff for
    transient and auth errors, payload-size recovery on HTTP 413, and
    reporting of usage, retry count, and request duration.
    """

    def __init__(self, model: Type[Model]) -> None:
        """Initialize the client for the given provider model class.

        Resolves API keys from provider-specific environment variables
        (based on the model class's ``api_url``), falling back to generic
        ``LLM_API_KEY`` / ``LLM_API_KEYS`` / ``API_KEY`` / ``API_KEYS``
        variables if none are found.

        Args:
            model: The provider model class (a subclass of :class:`Model`)
                whose class attributes describe the endpoint.
        """
        self.model = model
        self.history: list[dict[str, str]] = []
        self.answer: dict[str, Any] = {}
        self.retries = 0
        self.request_time_ms = 0.0
        self.log = False
        api_url = getattr(model, "api_url", "")
        self.api_keys = env_keys(*PROVIDER_KEYS.get(api_url, ()))
        if not self.api_keys:
            self.api_keys = env_keys(
                "LLM_API_KEY", "LLM_API_KEYS", "API_KEY", "API_KEYS")
        self._key_index = 0

    def _authorization_headers(self) -> dict[str, str]:
        """Build the authorization headers for the next request.

        Selects the current API key (by rotating index) and returns the
        bearer-token and content-type headers.

        Returns:
            A dictionary of HTTP headers including ``Authorization`` and
            ``Content-Type``.

        Raises:
            RuntimeError: If no API key is configured.
        """
        if not self.api_keys:
            raise RuntimeError(
                "No API key configured. Set the provider environment variable "
                "(for example OPENROUTER_API_KEY) or a comma-separated *"
                "_API_KEYS variable."
            )
        key = self.api_keys[self._key_index % len(self.api_keys)]
        return {"Authorization": f"Bearer {key}",
                "Content-Type": "application/json"}

    def interact(self, prompt: str, tools: list[dict[str, Any]]) -> None:
        """Send a prompt (with tools) to the model and record the reply.

        Appends the user prompt to the conversation history, then posts the
        history along with the provided tools to the provider endpoint. On
        network errors, authentication failures (401/403), or rate limits
        (429), the client rotates keys and retries with backoff. On HTTP
        413 it drops the oldest user turn (keeping at least the first two
        messages) to reduce payload size. On HTTP 400 it appends the error
        payload as a user message and retries. The assistant's reply is
        appended to the history, and the raw response, retry count, and
        request duration are stored on the instance.

        Args:
            prompt: The user message to send to the model.
            tools: The list of tool schemas to expose to the model.

        Raises:
            RuntimeError: If no key is available, retries are exhausted, or
                an unexpected/unsuccessful response is returned.
            ValueError: If a 413 occurs and only the system and task prompts
                remain in the history.
        """
        self.history.append({"role": "user", "content": prompt})
        retries = 0
        start = time.time()
        while True:
            data: dict[str, Any] = {
                "model": getattr(self.model, "model", ""),
                "messages": self.history,
                "tools": tools,
                "tool_choice": "auto",
                "parallel_tool_calls": True,
                "stop": ["</code>", "<end_code>", "</tool_call>"],
            }
            try:
                response = requests.post(getattr(self.model, "api_url", ""),
                                         headers=self._authorization_headers(),
                                         json=data, timeout=60)
            except requests.RequestException as error:
                retries += 1
                if retries > max(3, len(self.api_keys) * 2):
                    raise RuntimeError(
                        f"LLM provider request failed: {error}") from error
                time.sleep(min(2 * retries, 10))
                continue

            status = response.status_code
            if status in (429, 401, 403):
                retries += 1
                if len(self.api_keys) > 1:
                    self._key_index = (self._key_index + 1) % len(
                        self.api_keys)
                if retries > max(3, len(self.api_keys) * 2):
                    raise RuntimeError(
                        f"LLM provider returned HTTP {status}: {response.text}"
                        )
                time.sleep(10 if status == 429 else 1)
                continue
            if status == 413:
                if len(self.history) <= 2:
                    raise ValueError("The system prompt or task prompt is"
                                     " excessive")
                for index in range(len(self.history) - 1, 0, -1):
                    if self.history[index].get("role") == "user":
                        self.history.pop(index)
                        break
                retries += 1
                continue
            if status == 400:
                self.history.append({"role": "user", "content": json.dumps(
                                    response.json())})
                retries += 1
                continue
            if status != 200:
                raise RuntimeError(
                    f"LLM provider returned HTTP {status}: {response.text}")

            payload = response.json()
            choices = payload.get("choices")
            if not choices:
                raise RuntimeError(f"Unexpected LLM response: {payload}")
            message = choices[0].get("message", {})
            content = message.get("content") or ""
            self.history.append({"role": "assistant", "content": content})
            self.answer = payload
            break

        self.retries = retries
        self.request_time_ms = (time.time() - start) * 1000


def load_model(_model_name: str, _provider_url: str) -> Any:
    """Construct an LLM client for the given model and provider URL.

    Resolves the provider by matching ``_provider_url`` against the built-in
    provider configurations. Special-cases Cohere and Cloudflare endpoints
    by delegating to their dedicated client classes (imported lazily). Any
    other URL is treated as an OpenAI-compatible endpoint and wrapped in a
    dynamically created generic model class.

    Args:
        _model_name: The model identifier to use.
        _provider_url: The provider's chat completion endpoint URL.

    Returns:
        A ready-to-use LLM client instance (an :class:`LLM` or a
        provider-specific client).
    """
    for model in Models:
        if _provider_url == model.value.api_url:
            cls = model.value
            cls.model = _model_name  # type: ignore
            cls.api_url = _provider_url
            return LLM(cls)
    if _provider_url == "https://api.cohere.com/v2/chat":
        from .cohere_llm import Cohere_LLM
        return Cohere_LLM(_model_name)
    if _provider_url.startswith(
            "https://api.cloudflare.com/client/v4/accounts/"):
        from .cloudflare_llm import Cloudflare_LLM
        return Cloudflare_LLM(_model_name)
    generic_model = type("GenericOpenAICompatibleModel", (Model,), {
        "api_url": _provider_url,
        "model": _model_name,
    })
    return LLM(generic_model)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("usage: python llm_loader.py "
              "[model_name] [provider_url] [prompt_test]")
        sys.exit(1)
    llm = load_model(sys.argv[1], sys.argv[2])
    llm.interact(sys.argv[3], get_tools("mbpp"))
    print(llm.history[-1]["content"])
