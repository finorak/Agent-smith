import os
import time
from typing import Any

import requests


class CloudflareModel:
    model = "@cf/meta/llama-3.1-8b-instruct"
    api_url = ""


class Cloudflare_LLM:
    def __init__(self, model: str = "@cf/meta/llama-3.1-8b-instruct") -> None:
        self.model = CloudflareModel()
        self.model.model = model
        account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
        if not account_id:
            raise RuntimeError("CLOUDFLARE_ACCOUNT_ID must be set for Cloudflare")
        self.model.api_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
        self.history: list[dict[str, str]] = []
        self.answer: dict[str, Any] = {}
        self.retries = 0
        self.request_time_ms = 0.0

    def _keys(self) -> list[str]:
        raw = os.getenv("CLOUDFLARE_API_KEY", "") or os.getenv("CLOUDFLARE_API_KEYS", "")
        return list(dict.fromkeys(part.strip() for part in raw.replace(";", ",").split(",") if part.strip()))

    def interact(self, prompt: str, tools: list[dict[str, Any]] | None = None) -> None:
        del tools
        self.history.append({"role": "user", "content": prompt})
        keys = self._keys()
        retries = 0
        start = time.time()
        while True:
            if not keys:
                raise RuntimeError("No Cloudflare API key configured: set CLOUDFLARE_API_KEY or CLOUDFLARE_API_KEYS")
            response = requests.post(self.model.api_url,
                                     headers={"Authorization": f"Bearer {keys[retries % len(keys)]}", "Content-Type": "application/json"},
                                     json={"messages": self.history, "max_tokens": 4000}, timeout=60)
            status = response.status_code
            if status in (429, 401, 403):
                retries += 1
                if retries > max(3, len(keys) * 2):
                    raise RuntimeError(f"Cloudflare returned HTTP {status}: {response.text}")
                time.sleep(10 if status == 429 else 1)
                continue
            if status != 200:
                raise RuntimeError(f"Cloudflare returned HTTP {status}: {response.text}")
            payload = response.json()
            result = payload.get("result", payload)
            choices = result.get("choices") or []
            content = choices[0].get("message", {}).get("content", "") if choices else ""
            if not content:
                content = result.get("response", "")
            self.history.append({"role": "assistant", "content": content})
            usage = result.get("usage", {})
            self.answer = {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": usage.get("prompt_tokens", 0), "completion_tokens": usage.get("completion_tokens", usage.get("output_tokens", 0))}}
            break
        self.retries = retries
        self.request_time_ms = (time.time() - start) * 1000
