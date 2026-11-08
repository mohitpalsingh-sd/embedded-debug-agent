"""SubAgent: one prompt file, one output schema, one job.

Routing goes through the decision model; output is validated against the
schema; a malformed reply gets one retry with the validation error attached,
and a local failure escalates to cloud when policy allows.
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ValidationError

from agent.decision import DecisionModel
from agent.llm.base import LLMClient
from agent.schemas import CallRecord, Tier


class NoValidOutput(RuntimeError):
    """No attempt produced output that fits the schema. Carries the last raw reply so a failure can be
    read and quoted, not just counted (added after llama3.2:3b failed with "10 validation errors")."""

    def __init__(self, message: str, attempts: int, last_reply: str):
        super().__init__(message)
        self.attempts = attempts
        self.last_reply = last_reply


FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> dict:
    m = FENCE_RE.search(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start : end + 1])


class SubAgent:
    name: str = "base"
    schema: type[BaseModel] = BaseModel
    prompt_version: str = "v1"

    def __init__(self, llm_factory: Callable[[Tier], LLMClient], decision: DecisionModel, prompts_dir: str | Path = "prompts",
                 prompt_version: str | None = None):
        self.llm_factory = llm_factory
        self.decision = decision
        self.prompts_dir = Path(prompts_dir)
        if prompt_version:
            self.prompt_version = prompt_version

    def check(self, obj: BaseModel) -> None:
        """Checks beyond the schema (for example, that a fix's edits match the real files). Raise ValueError to retry."""
        return None

    def system_prompt(self) -> str:
        return (self.prompts_dir / self.name / f"{self.prompt_version}.md").read_text()

    def run(self, user_payload: str, features: dict | None = None) -> tuple[BaseModel, CallRecord]:
        features = dict(features or {})
        tier = self.decision.route(self.name, features)
        if tier in (Tier.NONE, Tier.HUMAN):
            raise RuntimeError(f"{self.name}: route {tier.value} must be handled by the orchestrator")
        system = self.system_prompt()
        client = self.llm_factory(tier)
        attempts, escalated, t0 = 0, False, time.perf_counter()
        in_tok = out_tok = 0
        user = user_payload
        last_err = None
        last_reply = ""
        while attempts < 3:
            attempts += 1
            resp = client.complete(system, user)
            last_reply = resp.text
            in_tok += resp.input_tokens or 0
            out_tok += resp.output_tokens or 0
            try:
                obj = self.schema.model_validate(extract_json(resp.text))
                self.check(obj)  # sub-agent specific checks; a ValueError gets the same retry as a schema error
                rec = CallRecord(subagent=self.name, tier=tier, model=resp.model, latency_ms=(time.perf_counter() - t0) * 1000,
                                 input_tokens=in_tok or None, output_tokens=out_tok or None, attempts=attempts, escalated=escalated)
                return obj, rec
            except (ValidationError, ValueError, json.JSONDecodeError) as e:
                last_err = e
                if attempts == 1:
                    user = user_payload + f"\n\nYour previous reply was not valid. Error: {e}\nReply with the JSON object only."
                elif tier == Tier.LOCAL and not escalated:
                    features["local_failed"] = True
                    tier = self.decision.route(self.name, features)
                    if tier != Tier.CLOUD:
                        break
                    client, escalated, user = self.llm_factory(tier), True, user_payload
        raise NoValidOutput(f"{self.name}: no valid output after {attempts} attempts: {last_err}", attempts, last_reply)
