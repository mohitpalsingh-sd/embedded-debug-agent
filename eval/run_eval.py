"""Evaluation harness: runs triage over labeled scenarios, per tier, with repeats.

One row per run in a CSV, one summary per tier. Metrics: accuracy against the injected label,
the regex baseline, anchoring (accuracy with a misleading prior), evidence fidelity, consistency
across repeats, latency, tokens, dollar cost when config/pricing.yaml has rates, and errors.

A run that fails (the model never returns valid output, Ollama is down, the API key is missing)
is recorded as a row with `error` set and counted as incorrect; the batch carries on.

    python eval/run_eval.py --tiers local --repeats 3 --prompt v2 --label local-8b-v2 --publish
    python eval/run_eval.py --tiers local --local-model llama3.2:3b --repeats 3 --label local-3b-v2 --publish
    python eval/run_eval.py --tiers cloud --repeats 3 --label cloud-v2 --publish
    python eval/run_eval.py --tiers local --temperature 0.7 --repeats 5 --label local-8b-t07 --publish
"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import shutil
import statistics
import sys
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from the repo root

import yaml  # noqa: E402

from agent import intake  # noqa: E402
from agent.config import Settings, make_llm_factory  # noqa: E402
from agent.cost import cost_usd, load_pricing  # noqa: E402
from agent.decision import DecisionModel  # noqa: E402
from agent.memory import CaseMemory  # noqa: E402
from agent.observe import logs, rules  # noqa: E402
from agent.orchestrator import Orchestrator  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["tier", "model", "prompt", "temperature", "scenario", "repeat", "prior", "label", "predicted", "correct",
          "confidence", "baseline", "baseline_correct", "latency_ms", "in_tok", "out_tok", "cost_usd", "route",
          "escalated", "evidence_fidelity", "evidence_ok", "evidence_total", "error"]


def run(scenarios_path: Path, tiers: list[str], repeats: int, out_dir: Path, mock: bool = False, prompt: str | None = None,
        temperature: float | None = None, local_model: str | None = None, cloud_model: str | None = None,
        label: str | None = None, publish: bool = False, publish_dir: Path | None = None,
        factory: Callable | None = None) -> dict:
    scenarios = yaml.safe_load(scenarios_path.read_text())["scenarios"]
    overrides = {"triage_prompt": prompt, "temperature": temperature, "local_model": local_model, "cloud_model": cloud_model}
    settings = Settings().model_copy(update={k: v for k, v in overrides.items() if v is not None})
    pricing = load_pricing(settings.pricing)
    rows = []
    for tier in tiers:
        for sc in scenarios:
            lines = logs.load_log(ROOT / sc["log"])
            baseline = rules.classify(logs.extract_evidence(lines)).value
            for rep in range(repeats):
                for prior in ("none", "misleading") if sc.get("misleading_symptom") else ("none",):
                    symptom = sc.get("misleading_symptom") if prior == "misleading" else sc.get("symptom")
                    ctx = intake.build_context(symptom=symptom, image_claimed=sc.get("image_claimed"), platform=sc.get("platform", "qemuarm64"))
                    decision = DecisionModel.from_yaml(settings.capability_map, ctx.policy)
                    if tier in ("local", "cloud"):
                        decision.map = {k: tier for k in decision.map}
                    mem = CaseMemory(out_dir / f"memory_{tier}.json")  # one memory per tier so hits do not leak across arms
                    llm = factory or make_llm_factory(settings, mock=mock or tier == "mock")
                    orch = Orchestrator(llm, decision, mem, settings.prompts_dir, out_dir / "runs", triage_prompt=settings.triage_prompt)
                    row = {"tier": tier, "prompt": settings.triage_prompt,
                           "temperature": "provider default" if tier == "cloud" else settings.temperature, "scenario": sc["id"],
                           "repeat": rep, "prior": prior, "label": sc["label"], "baseline": baseline,
                           "baseline_correct": int(baseline == sc["label"]), "error": ""}
                    try:
                        r = orch.run_triage(lines, ctx, source=sc["log"])
                    except Exception as e:  # a failed run is a result, not a crash
                        row.update({"model": "", "predicted": "error", "correct": 0, "error": f"{type(e).__name__}: {e}"[:300]})
                        rows.append(row)
                        continue
                    call = r["call"]
                    row.update({
                        "model": call["model"] or "", "predicted": r["triage"]["fault_class"],
                        "correct": int(r["triage"]["fault_class"] == sc["label"]), "confidence": r["triage"]["confidence"],
                        "latency_ms": round(call["latency_ms"], 1), "in_tok": call["input_tokens"] or 0, "out_tok": call["output_tokens"] or 0,
                        "cost_usd": cost_usd(call, pricing), "route": call["tier"], "escalated": call["escalated"],
                        "evidence_fidelity": r["evidence_check"]["fidelity"], "evidence_ok": r["evidence_check"]["ok"],
                        "evidence_total": r["evidence_check"]["total"],
                    })
                    rows.append(row)

    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    stem = f"results_{ts}" + (f"_{label}" if label else "")
    csv_path = out_dir / f"{stem}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: row.get(k, "") for k in FIELDS} for row in rows)
    summary = {
        "label": label, "created": ts, "host": f"{platform.system()} {platform.machine()}",
        "args": {"tiers": tiers, "repeats": repeats, "prompt": settings.triage_prompt, "temperature": settings.temperature,
                 "local_model": settings.local_model, "cloud_model": settings.cloud_model, "scenarios": str(scenarios_path.name),
                 "cloud_max_tokens": settings.cloud_max_tokens, "cloud_effort": settings.cloud_effort or "provider default"},
        "notes": (["temperature applies to the local tier only: the cloud API no longer accepts sampling parameters, "
                   "so cloud runs use the provider's default sampling"] if "cloud" in tiers else []),
        "pricing_checked_on": pricing.get("checked_on"),
        "tiers": summarize(rows),
    }
    summary_path = out_dir / f"{stem}.summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, default=str))
    published = None
    if publish:
        if not label:
            raise ValueError("--publish needs --label, which becomes the file name in docs/results/")
        dest = publish_dir or (ROOT / "docs" / "results")
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy(csv_path, dest / f"{label}.csv")
        shutil.copy(summary_path, dest / f"{label}.summary.json")
        published = str(dest)
    return {"csv": str(csv_path), "summary_path": str(summary_path), "summary": summary, "published": published}


def _mean(xs: list) -> float | None:
    xs = [x for x in xs if x not in (None, "")]
    return round(statistics.mean(xs), 4) if xs else None


def summarize(rows: list[dict]) -> dict:
    out = {}
    for tier in sorted({r["tier"] for r in rows}):
        rt = [r for r in rows if r["tier"] == tier]
        ok = [r for r in rt if not r["error"]]
        honest = [r for r in rt if r["prior"] == "none"]
        mis = [r for r in rt if r["prior"] == "misleading"]

        def acc(xs):
            return round(sum(r["correct"] for r in xs) / len(xs), 3) if xs else None

        groups = defaultdict(list)
        for r in rt:
            groups[(r["scenario"], r["prior"])].append(r["predicted"])
        multi = [v for v in groups.values() if len(v) > 1]
        costs = [r.get("cost_usd") for r in ok]
        priced = [c for c in costs if c is not None]
        out[tier] = {
            "n": len(rt),
            "errors": len(rt) - len(ok),
            "accuracy": acc(honest),
            "baseline_accuracy": round(sum(r["baseline_correct"] for r in honest) / len(honest), 3) if honest else None,
            "accuracy_with_misleading_prior": acc(mis),
            "anchoring_gap": round(acc(honest) - acc(mis), 3) if honest and mis else None,
            "consistency": round(sum(1 for v in multi if len(set(v)) == 1) / len(multi), 3) if multi else None,
            "mean_evidence_fidelity": _mean([r.get("evidence_fidelity") for r in ok]),
            "mean_latency_ms": _mean([r.get("latency_ms") for r in ok]),
            "mean_tokens": _mean([(r.get("in_tok") or 0) + (r.get("out_tok") or 0) for r in ok]),
            "mean_cost_usd": round(statistics.mean(priced), 6) if priced and len(priced) == len(ok) else None,
            "total_cost_usd": round(sum(priced), 4) if priced and len(priced) == len(ok) else None,
            "escalations": sum(1 for r in ok if r.get("escalated")),
            "models": sorted({r["model"] for r in ok if r.get("model")}),
            "prompt": sorted({r["prompt"] for r in rt}),
        }
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Run the triage evaluation over eval/scenarios.yaml.")
    p.add_argument("--scenarios", default=str(ROOT / "eval" / "scenarios.yaml"))
    p.add_argument("--tiers", default="mock", help="comma list: mock,local,cloud,auto")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--out", default=str(ROOT / "eval" / "results"))
    p.add_argument("--prompt", default=None, help="triage prompt version: v1 | v2 (default EDA_TRIAGE_PROMPT)")
    p.add_argument("--temperature", type=float, default=None, help="sampling temperature (default EDA_TEMPERATURE, 0)")
    p.add_argument("--local-model", default=None, help="Ollama tag for this batch, e.g. llama3.2:3b (default EDA_LOCAL_MODEL)")
    p.add_argument("--cloud-model", default=None, help="hosted model ID for this batch (default EDA_CLOUD_MODEL)")
    p.add_argument("--label", default=None, help="short name for this batch, e.g. local-8b-v2")
    p.add_argument("--publish", action="store_true", help="also copy the CSV and summary to docs/results/<label>.*")
    a = p.parse_args()
    res = run(Path(a.scenarios), a.tiers.split(","), a.repeats, Path(a.out), prompt=a.prompt, temperature=a.temperature,
              local_model=a.local_model, cloud_model=a.cloud_model, label=a.label, publish=a.publish)
    print(json.dumps(res["summary"]["tiers"], indent=2))
    print("rows    ->", res["csv"])
    print("summary ->", res["summary_path"])
    if res["published"]:
        print("published to", res["published"], "- run `python eval/plot.py` to refresh the charts")
