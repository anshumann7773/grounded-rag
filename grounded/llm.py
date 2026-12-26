"""The language model that writes the answer: Claude, OpenAI, or anything that speaks OpenAI's API.

Every client does one thing: stream JSON that follows a schema.
"""

import json
import os
from collections.abc import Iterator

import httpx


class ModelError(RuntimeError):
    """The model could not be reached, or gave no usable answer."""


class Claude:
    def __init__(self, model: str = "claude-sonnet-5-6"):
        import anthropic

        self.model, self.errors = model, anthropic.APIError
        self.client = anthropic.Anthropic()

    def stream(self, system: str, user: str, schema: dict) -> Iterator[str]:
        try:
            with self.client.messages.stream(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            ) as stream:
                yield from stream.text_stream
                reason = stream.get_final_message().stop_reason
        except self.errors as error:
            raise ModelError(f"Claude: {error}") from error
        if reason != "end_turn":
            raise ModelError(f"Claude stopped early: {reason}")


class OpenAICompatible:
    """OpenAI itself, Ollama, llama.cpp, vLLM, or a gateway in front of them."""

    def __init__(self, base_url: str, model: str, api_key: str = "", options: dict | None = None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model, self.api_key, self.options = model, api_key, options or {}

    def stream(self, system: str, user: str, schema: dict) -> Iterator[str]:
        body = {
            "model": self.model,
            "stream": True,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
            **self.options,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        reason = None
        try:
            with httpx.stream("POST", self.url, json=body, headers=headers, timeout=httpx.Timeout(600, connect=5)) as r:
                if r.status_code != 200:
                    raise ModelError(
                        f"{self.model} answered {r.status_code}: {r.read().decode(errors='replace')[:300]}"
                    )
                for line in r.iter_lines():
                    if not line.startswith("data:") or line.endswith("[DONE]"):
                        continue
                    try:
                        data = json.loads(line[5:])
                        error, choices = data.get("error"), data.get("choices") or [{}]
                    except (ValueError, AttributeError):
                        raise ModelError(f"{self.model} sent something unreadable: {line[:300]}") from None
                    if error:
                        message = error.get("message") if isinstance(error, dict) else error
                        raise ModelError(f"{self.model} failed: {message}")
                    reason = choices[0].get("finish_reason") or reason
                    if text := (choices[0].get("delta") or {}).get("content"):
                        yield text
        except httpx.HTTPError as error:
            raise ModelError(f"Can't reach the model at {self.url}: {error}") from error
        if reason not in (None, "stop"):
            raise ModelError(f"{self.model} stopped early: {reason}")


def from_environment():
    """Pick the model from the settings: GROUNDED_LLM is claude, openai, or local (the default)."""
    kind = os.environ.get("GROUNDED_LLM") or ("claude" if os.environ.get("ANTHROPIC_API_KEY") else "local")
    model = os.environ.get("GROUNDED_LLM_MODEL", "")
    if kind == "claude":
        return Claude(model or "claude-sonnet-5-6")
    if kind == "openai":
        key = os.environ.get("OPENAI_API_KEY", "")
        return OpenAICompatible("https://api.openai.com/v1", model or "gpt-6-luna", key)
    if kind == "local":
        url = os.environ.get("GROUNDED_LLM_URL", "http://localhost:11434/v1")
        options = {"temperature": 0, "reasoning_effort": "none", "max_tokens": 1500}
        return OpenAICompatible(url, model or "qwen3.5:4b", os.environ.get("GROUNDED_LLM_KEY", ""), options)
    raise ValueError(f"GROUNDED_LLM must be claude, openai or local, not {kind!r}")
