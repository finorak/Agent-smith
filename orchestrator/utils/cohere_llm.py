import os
import time
from typing import Any

import requests


class CohereModel:
    model = "command-a-plus-05-2026"
    api_url = "https://api.cohere.com/v2/chat"


class Cohere_LLM:
    def __init__(self, model: str = "command-a-plus-05-2026") -> None:
        self.model = CohereModel()
        self.model.model = model
        self.history: list[dict[str, str]] = []
        self.answer: dict[str, Any] = {}
        self.retries = 0
        self.request_time_ms = 0.0

    def _keys(self) -> list[str]:
        raw = os.getenv("COHERE_API_KEY", "") or os.getenv("COHERE_API_KEYS", "")
        return list(dict.fromkeys(part.strip() for part in raw.replace(";", ",").split(",") if part.strip()))

    def interact(self, prompt: str, tools: list[dict[str, Any]] | None = None) -> None:
        del tools
        self.history.append({"role": "user", "content": prompt})
        keys = self._keys()
        retries = 0
        start = time.time()
        while True:
            if not keys:
                raise RuntimeError("No Cohere API key configured: set COHERE_API_KEY or COHERE_API_KEYS")
            data = {"model": self.model.model, "messages": self.history, "max_tokens": 4000}
            response = requests.post(self.model.api_url, headers={"Authorization": f"Bearer {keys[retries % len(keys)]}", "Content-Type": "application/json"}, json=data, timeout=60)
            status = response.status_code
            if status in (429, 401, 403):
                retries += 1
                if retries > max(3, len(keys) * 2):
                    raise RuntimeError(f"Cohere returned HTTP {status}: {response.text}")
                time.sleep(10 if status == 429 else 1)
                continue
            if status != 200:
                raise RuntimeError(f"Cohere returned HTTP {status}: {response.text}")
            payload = response.json()
            text_parts = [item.get("text", "") for item in payload.get("message", {}).get("content", []) if item.get("type") == "text"]
            content = "".join(text_parts)
            self.history.append({"role": "assistant", "content": content})
            usage = payload.get("usage", {}).get("tokens", {})
            self.answer = {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": usage.get("input_tokens", 0), "completion_tokens": usage.get("output_tokens", 0)}}
            break
        self.retries = retries
        self.request_time_ms = (time.time() - start) * 1000
