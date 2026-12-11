import os
import time
from typing import Any

import requests


class CohereModel:
    """Container for the Cohere model configuration.

    Holds the model identifier and the API endpoint URL used when sending
    chat requests to the Cohere API.
    """

    model = "command-a-plus-05-2026"
    api_url = "https://api.cohere.com/v2/chat"


class Cohere_LLM:
    """Client for interacting with the Cohere chat completion API.

    Manages conversation history, API credentials, retry logic, and usage
    reporting for chat-style completions. Credentials are read from
    environment variables and may contain multiple comma- or
    semicolon-separated keys, which are rotated on authentication or
    rate-limit failures.
    """

    def __init__(self, model: str = "command-a-plus-05-2026") -> None:
        """Initialize the Cohere LLM client.

        Args:
            model: The Cohere model identifier to use for chat completions.
                Defaults to ``command-a-plus-05-2026``.
        """
        self.model = CohereModel()
        self.model.model = model
        self.history: list[dict[str, str]] = []
        self.answer: dict[str, Any] = {}
        self.retries = 0
        self.request_time_ms = 0.0

    def _keys(self) -> list[str]:
        """Return the configured Cohere API keys.

        Reads either ``COHERE_API_KEY`` or ``COHERE_API_KEYS`` from the
        environment, splits the value on commas or semicolons, strips
        whitespace, removes empty entries, and de-duplicates the result
        while preserving order.

        Returns:
            A list of unique, non-empty Cohere API keys.
        """
        raw = os.getenv("COHERE_API_KEY", "") or os.getenv(
            "COHERE_API_KEYS", "")
        return list(dict.fromkeys(part.strip() for part in raw.replace(
            ";", ",").split(",") if part.strip()))

    def interact(self, prompt: str,
                 tools: list[dict[str, Any]] | None = None) -> None:
        """Send a prompt to the Cohere LLM and record the response.

        Appends the user prompt to the conversation history, then sends the
        full history to the Cohere chat endpoint. On authentication or
        rate-limit errors (HTTP 401/403/429) the client rotates through the
        configured keys and retries with a delay. The assistant's reply is
        appended to the history, and usage metadata plus retry and timing
        information are stored on the instance.

        Args:
            prompt: The user message to send to the model.
            tools: Reserved for future tool-calling support; currently
                ignored.

        Raises:
            RuntimeError: If no API key is configured, if retries are
                exhausted, or if the API returns a non-success status.
        """
        del tools
        self.history.append({"role": "user", "content": prompt})
        keys = self._keys()
        retries = 0
        key_index = 0
        start = time.time()
        while True:
            if not keys:
                raise RuntimeError(
                    "No Cohere API key configured: set"
                    "COHERE_API_KEY or COHERE_API_KEYS")
            data = {"model": self.model.model, "messages": self.history,
                    "max_tokens": 4000}
            response = requests.post(
                self.model.api_url,
                headers={"Authorization": f"Bearer {
                    {keys[key_index % len(keys)]}}",
                    "Content-Type": "application/json"}, json=data, timeout=60)  # type-ignore [arg-type]  # noqa: 501
            status = response.status_code
            if status in (429, 401, 403) and len(keys) > 1:
                key_index = (key_index + 1) % len(keys)
            if status in (429, 401, 403):
                retries += 1
                if retries > max(3, len(keys) * 2):
                    raise RuntimeError(f"Cohere returned HTTP {status}: {
                        response.text}")
                time.sleep(10 if status == 429 else 1)
                continue
            if status != 200:
                raise RuntimeError(
                    f"Cohere returned HTTP {status}: {response.text}")
            payload = response.json()
            text_parts = [item.get("text", "")
                          for item in payload.get(
                            "message", {}).get(
                                "content", [])
                          if item.get("type") == "text"]
            content = "".join(text_parts)
            self.history.append({"role": "assistant", "content": content})
            usage = payload.get("usage", {}).get("tokens", {})
            self.answer = {"choices": [{"message": {"content": content}}],
                           "usage": {
                            "prompt_tokens": usage.get(
                                "input_tokens", 0),
                            "completion_tokens": usage.get(
                                    "output_tokens", 0)}}
            break
        self.retries = retries
        self.request_time_ms = (time.time() - start) * 1000
