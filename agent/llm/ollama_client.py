"""Self-hosted tier: an open-weight quantized model served by Ollama on the host.

Set EDA_LOCAL_MODEL (for example llama3.1:8b or qwen2.5:7b-instruct) and, if Ollama
runs on another machine, OLLAMA_HOST. format="json" makes the model emit JSON only.
"""
from __future__ import annotations

from agent.llm.base import LLMResponse


class OllamaClient:
    name = "ollama"

    def __init__(self, model: str, host: str | None = None, temperature: float = 0.0):
        import ollama  # imported lazily so tests need no server

        self.client = ollama.Client(host=host) if host else ollama.Client()
        self.model = model
        self.temperature = temperature

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> LLMResponse:
        r = self.client.chat(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            format="json",
            options={"temperature": self.temperature, "num_predict": max_tokens},
        )
        msg = r["message"] if isinstance(r, dict) else r.message
        text = msg["content"] if isinstance(msg, dict) else msg.content
        get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k, None))
        return LLMResponse(text=text, model=self.model, input_tokens=get("prompt_eval_count"), output_tokens=get("eval_count"))
