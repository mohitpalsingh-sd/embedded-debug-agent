"""Risk-tiered intervention gate.

T0 and T1 run; T2 needs a complete pre-approval statement and a human yes;
T3 (a change to the source, a build, a flash) is proposed by the Fix sub-agent with a complete statement
(agent/fix.py: gate_statement) and is not executed by the agent. Iteration 8 lets a human approve T3 steps
one at a time, on a separate branch, with a verified recovery image.
"""
from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from agent.schemas import RiskTier

WRITE_HINTS = ("echo ", ">", "rm ", "mv ", "cp ", "dd ", "mkfs", "systemctl start", "systemctl stop", "systemctl restart", "modprobe", "sysctl -w", "kill ", "stress")


class Intervention(BaseModel):
    tier: RiskTier
    description: str
    command: str | None = None
    hypothesis: str | None = None
    expected_observation: str | None = None
    refuting_observation: str | None = None
    recovery_precondition: str | None = None


def classify(iv: Intervention) -> RiskTier:
    """Trust but verify: a command that writes is at least T2 whatever the agent declared."""
    if iv.command and any(h in iv.command for h in WRITE_HINTS) and iv.tier in (RiskTier.T0, RiskTier.T1):
        return RiskTier.T2
    return iv.tier


def missing_pre_approval_fields(iv: Intervention) -> list[str]:
    need = ["hypothesis", "expected_observation", "refuting_observation", "command", "recovery_precondition"]
    return [f for f in need if not getattr(iv, f)]


def decide(iv: Intervention, ask_human: Callable[[Intervention], bool]) -> tuple[bool, str]:
    tier = classify(iv)
    if tier in (RiskTier.T0, RiskTier.T1):
        return True, f"{tier.value}: runs without approval"
    if tier == RiskTier.T3:
        return False, "T3: agent proposes only; a human applies and the agent verifies"
    missing = missing_pre_approval_fields(iv)
    if missing:
        return False, f"T2 refused: pre-approval statement incomplete, missing {missing}"
    return (True, "T2: human approved the stated experiment") if ask_human(iv) else (False, "T2: human declined")
