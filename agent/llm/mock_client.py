"""Deterministic mock for tests, dry runs and demos without a model.

It reads the numbered excerpt in the user payload, applies the same rule table the
baseline uses, and emits a valid TriageResult. `fail_first` makes the first reply
malformed so the retry path can be tested; `fail_always` makes every reply malformed so the
escalation path and the eval harness's failure handling can be tested.
"""
from __future__ import annotations

import json
import re

from agent.llm.base import LLMResponse
from agent.observe.logs import BANNER_RE, PATTERNS
from agent.observe.rules import PRIORITY, TO_CLASS

LINE_RE = re.compile(r"^L(\d{4}): (.*)$")


class MockClient:
    name = "mock"

    def __init__(self, model: str = "mock-triage-v1", fail_first: bool = False, fail_always: bool = False):
        self.model = model
        self.fail_first = fail_first
        self.fail_always = fail_always
        self.calls = 0

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> LLMResponse:
        self.calls += 1
        if self.fail_always or (self.fail_first and self.calls == 1):
            return LLMResponse(text="Sure! Here is my analysis: the board is unhappy.", model=self.model)
        evidence, kernel = [], None
        for raw in user.splitlines():
            m = LINE_RE.match(raw.strip())
            if not m:
                continue
            no, text = int(m.group(1)), m.group(2)
            b = BANNER_RE.search(text)
            if b:
                kernel = b.group(1)
            for tag, rx in PATTERNS:
                if rx.search(text):
                    evidence.append({"line_no": no, "text": text, "why": f"matches {tag} signature"})
                    break
        tags = {e["why"].split()[1] for e in evidence}
        fault = next((TO_CLASS[t].value for t in PRIORITY if t in tags), "unknown")
        if not evidence:
            evidence = [{"line_no": 1, "text": "(no evidence lines matched)", "why": "fallback"}]
        out = {
            "fault_class": fault,
            "confidence": 0.9 if fault != "unknown" else 0.2,
            "summary": f"Mock triage classified this as {fault} from {len(evidence)} evidence line(s).",
            "evidence": evidence[:10],
            "kernel_version": kernel,
            "symptom_consistent": None,
            "notes": "mock client; no model was called",
        }
        return LLMResponse(text=json.dumps(out), model=self.model, input_tokens=len(user) // 4, output_tokens=120)
