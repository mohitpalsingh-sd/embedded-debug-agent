"""Minimal LLM client interface. Every tier implements complete(); nothing else leaks out."""
from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel


class LLMResponse(BaseModel):
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMClient(Protocol):
    name: str

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> LLMResponse: ...
