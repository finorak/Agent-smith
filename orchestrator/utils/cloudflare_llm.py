import os
import time
from typing import Any

import requests


class CloudflareModel:
    """Container for the Cloudflare model configuration.

    Holds the model identifier and the API endpoint URL that are used
    when sending inference requests to the Cloudflare Workers AI API.
    """

    model = "@cf/meta/llama-3.1-8b-instruct"
    api_url = ""


class Cloudflare_LLM:
    """Client for interacting with the Cloudflare Workers AI LLM API.

    This class manages conversation history, API credentials (keys and
    account IDs), retry logic, and usage reporting for chat-style
    completions. Credentials and account IDs are read from environment
    variables and are expected to be paired one-to-one.
    """

    def __init__(self, model: str = "@cf/meta/llama-3.1-8b-instruct") -> None:
        """Initialize the LLM client.

        Args:
            model: The Cloudflare model identifier to use for inference.
                Defaults to the Llama 3.1 8B instruct model.
        """
        self.model = CloudflareModel()
        self.model.model = model
        self.history: list[dict[str, str]] = []
        self.answer: dict[str, Any] = {}
        self.retries = 0
        self.request_time_ms = 0.0

    def _accounts(self) -> list[str]:
        """Return the configured Cloudflare account IDs.

        Reads either ``CLOUDFLARE_ACCOUNT_ID`` or ``CLOUDFLARE_ACCOUNT_IDS``
        from the environment, splits the value on commas or semicolons,
        strips whitespace, removes empty entries, and de-duplicates the
        result while preserving order.

        Returns:
            A list of unique, non-empty Cloudflare account IDs.
        """
        raw = os.getenv("CLOUDFLARE_ACCOUNT_ID", "") or os.getenv(
            "CLOUDFLARE_ACCOUNT_IDS", "")
        return list(dict.fromkeys(part.strip()
                    for part in raw.replace(
                        ";", ",").split(",") if part.strip()))

    def _keys(self) -> list[str]:
        """Return the configured Cloudflare API keys.

        Reads either ``CLOUDFLARE_API_KEY`` or ``CLOUDFLARE_API_KEYS``
        from the environment, splits the value on commas or semicolons,
        strips whitespace, removes empty entries, and de-duplicates the
        result while preserving order.

        Returns:
            A list of unique, non-empty Cloudflare API keys.
        """
        raw = os.getenv("CLOUDFLARE_API_KEY", "") or os.getenv(
            "CLOUDFLARE_API_KEYS", "")
        return list(dict.fromkeys(part.strip()
                    for part in raw.replace(
                        ";", ",").split(",") if part.strip()))

    def interact(
            self,
            prompt: str,
            tools: list[dict[str, Any]] | None = None) -> None:
        """Send a prompt to the Cloudflare LLM and record the response.

        Appends the user prompt to the conversation history, then sends the
        full history to the Cloudflare Workers AI endpoint. On authentication
        or rate-limit errors (HTTP 401/403/429) the client rotates through the
        configured keys/accounts and retries with a delay. The assistant's
        reply is appended to the history, and usage metadata plus retry and
        timing information are stored on the instance.

        Args:
            prompt: The user message to send to the model.
            tools: Reserved for future tool-calling support; currently
                ignored.

        Raises:
            RuntimeError: If no API key or account ID is configured, if the
                key and account ID counts do not match, if retries are
                exhausted, or if the API returns a non-success status.
        """
        del tools
        self.history.append({"role": "user", "content": prompt})
        keys = self._keys()
        account_ids = self._accounts()
        retries = 0
        key_index = 0
        start = time.time()
        while True:
            if not keys:
                raise RuntimeError("No Cloudflare API key"
                                   " configured: set CLOUDFLARE_API_KEY"
                                   " or CLOUDFLARE_API_KEYS")
            if not account_ids:
                raise RuntimeError("No Cloudflare account id"
                                   " configured: set CLOUDFLARE_ACCOUNT_ID"
                                   " or CLOUDFLARE_ACCOUNT_IDS")
            if len(account_ids) != len(keys):
                raise RuntimeError("CLOUDFLARE_API_KEY and "
                                   "CLOUDFLARE_ACCOUNT_ID should have "
                                   "the same length")
            self.model.api_url = ("https://api.cloudflare.com/client/v4/"
                                  f"accounts/{account_ids[key_index % len(keys)]}/ai/run/{self.model.model}")
            response = requests.post(self.model.api_url,
                                     headers={"Authorization": f"Bearer {keys[key_index % len(keys)]}", "Content-Type": "application/json"},  # noqa: E501
                                     json={"messages": self.history,
                                           "max_tokens": 4000},
                                     timeout=60)
            status = response.status_code
            if status in (429, 401, 403) and len(keys) > 1:
                key_index = (key_index + 1) % len(keys)
            if status in (429, 401, 403):
                retries += 1
                if retries > max(3, len(keys) * 2):
                    raise RuntimeError(
                        f"Cloudflare returned HTTP {status}: {response.text}")
                time.sleep(10 if status == 429 else 1)
                continue
            if status != 200:
                raise RuntimeError(
                    f"Cloudflare returned HTTP {status}: {response.text}")
            payload = response.json()
            result = payload.get("result", payload)
            choices = result.get("choices") or []
            content = choices[0].get(
                "message", {}).get("content", "") if choices else ""
            if not content:
                content = result.get("response", "")
            self.history.append(
                {"role": "assistant", "content": content})
            usage = result.get("usage", {})
            self.answer = {
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": usage.get("prompt_tokens", 0),
                          "completion_tokens": usage.get(
                            "completion_tokens",
                            usage.get("output_tokens", 0))}}
            break
        self.retries = retries
        self.request_time_ms = (time.time() - start) * 1000
