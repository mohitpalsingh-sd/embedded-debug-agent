"""Hosted tier: Anthropic Messages API.

Model IDs change; set EDA_CLOUD_MODEL in .env. Current IDs are listed at
https://docs.claude.com/en/docs/about-claude/models. The API key is read from
ANTHROPIC_API_KEY by the SDK and is never stored in this repository.
"""
from __future__ import annotations

from agent.llm.base import LLMResponse


class AnthropicClient:
    name = "anthropic"

    def __init__(self, model: str, temperature: float = 0.0):
        from anthropic import Anthropic  # imported lazily so tests need no SDK

        self.client = Anthropic()
        self.model = model
        self.temperature = temperature

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> LLMResponse:
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=self.temperature,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            text=text,
            model=self.model,
            input_tokens=getattr(usage, "input_tokens", None),
            output_tokens=getattr(usage, "output_tokens", None),
        )
