"""Rule-based triage baseline. No LLM.

First baseline in the evaluation plan: if the LLM cannot beat a dozen regular
expressions on the fault corpus, that is a result worth reporting. The rule
verdict is also passed to the Triage prompt as a hint and to the decision model
as a feature.
"""
from __future__ import annotations

from agent.observe.logs import Evidence
from agent.schemas import FaultClass

PRIORITY = ["no_boot", "panic", "oom", "crash_loop", "hang", "failed_unit"]  # a hang outranks the unit failures it causes
TO_CLASS = {
    "no_boot": FaultClass.NO_BOOT,
    "panic": FaultClass.PANIC,
    "oom": FaultClass.OOM,
    "crash_loop": FaultClass.CRASH_LOOP,
    "failed_unit": FaultClass.FAILED_UNIT,
    "hang": FaultClass.HANG,
}


def classify(evidence: list[Evidence], lines: list[str] | None = None) -> FaultClass:
    """The rule baseline. With the log lines, a boot that completed with no failure evidence is NONE."""
    if not evidence and lines is not None:
        from agent.observe.logs import boot_completed
        if boot_completed(lines):
            return FaultClass.NONE
    tags = {e.tag for e in evidence}
    for tag in PRIORITY:
        if tag in tags:
            return TO_CLASS[tag]
    return FaultClass.UNKNOWN
