"""Pydantic schemas: every sub-agent output and session object is validated here.

Structured outputs are a project requirement (#3); keeping them in one module
makes the prompt appendix easy to assemble.
"""
from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class FaultClass(str, Enum):
    NO_BOOT = "no_boot"
    PANIC = "panic"
    OOM = "oom"
    FAILED_UNIT = "failed_unit"
    CRASH_LOOP = "crash_loop"
    HANG = "hang"
    NONE = "none"  # the boot completed and nothing failed (iteration 8c: the agent must be able to say so)
    UNKNOWN = "unknown"


class Tier(str, Enum):
    """Compute route chosen by the decision model (never an action tier)."""

    NONE = "none"    # no LLM: trusted memory hit or deterministic tool
    LOCAL = "local"  # Ollama on the host
    CLOUD = "cloud"  # hosted frontier API
    HUMAN = "human"  # policy bars both tiers or budget exhausted


class RiskTier(str, Enum):
    """Action risk tiers enforced by the gate (never a compute choice)."""

    T0 = "T0"  # observe: read logs, journal, build-tree artifacts on the host
    T1 = "T1"  # read-only probe on the target, auto-approved
    T2 = "T2"  # controlled fault test, human approves the stated experiment
    T3 = "T3"  # candidate fix: agent proposes only, a human applies


class PolicyFlags(BaseModel):
    online: bool = True
    privacy_restricted: bool = False  # bars the cloud tier
    max_cloud_calls: int = 20


class SessionContext(BaseModel):
    """Optional user intake. Every field may be absent; the agent then reads cold."""

    symptom: str | None = None
    suspected_cause: str | None = None
    image_claimed: str | None = None
    image_good: str | None = None
    build_tree: str | None = None
    platform: str = "unknown"
    policy: PolicyFlags = Field(default_factory=PolicyFlags)


class EvidenceLine(BaseModel):
    line_no: int
    text: str
    why: str


class TriageResult(BaseModel):
    fault_class: FaultClass
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str
    evidence: list[EvidenceLine] = Field(min_length=1, max_length=10)
    kernel_version: str | None = None
    symptom_consistent: bool | None = None
    notes: str | None = None


class CallRecord(BaseModel):
    """Per-call cost and latency record. This is the raw material for MLO 3."""

    subagent: str
    tier: Tier
    model: str | None = None
    latency_ms: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    attempts: int = 1
    escalated: bool = False
    created: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class MemoryEntry(BaseModel):
    signature: str
    fault_class: FaultClass
    root_cause: str | None = None
    provenance: str = "inferred-from-logs"  # bisected-and-confirmed > confirmed-by-T2 > inferred-from-logs
    confidence: float = 0.0
    platform: str = "unknown"
    stated_symptom: str | None = None
    trusted: bool = False  # promoted only after human validation
    created: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class Edit(BaseModel):
    """One exact find-and-replace in one source file. old_text must occur exactly once in the file."""

    path: str
    old_text: str = Field(min_length=1)
    new_text: str
    why: str


class FixProposal(BaseModel):
    """The Fix sub-agent's output: a candidate repair, never applied without a human (T3)."""

    fixable: bool
    root_cause: str
    summary: str
    edits: list[Edit] = Field(default_factory=list, max_length=6)
    verify_must_contain: list[str] = Field(default_factory=list, max_length=6)
    verify_must_not_contain: list[str] = Field(default_factory=list, max_length=6)
    risk: str
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _fixable_needs_edits_and_checks(self):
        if self.fixable and not self.edits:
            raise ValueError("fixable is true but no edits were given")
        if self.fixable and not (self.verify_must_contain or self.verify_must_not_contain):
            raise ValueError("fixable is true but nothing says how the next boot log proves the fix")
        return self
