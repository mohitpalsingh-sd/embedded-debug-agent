"""Hosted tier: Anthropic Messages API.

Model IDs change; set EDA_CLOUD_MODEL in .env. Current IDs are listed at
https://docs.claude.com/en/docs/about-claude/models. The API key is read from
ANTHROPIC_API_KEY by the SDK and is never stored in this repository.

No sampling parameters. Anthropic's Python SDK 1.0 (August 2026) removed temperature, top_p and
top_k from messages.create(), and the newest API version rejects them even at their defaults. The
cloud tier therefore always runs at the provider's default sampling: it cannot be pinned to
temperature 0 the way the local tier can, which the deployment study reports as a finding.

Thinking. Current models think adaptively by default. Thinking tokens count against max_tokens
and are billed as output tokens, so this client raises the token cap to at least
EDA_CLOUD_MAX_TOKENS (default 8000) to avoid truncating the JSON reply. EDA_CLOUD_EFFORT, if set
(for example "low"), is sent as output_config.effort; leave it unset to use the provider default.
"""
from __future__ import annotations

from agent.llm.base import LLMResponse


class AnthropicClient:
    name = "anthropic"

    def __init__(self, model: str, temperature: float = 0.0, min_max_tokens: int = 8000, effort: str | None = None):
        from anthropic import Anthropic  # imported lazily so tests need no SDK

        self.client = Anthropic()
        self.model = model
        self.temperature = temperature  # recorded for reference only; never sent (see module docstring)
        self.min_max_tokens = min_max_tokens
        self.effort = effort

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> LLMResponse:
        kwargs = {
            "model": self.model,
            "max_tokens": max(max_tokens, self.min_max_tokens),
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        resp = self.client.messages.create(**kwargs)
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            text=text,
            model=self.model,
            input_tokens=getattr(usage, "input_tokens", None),
            output_tokens=getattr(usage, "output_tokens", None),
        )
