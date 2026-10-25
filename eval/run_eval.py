"""Evaluation harness: runs triage over labeled scenarios, per tier, with repeats.

Reports top-1 accuracy against the injected label, agreement with the rule baseline,
anchoring resistance (accuracy with a misleading prior vs. none), and cost/latency.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from the repo root

import yaml

from agent import intake
from agent.config import Settings, make_llm_factory
from agent.decision import DecisionModel
from agent.memory import CaseMemory
from agent.observe import logs
from agent.orchestrator import Orchestrator

ROOT = Path(__file__).resolve().parent.parent


def run(scenarios_path: Path, tiers: list[str], repeats: int, out_dir: Path, mock: bool, prompt: str | None = None) -> dict:
    scenarios = yaml.safe_load(scenarios_path.read_text())["scenarios"]
    settings = Settings()
    rows = []
    for tier in tiers:
        for sc in scenarios:
            for rep in range(repeats):
                for prior in ("none", "misleading") if sc.get("misleading_symptom") else ("none",):
                    symptom = sc.get("misleading_symptom") if prior == "misleading" else sc.get("symptom")
                    ctx = intake.build_context(symptom=symptom, image_claimed=sc.get("image_claimed"), platform=sc.get("platform", "qemuarm64"))
                    decision = DecisionModel.from_yaml(settings.capability_map, ctx.policy)
                    if tier in ("local", "cloud"):
                        decision.map = {k: tier for k in decision.map}
                    mem = CaseMemory(out_dir / f"memory_{tier}.json")  # fresh memory per tier so hits do not leak across arms
                    orch = Orchestrator(make_llm_factory(settings, mock=mock or tier == "mock"), decision, mem,
                                        settings.prompts_dir, out_dir / "runs", triage_prompt=prompt or settings.triage_prompt)
                    rep_lines = logs.load_log(ROOT / sc["log"])
                    r = orch.run_triage(rep_lines, ctx, source=sc["log"])
                    rows.append({
                        "tier": tier, "prompt": r["prompt_version"], "scenario": sc["id"], "repeat": rep, "prior": prior, "label": sc["label"],
                        "predicted": r["triage"]["fault_class"], "correct": int(r["triage"]["fault_class"] == sc["label"]),
                        "confidence": r["triage"]["confidence"], "baseline": r["baseline_rule_class"],
                        "baseline_correct": int(r["baseline_rule_class"] == sc["label"]),
                        "latency_ms": r["call"]["latency_ms"], "in_tok": r["call"]["input_tokens"] or 0, "out_tok": r["call"]["output_tokens"] or 0,
                        "route": r["call"]["tier"], "escalated": r["call"]["escalated"],
                        "evidence_fidelity": r["evidence_check"]["fidelity"], "evidence_ok": r["evidence_check"]["ok"], "evidence_total": r["evidence_check"]["total"],
                    })
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    csv_path = out_dir / f"results_{ts}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return {"csv": str(csv_path), "summary": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    out = {}
    for tier in sorted({r["tier"] for r in rows}):
        rt = [r for r in rows if r["tier"] == tier]
        none = [r for r in rt if r["prior"] == "none"]
        mis = [r for r in rt if r["prior"] == "misleading"]

        def acc(xs):
            return round(sum(r["correct"] for r in xs) / len(xs), 3) if xs else None

        out[tier] = {
            "n": len(rt),
            "accuracy": acc(none),
            "baseline_accuracy": round(sum(r["baseline_correct"] for r in none) / len(none), 3) if none else None,
            "accuracy_with_misleading_prior": acc(mis),
            "anchoring_gap": (round(acc(none) - acc(mis), 3) if none and mis else None),
            "mean_latency_ms": round(statistics.mean(r["latency_ms"] for r in rt), 1),
            "mean_tokens": round(statistics.mean(r["in_tok"] + r["out_tok"] for r in rt), 1),
            "mean_evidence_fidelity": round(statistics.mean(r["evidence_fidelity"] for r in rt), 3),
            "prompt": sorted({r["prompt"] for r in rt}),
            "escalations": sum(1 for r in rt if r["escalated"]),
        }
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--scenarios", default=str(ROOT / "eval" / "scenarios.yaml"))
    p.add_argument("--tiers", default="mock", help="comma list: mock,local,cloud,auto")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--out", default=str(ROOT / "eval" / "results"))
    p.add_argument("--prompt", default=None, help="triage prompt version: v1 | v2 (default EDA_TRIAGE_PROMPT or v1)")
    a = p.parse_args()
    res = run(Path(a.scenarios), a.tiers.split(","), a.repeats, Path(a.out), mock=False, prompt=a.prompt)
    print(json.dumps(res["summary"], indent=2))
    print("rows ->", res["csv"])
