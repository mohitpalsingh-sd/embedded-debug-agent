"""Triage sub-agent: serial log + optional user context -> fault class with quoted evidence."""
from __future__ import annotations

from agent.schemas import FaultClass, SessionContext, TriageResult
from agent.subagents.base import SubAgent


class TriageAgent(SubAgent):
    name = "triage"
    schema = TriageResult
    prompt_version = "v1"

    @staticmethod
    def build_payload(ctx: SessionContext, excerpt_text: str, kernel_banner: str | None, rule_hint: FaultClass) -> str:
        parts = ["# Session context"]
        parts.append(f"- Platform: {ctx.platform}")
        parts.append(f"- Kernel banner from the log: {kernel_banner or 'not found'}")
        parts.append(f"- Image the user says is flashed: {ctx.image_claimed or 'not stated'}")
        if ctx.symptom:
            parts.append(f"- User's stated symptom (a prior, not ground truth): {ctx.symptom}")
        if ctx.suspected_cause:
            parts.append(f"- User's suspected cause (one candidate among others, never the frame): {ctx.suspected_cause}")
        parts.append(f"- Deterministic pre-scan flagged: {rule_hint.value} (a hint; the log decides)")
        parts.append("\n# Log excerpt (line numbers are authoritative; quote them)")
        parts.append(excerpt_text)
        return "\n".join(parts)
