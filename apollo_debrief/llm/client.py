"""LLM client: send one prompt to the local LLM server and return its answer.

Knows nothing about facts or reports. The rest of the program depends only on `LlmClient`, so the tests
can use a mock (tests/mock_llm.py) and the server can be changed in .env.
"""

import http.client
import json
import urllib.error
import urllib.request
from typing import Protocol

from apollo_debrief.config_models import LlmConfig, LlmSettings


class LlmError(Exception):
    """No usable answer: the server cannot be reached, is too slow, or sent an error or an incomplete answer."""


class LlmClient(Protocol):
    model: str  # for the report's metadata

    def complete(self, system: str, user: str, seed: int | None = None) -> str:
        """The answer to one prompt, never empty. seed=None: the seed in the config. Raises LlmError."""
        ...


class OpenAiCompatibleClient:
    """For any server with an OpenAI-compatible API (LM Studio, Ollama, llama.cpp)."""

    def __init__(self, settings: LlmSettings, config: LlmConfig):
        self.model = settings.model
        self._url = settings.base_url.rstrip("/") + "/chat/completions"
        self._api_key = settings.api_key
        self._config = config
        # ProxyHandler({}): ignore the system's proxy settings, game data must go straight to the server
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def complete(self, system: str, user: str, seed: int | None = None) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self._config.temperature,
            "max_tokens": self._config.max_tokens,
            "seed": self._config.seed if seed is None else seed,
            "stream": False,
        }
        if self._config.reasoning_effort is not None:
            body["reasoning_effort"] = self._config.reasoning_effort
        return self._answer(self._post(body))

    def _post(self, body: dict) -> bytes:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key.get_secret_value()}"
        request = urllib.request.Request(self._url, json.dumps(body).encode(), headers, method="POST")
        try:
            with self._opener.open(request, timeout=self._config.timeout_seconds) as response:
                return response.read()
        except urllib.error.HTTPError as e:  # the server's own text is left out: it may repeat the prompt
            with e:
                raise LlmError(f"the LLM server answered with HTTP {e.code} ({self._url})") from None
        except (OSError, http.client.HTTPException) as e:
            reason = getattr(e, "reason", e)  # URLError wraps the real problem
            if isinstance(reason, TimeoutError):
                raise LlmError(f"the LLM server did not answer in {self._config.timeout_seconds:g} seconds") from e
            raise LlmError(f"the LLM server cannot be reached at {self._url} ({reason})") from e

    def _answer(self, raw: bytes) -> str:
        try:
            choice = json.loads(raw)["choices"][0]
            text, finish_reason = choice["message"]["content"], choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise LlmError("the LLM server sent an answer in an unknown format") from None
        if finish_reason == "length":
            raise LlmError(f"the LLM's answer was cut off at {self._config.max_tokens} tokens "
                           "(llm.max_tokens; thinking counts too, see llm.reasoning_effort)")
        if not isinstance(text, str) or not text.strip():
            raise LlmError("the LLM sent an empty answer")
        return text.strip()
