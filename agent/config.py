"""Settings from environment (.env) and config/. No credential is ever read from the repository."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

from agent.schemas import Tier

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseModel):
    cloud_model: str = os.getenv("EDA_CLOUD_MODEL", "claude-sonnet-5-5")
    local_model: str = os.getenv("EDA_LOCAL_MODEL", "llama3.1:8b")
    ollama_host: str | None = os.getenv("OLLAMA_HOST") or None
    capability_map: Path = Path(os.getenv("EDA_CAPABILITY_MAP", ROOT / "config" / "capability_map.yaml"))
    memory_path: Path = Path(os.getenv("EDA_MEMORY_PATH", ROOT / "runs" / "memory.json"))
    runs_dir: Path = Path(os.getenv("EDA_RUNS_DIR", ROOT / "runs"))
    prompts_dir: Path = ROOT / "prompts"
    triage_prompt: str = os.getenv("EDA_TRIAGE_PROMPT", "v1")


def make_llm_factory(settings: Settings, mock: bool = False, mock_fail_first: bool = False):
    """Returns tier -> client. One place to swap models for the deployment study."""
    if mock:
        from agent.llm.mock_client import MockClient

        shared = MockClient(fail_first=mock_fail_first)
        return lambda tier: shared

    def factory(tier: Tier):
        if tier == Tier.CLOUD:
            from agent.llm.anthropic_client import AnthropicClient

            return AnthropicClient(settings.cloud_model)
        from agent.llm.ollama_client import OllamaClient

        return OllamaClient(settings.local_model, settings.ollama_host)

    return factory
