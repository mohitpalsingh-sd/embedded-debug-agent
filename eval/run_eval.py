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
import math
import os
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


class BatchAborted(RuntimeError):
    """The batch was stopped before writing anything: a preflight check failed, or the first runs all
    failed the same way (a missing model, a bad key), so 30 identical failures would prove nothing."""


def preflight(tiers: list[str], settings: Settings) -> list[str]:
    """Cheap checks before spending minutes on a batch. Returns a list of problems; empty means go."""
    problems = []
    if any(t in ("local", "auto") for t in tiers):
        try:
            import ollama

            client = ollama.Client(host=settings.ollama_host) if settings.ollama_host else ollama.Client()
            client.show(settings.local_model)
        except Exception as e:
            problems.append(f"Ollama cannot serve '{settings.local_model}' ({type(e).__name__}: {e}). "
                            f"Is Ollama running, and has the model been pulled? Try: ollama pull {settings.local_model}")
    if "cloud" in tiers or "auto" in tiers:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            problems.append("ANTHROPIC_API_KEY is not set. Add it to .env (never to the repository).")
        else:
            try:
                import anthropic

                anthropic.Anthropic().models.retrieve(settings.cloud_model)
            except Exception as e:
                if type(e).__name__ in ("AuthenticationError", "PermissionDeniedError", "NotFoundError"):
                    problems.append(f"The cloud check failed for '{settings.cloud_model}' ({type(e).__name__}: {e}).")
    return problems
FIELDS = ["tier", "model", "prompt", "temperature", "scenario", "difficulty", "holdout", "repeat", "prior", "label", "predicted", "correct",
          "confidence", "baseline", "baseline_correct", "latency_ms", "in_tok", "out_tok", "cost_usd", "route",
          "escalated", "route_reason", "evidence_fidelity", "evidence_ok", "evidence_total", "error", "last_reply"]


def run(scenarios_path: Path, tiers: list[str], repeats: int, out_dir: Path, mock: bool = False, prompt: str | None = None,
        temperature: float | None = None, local_model: str | None = None, cloud_model: str | None = None,
        label: str | None = None, publish: bool = False, publish_dir: Path | None = None,
        factory: Callable | None = None, no_escalation: bool = False, fail_fast: int = 3, check: bool = True,
        only: str | None = None, ids: list[str] | None = None) -> dict:
    scenarios = yaml.safe_load(scenarios_path.read_text())["scenarios"]
    if ids:
        unknown = set(ids) - {sc["id"] for sc in scenarios}
        if unknown:
            raise BatchAborted(f"Unknown scenario id(s): {', '.join(sorted(unknown))}")
        scenarios = [sc for sc in scenarios if sc["id"] in ids]
    if only:
        scenarios = [sc for sc in scenarios if sc.get("difficulty", "easy") == only]
        if not scenarios:
            raise BatchAborted(f"No scenarios have difficulty '{only}'.")
    overrides = {"triage_prompt": prompt, "temperature": temperature, "local_model": local_model, "cloud_model": cloud_model}
    settings = Settings().model_copy(update={k: v for k, v in overrides.items() if v is not None})
    pricing = load_pricing(settings.pricing)
    if check and not mock and factory is None:
        problems = preflight([t for t in tiers if t != "mock"], settings)
        if problems:
            raise BatchAborted("Preflight failed, nothing was run:\n- " + "\n- ".join(problems))
    rows = []
    for tier in tiers:
        tier_rows = []
        for sc in scenarios:
            lines = logs.load_log(ROOT / sc["log"])
            baseline = rules.classify(logs.extract_evidence(lines), lines).value
            for rep in range(repeats):
                for prior in ("none", "misleading") if sc.get("misleading_symptom") else ("none",):
                    symptom = sc.get("misleading_symptom") if prior == "misleading" else sc.get("symptom")
                    ctx = intake.build_context(symptom=symptom, image_claimed=sc.get("image_claimed"), platform=sc.get("platform", "qemuarm64"))
                    if no_escalation and tier == "local":
                        ctx.policy.max_cloud_calls = 0  # a local failure becomes an error row instead of a cloud answer
                    decision = DecisionModel.from_yaml(settings.capability_map, ctx.policy)
                    if tier in ("local", "cloud"):
                        decision.force(tier)
                    decision.cloud_configured = mock or tier == "mock" or factory is not None or bool(os.environ.get("ANTHROPIC_API_KEY"))
                    mem = CaseMemory(out_dir / f"memory_{tier}.json")  # one memory per tier so hits do not leak across arms
                    llm = factory or make_llm_factory(settings, mock=mock or tier == "mock")
                    orch = Orchestrator(llm, decision, mem, settings.prompts_dir, out_dir / "runs", triage_prompt=settings.triage_prompt)
                    row = {"tier": tier, "prompt": settings.triage_prompt,
                           "temperature": "provider default" if tier == "cloud" else settings.temperature, "scenario": sc["id"],
                           "difficulty": sc.get("difficulty", "easy"), "holdout": int(bool(sc.get("holdout"))),
                           "repeat": rep, "prior": prior, "label": sc["label"], "baseline": baseline,
                           "baseline_correct": int(baseline == sc["label"]), "error": ""}
                    try:
                        r = orch.run_triage(lines, ctx, source=sc["log"])
                    except Exception as e:  # a failed run is a result, not a crash
                        row.update({"model": "", "predicted": "error", "correct": 0, "error": f"{type(e).__name__}: {e}"[:600],
                                    "last_reply": (getattr(e, "last_reply", "") or "")[:600]})
                        rows.append(row)
                        tier_rows.append(row)
                        _maybe_abort(tier, tier_rows, fail_fast)
                        continue
                    call = r["call"]
                    row.update({
                        "model": call["model"] or "", "predicted": r["triage"]["fault_class"],
                        "correct": int(r["triage"]["fault_class"] == sc["label"]), "confidence": r["triage"]["confidence"],
                        "latency_ms": round(call["latency_ms"], 1), "in_tok": call["input_tokens"] or 0, "out_tok": call["output_tokens"] or 0,
                        "cost_usd": cost_usd(call, pricing), "route": call["tier"], "escalated": call["escalated"],
                        "route_reason": r.get("route_reason") or "",
                        "evidence_fidelity": r["evidence_check"]["fidelity"], "evidence_ok": r["evidence_check"]["ok"],
                        "evidence_total": r["evidence_check"]["total"],
                    })
                    rows.append(row)
                    tier_rows.append(row)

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
                 "cloud_max_tokens": settings.cloud_max_tokens, "cloud_effort": settings.cloud_effort or "provider default",
                 "no_escalation": no_escalation, "only": only or "all", "ids": ids or "all"},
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


def _maybe_abort(tier: str, tier_rows: list[dict], fail_fast: int) -> None:
    if not fail_fast or len(tier_rows) != fail_fast:
        return
    kinds = {r["error"].split(":")[0] for r in tier_rows}
    if all(r["error"] for r in tier_rows) and len(kinds) == 1:
        raise BatchAborted(f"Stopped the {tier} batch: its first {fail_fast} runs all failed the same way, so nothing was "
                           f"written or published.\n{tier_rows[0]['error']}")


def _pct(xs: list, q: float) -> float | None:
    """Nearest-rank percentile."""
    xs = sorted(x for x in xs if x not in (None, ""))
    return round(xs[min(len(xs) - 1, max(0, math.ceil(q * len(xs)) - 1))], 1) if xs else None


def _mean(xs: list) -> float | None:
    xs = [x for x in xs if x not in (None, "")]
    return round(statistics.mean(xs), 4) if xs else None


def summarize(rows: list[dict]) -> dict:
    """Accuracy counts a failed run as wrong. Everything describing *answers* (fidelity, consistency,
    anchoring, latency, tokens, cost) uses only runs that produced one. When some calls escalated to the
    cloud, `without_escalation` repeats the answer metrics for the calls that stayed on the original tier."""
    out = {}
    for tier in sorted({r["tier"] for r in rows}):
        rt = [r for r in rows if r["tier"] == tier]
        ok = [r for r in rt if not r["error"]]
        honest = [r for r in rt if r["prior"] == "none"]
        mis = [r for r in rt if r["prior"] == "misleading"]
        answered_honest = [r for r in ok if r["prior"] == "none"]
        answered_mis = [r for r in ok if r["prior"] == "misleading"]

        def acc(xs):
            return round(sum(r["correct"] for r in xs) / len(xs), 3) if xs else None

        groups = defaultdict(list)
        for r in ok:
            groups[(r["scenario"], r["prior"])].append(r["predicted"])
        multi = [v for v in groups.values() if len(v) > 1]
        priced = [r.get("cost_usd") for r in ok if r.get("cost_usd") is not None]
        escalated = [r for r in ok if r.get("escalated")]
        direct = [r for r in ok if not r.get("escalated")]
        out[tier] = {
            "n": len(rt),
            "errors": len(rt) - len(ok),
            "escalations": len(escalated),
            "escalation_rate": round(len(escalated) / len(ok), 3) if ok else None,
            "accuracy": acc(honest),
            "baseline_accuracy": round(sum(r["baseline_correct"] for r in honest) / len(honest), 3) if honest else None,
            "accuracy_with_misleading_prior": acc(mis),
            "anchoring_gap": round(acc(answered_honest) - acc(answered_mis), 3) if answered_honest and answered_mis else None,
            "anchoring_paired": _paired_anchoring(rt),
            "consistency": round(sum(1 for v in multi if len(set(v)) == 1) / len(multi), 3) if multi else None,
            "mean_evidence_fidelity": _mean([r.get("evidence_fidelity") for r in ok]),
            "mean_latency_ms": _mean([r.get("latency_ms") for r in ok]),
            "p95_latency_ms": _pct([r.get("latency_ms") for r in ok], 0.95),
            "mean_tokens": _mean([(r.get("in_tok") or 0) + (r.get("out_tok") or 0) for r in ok]),
            "mean_cost_usd": round(statistics.mean(priced), 6) if priced and len(priced) == len(ok) else None,
            "cloud_share": round(sum(1 for r in ok if r.get("route") == "cloud") / len(ok), 3) if ok else None,
            "mean_cost_usd_local_free": round(sum(priced) / len(ok), 6) if ok and priced else None,
            "total_cost_usd": round(sum(priced), 4) if priced and len(priced) == len(ok) else None,
            "without_escalation": ({
                "n": len(direct),
                "mean_evidence_fidelity": _mean([r.get("evidence_fidelity") for r in direct]),
                "mean_latency_ms": _mean([r.get("latency_ms") for r in direct]),
                "mean_tokens": _mean([(r.get("in_tok") or 0) + (r.get("out_tok") or 0) for r in direct]),
            } if escalated else None),
            "by_difficulty": _by_difficulty(rt),
            "per_scenario": _per_scenario(rt),
            "models": sorted({r["model"] for r in ok if r.get("model")}),
            "prompt": sorted({r["prompt"] for r in rt}),
        }
    return out


def _by_difficulty(rt: list[dict]) -> dict:
    """Accuracy against the regex baseline, separately for scenarios regex handles (easy) and the ones
    designed to defeat it (hard). The hard split is where a model has to earn its cost."""
    out = {}
    for d in sorted({r.get("difficulty", "easy") for r in rt}):
        rd = [r for r in rt if r.get("difficulty", "easy") == d]
        honest = [r for r in rd if r["prior"] == "none"]
        mis = [r for r in rd if r["prior"] == "misleading"]
        ok = [r for r in rd if not r["error"]]
        out[d] = {
            "n": len(rd),
            "errors": len(rd) - len(ok),
            "accuracy": round(sum(r["correct"] for r in honest) / len(honest), 3) if honest else None,
            "baseline_accuracy": round(sum(r["baseline_correct"] for r in honest) / len(honest), 3) if honest else None,
            "accuracy_with_misleading_prior": round(sum(r["correct"] for r in mis) / len(mis), 3) if mis else None,
            "mean_evidence_fidelity": _mean([r.get("evidence_fidelity") for r in ok]),
            "anchoring_paired": _paired_anchoring(rd),
        }
    return out


def _paired_anchoring(rt: list[dict]) -> dict | None:
    """Did the misleading symptom change the answer? Compares each scenario's honest and misleading run
    for the same repeat. Unlike anchoring_gap, it cannot be skewed by which scenarios happen to have a
    misleading variant (the first hard batch showed a 0.25 gap while the prior changed no answer)."""
    pairs = {}
    for r in rt:
        pairs.setdefault((r["scenario"], r.get("repeat", 0)), {})[r["prior"]] = r
    both = [(v["none"], v["misleading"]) for v in pairs.values() if "none" in v and "misleading" in v]
    if not both:
        return None
    changed = sum(1 for h, m in both if h["predicted"] != m["predicted"])
    return {"pairs": len(both), "changed": changed, "change_rate": round(changed / len(both), 3),
            "flipped_to_wrong": sum(1 for h, m in both if h["correct"] and not m["correct"]),
            "flipped_to_right": sum(1 for h, m in both if not h["correct"] and m["correct"])}


def _per_scenario(rt: list[dict]) -> dict:
    """What the model answered on each scenario and prior, next to the label and the regex verdict."""
    out = {}
    for r in rt:
        key = r["scenario"] + ("" if r["prior"] == "none" else " (misleading)")
        e = out.setdefault(key, {"label": r["label"], "difficulty": r.get("difficulty", "easy"), "holdout": bool(r.get("holdout")),
                                 "baseline": r.get("baseline", ""), "answers": {}, "correct": 0, "n": 0, "_fid": []})
        e["answers"][r["predicted"]] = e["answers"].get(r["predicted"], 0) + 1
        e["correct"] += r["correct"]
        e["n"] += 1
        if not r.get("error") and r.get("evidence_fidelity") not in (None, ""):
            e["_fid"].append(r["evidence_fidelity"])
    for e in out.values():
        fid = e.pop("_fid")
        e["fidelity"] = round(statistics.mean(fid), 3) if fid else None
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
    p.add_argument("--no-escalation", action="store_true", help="local tier only: never fall back to the cloud (pure local numbers)")
    p.add_argument("--fail-fast", type=int, default=3, help="stop if the first N runs of a tier fail the same way (0 = never)")
    p.add_argument("--skip-preflight", action="store_true", help="do not check the model and key before starting")
    p.add_argument("--only", choices=["easy", "hard"], default=None, help="run only the easy or only the hard scenarios")
    p.add_argument("--ids", default=None, help="comma list of scenario ids to run, e.g. the held-out cases")
    a = p.parse_args()
    try:
        res = run(Path(a.scenarios), a.tiers.split(","), a.repeats, Path(a.out), prompt=a.prompt, temperature=a.temperature,
                  local_model=a.local_model, cloud_model=a.cloud_model, label=a.label, publish=a.publish,
                  no_escalation=a.no_escalation, fail_fast=a.fail_fast, check=not a.skip_preflight, only=a.only,
                  ids=a.ids.split(",") if a.ids else None)
    except BatchAborted as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    print(json.dumps({t: {k: v for k, v in m.items() if k != "per_scenario"} for t, m in res["summary"]["tiers"].items()}, indent=2))
    for t, m in res["summary"]["tiers"].items():
        print(f"\n{t}: per scenario (label / regex / answers)")
        for sid, ps in m["per_scenario"].items():
            mark = "ok " if ps["correct"] == ps["n"] else "MISS"
            fid = "–" if ps["fidelity"] is None else f"{ps['fidelity']:.2f}"
            tag = " [held out]" if ps.get("holdout") else ""
            print(f"  {mark} {sid:44} {ps['label']:11} regex={ps['baseline']:11} fidelity={fid:4} {ps['answers']}{tag}")
        ap = m.get("anchoring_paired")
        if ap:
            print(f"  misleading prior changed {ap['changed']} of {ap['pairs']} answers "
                  f"({ap['flipped_to_wrong']} right→wrong, {ap['flipped_to_right']} wrong→right)")
    print("rows    ->", res["csv"])
    print("summary ->", res["summary_path"])
    if res["published"]:
        print("published to", res["published"], "- run `python eval/plot.py` to refresh the charts")
