"""Risk-tiered intervention gate.

T0 and T1 run. T2 (a controlled fault test) and T3 (a change to the source, a build, a flash) need a complete
pre-approval statement and a human yes, every time; nothing approves them in advance except an explicit
--approve-all on a target profile marked emulated (QEMU), never a physical board. Changed in iteration 8:
T3 used to be proposal-only.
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
    missing = missing_pre_approval_fields(iv)
    if missing:
        return False, f"{tier.value} refused: pre-approval statement incomplete, missing {missing}"
    what = "stated experiment" if tier == RiskTier.T2 else "stated change"
    return (True, f"{tier.value}: human approved the {what}") if ask_human(iv) else (False, f"{tier.value}: human declined")
