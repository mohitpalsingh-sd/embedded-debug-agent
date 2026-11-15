"""Orchestrator: deterministic Python around the LLM calls.

Phase 1 loop: intake -> observe (T0) -> memory lookup -> triage -> report.
Hypothesis, Probe, Verify, Regression and Skeptic attach here in later phases.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from agent.decision import DecisionModel
from agent.intake import check_image_identity
from agent.llm.base import LLMClient
from agent.memory import CaseMemory
from agent.observe import logs, rules
from agent.observe.evidence import check_evidence
from agent.schemas import CallRecord, FaultClass, MemoryEntry, SessionContext, Tier, TriageResult
from agent.subagents.triage import TriageAgent


class Orchestrator:
    def __init__(self, llm_factory: Callable[[Tier], LLMClient], decision: DecisionModel, memory: CaseMemory,
                 prompts_dir: str | Path = "prompts", runs_dir: str | Path = "runs", triage_prompt: str | None = None):
        self.llm_factory = llm_factory
        self.decision = decision
        self.memory = memory
        self.runs_dir = Path(runs_dir)
        self.triage = TriageAgent(llm_factory, decision, prompts_dir, prompt_version=triage_prompt)

    def run_triage(self, lines: list[str], ctx: SessionContext, source: str = "replay") -> dict:
        banner = logs.parse_kernel_banner(lines)
        evidence = logs.extract_evidence(lines)
        feats = logs.features(lines, evidence)
        rule_hint = rules.classify(evidence, lines)
        completed = logs.boot_completed(lines) if not evidence else None
        sig = logs.signature(evidence)
        hit = self.memory.lookup(sig, ctx.platform)
        feats.update({
            "memory_hit": bool(hit),
            "memory_hit_trusted": bool(hit and hit.trusted),
            "rule_hint": rule_hint.value,
            "has_symptom": bool(ctx.symptom),
            "has_build_tree": bool(ctx.build_tree),
            "healthy_boot": completed or 0,
        })

        if completed:
            # Deterministic healthy-boot check (iteration 8c). Given a healthy boot, local 8B once declared no_boot
            # citing harmless lines verbatim; with no failure lines and a completed boot, no model is asked.
            tier = self.decision.route("triage", feats)
            result = TriageResult(
                fault_class=FaultClass.NONE, confidence=0.9,
                summary="The boot completed and the scan found no failure lines, so no failure is reported and no model was asked.",
                evidence=[{"line_no": completed, "text": lines[completed - 1],
                           "why": f"the last boot reached {logs.completion_kind(lines[completed - 1])}"}],
                kernel_version=banner,
                notes=f"Healthy-boot check: no failure evidence anywhere in the log and the last boot reached "
                      f"{logs.completion_kind(lines[completed - 1])}. A failure that prints nothing would not be seen here; "
                      "if the symptom persists, check the device.",
            )
            record = CallRecord(subagent="triage", tier=tier, model=None, attempts=0)
        elif hit and hit.trusted:
            tier = self.decision.route("triage", feats)  # logs the no-LLM route
            result = TriageResult(
                fault_class=hit.fault_class, confidence=hit.confidence,
                summary=f"Trusted case memory match ({hit.provenance}): {hit.root_cause or hit.fault_class.value}",
                evidence=[{"line_no": e.line_no, "text": e.text, "why": f"matches stored signature ({e.tag})"} for e in evidence[:5]],
                kernel_version=banner, notes="Served from trusted memory; no model called.",
            )
            record = CallRecord(subagent="triage", tier=tier, model=None, attempts=0)
        else:
            excerpt = logs.excerpt(lines, evidence)
            payload = TriageAgent.build_payload(ctx, excerpt, banner, rule_hint)
            result, record = self.triage.run(payload, feats)
            if sig:
                self.memory.add(MemoryEntry(signature=sig, fault_class=result.fault_class, root_cause=result.summary,
                                            confidence=result.confidence, platform=ctx.platform, stated_symptom=ctx.symptom))

        evidence_check = check_evidence(lines, result.evidence)
        report = {
            "source": source,
            "prompt_version": self.triage.prompt_version,
            "context": ctx.model_dump(mode="json"),
            "kernel_banner": banner,
            "image_identity_note": check_image_identity(ctx, banner),
            "features": feats,
            "baseline_rule_class": rule_hint.value,
            "triage": result.model_dump(mode="json"),
            "call": record.model_dump(mode="json"),
            "evidence_check": evidence_check,
            "agrees_with_baseline": result.fault_class == rule_hint,
            "route_reason": next((e.get("reason") for e in self.decision.log if e["subagent"] == "triage"), None),
            "decision_log_count": len(self.decision.log),
            "decision_log": self.decision.log,
        }
        self._save(report)
        return report

    def _save(self, report: dict) -> Path:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        out = self.runs_dir / f"triage_{ts}.json"
        out.write_text(json.dumps(report, indent=2, default=str))
        report["saved_to"] = str(out)
        return out
