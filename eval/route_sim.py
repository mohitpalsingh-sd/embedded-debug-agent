"""Counterfactual routing: what accuracy, cost and time would each routing policy have given, using runs
already made? No model is called.

Every scenario was run on both tiers with the same prompt, so for each (scenario, prior, repeat) we know
what local said and what the cloud said. A policy looks only at what is known before a model call (the
regex evidence tags), picks a tier, and takes that tier's logged answer, cost and latency. This is how a
decision-model rule is tried before it goes into config/capability_map.yaml.

    python eval/route_sim.py \\
      --local docs/results/local-8b-v2.csv docs/results/hard-local-8b-v2.csv \\
      --cloud docs/results/cloud-v2.csv docs/results/hard-cloud-v2.csv \\
      --out docs/results/routing.md

Assumptions, stated in the output too: a call routed to the cloud makes no local call first (so its
latency is the cloud latency alone); local calls cost $0 unless their rows carry a price; a failed run
counts as wrong.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml  # noqa: E402

from agent.observe import logs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def scenario_features(scenarios_path: Path) -> dict[str, dict]:
    """Per scenario: the evidence tags regex finds (known before any model call), difficulty, held-out flag."""
    out = {}
    for sc in yaml.safe_load(scenarios_path.read_text())["scenarios"]:
        ev = logs.extract_evidence(logs.load_log(ROOT / sc["log"]))
        out[sc["id"]] = {"tags": sorted({e.tag for e in ev}), "difficulty": sc.get("difficulty", "easy"),
                         "holdout": bool(sc.get("holdout"))}
    return out


def load_rows(paths: list[Path]) -> dict[tuple, dict]:
    rows = {}
    for p in paths:
        with p.open() as f:
            for r in csv.DictReader(f):
                rows[(r["scenario"], r["prior"], r["repeat"])] = r
    return rows


POLICIES: dict[str, Callable[[dict], str]] = {
    "all local": lambda f: "local",
    "all cloud": lambda f: "cloud",
    "competing tags → cloud": lambda f: "cloud" if len(f["tags"]) >= 2 else "local",
    "no evidence → cloud": lambda f: "cloud" if not f["tags"] else "local",
    "competing tags or no evidence → cloud": lambda f: "cloud" if len(f["tags"]) != 1 else "local",
}


def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def simulate(local: dict, cloud: dict, feats: dict) -> list[dict]:
    keys = sorted(set(local) & set(cloud))
    results = []
    policies = dict(POLICIES)
    # not deployable (it needs the answer): the cheapest policy that gets everything the cloud would get
    policies["oracle (needs the answer, not deployable)"] = None
    for name, pol in policies.items():
        picked = []
        for k in keys:
            f = feats.get(k[0], {"tags": [], "difficulty": "easy", "holdout": False})
            if pol is None:
                tier = "local" if local[k]["correct"] == "1" else "cloud"
            else:
                tier = pol(f)
            r = local[k] if tier == "local" else cloud[k]
            picked.append({"tier": tier, "correct": int(r["correct"] == "1"), "lat": _num(r.get("latency_ms")),
                           "cost": _num(r.get("cost_usd")), "difficulty": f["difficulty"], "holdout": f["holdout"]})
        results.append({"policy": name, **_score(picked)})
    return results


def _score(picked: list[dict]) -> dict:
    def acc(xs):
        return round(sum(p["correct"] for p in xs) / len(xs), 3) if xs else None
    lats = sorted(p["lat"] for p in picked)
    p95 = lats[min(len(lats) - 1, max(0, math.ceil(0.95 * len(lats)) - 1))] if lats else None
    return {
        "n": len(picked),
        "accuracy": acc(picked),
        "accuracy_easy": acc([p for p in picked if p["difficulty"] == "easy"]),
        "accuracy_hard": acc([p for p in picked if p["difficulty"] == "hard"]),
        "cloud_share": round(sum(p["tier"] == "cloud" for p in picked) / len(picked), 3) if picked else None,
        "cost_per_call": round(sum(p["cost"] for p in picked) / len(picked), 5) if picked else None,
        "mean_s": round(sum(p["lat"] for p in picked) / len(picked) / 1000, 1) if picked else None,
        "p95_s": round(p95 / 1000, 1) if p95 is not None else None,
    }


RULE = "competing tags → cloud"


def compare(local: dict, cloud: dict, actual: dict, feats: dict) -> dict:
    """Live check (step 3): the rule's prediction from the replay against a live --tiers auto batch.
    Compared on the runs present in all three files; differences are listed run by run."""
    keys = sorted(set(local) & set(cloud) & set(actual))
    pred, live, diffs = [], [], []
    for k in keys:
        f = feats.get(k[0], {"tags": [], "difficulty": "easy", "holdout": False})
        tier = POLICIES[RULE](f)
        r = local[k] if tier == "local" else cloud[k]
        a = actual[k]
        live_tier = "cloud" if a.get("route") == "cloud" else "local"
        escalated = str(a.get("escalated", "")).lower() in ("true", "1")
        base = {"difficulty": f["difficulty"], "holdout": f["holdout"]}
        pred.append({**base, "tier": tier, "correct": int(r["correct"] == "1"), "lat": _num(r.get("latency_ms")), "cost": _num(r.get("cost_usd"))})
        live.append({**base, "tier": live_tier, "correct": int(a["correct"] == "1"), "lat": _num(a.get("latency_ms")), "cost": _num(a.get("cost_usd"))})
        if live_tier != tier or pred[-1]["correct"] != live[-1]["correct"]:
            note = ("local failed twice and escalated" if escalated else "tier differs") if live_tier != tier else \
                   ("live run failed" if a.get("error") else "same tier, different answer")
            diffs.append({"scenario": k[0], "prior": k[1], "repeat": k[2], "predicted": f"{tier}, {'right' if pred[-1]['correct'] else 'wrong'}",
                          "live": f"{live_tier}, {'right' if live[-1]['correct'] else 'wrong'}", "note": note})
    return {"n": len(keys), "predicted": _score(pred), "live": _score(live), "diffs": diffs}


def check_markdown(c: dict) -> str:
    def f(v, kind="f"):
        if v is None:
            return "–"
        return {"f": f"{v:.2f}", "pct": f"{v:.0%}", "usd": f"${v:.4f}", "s": f"{v:.1f} s"}[kind]
    rows = []
    for name, s in (("Predicted by replay", c["predicted"]), ("Live batch", c["live"])):
        rows.append(f"| {name} | {f(s['accuracy'])} | {f(s['accuracy_easy'])} | {f(s['accuracy_hard'])} | {f(s['cloud_share'], 'pct')} | "
                    f"{f(s['cost_per_call'], 'usd')} | {f(s['mean_s'], 's')} | {f(s['p95_s'], 's')} |")
    p, lv = c["predicted"], c["live"]
    held = abs((lv["accuracy"] or 0) - (p["accuracy"] or 0)) <= 0.03 and abs((lv["cloud_share"] or 0) - (p["cloud_share"] or 0)) <= 0.05
    verdict = ("The replay held: live accuracy is within 0.03 and the share sent to the cloud within 5 points of the prediction."
               if held else "The live batch differs from the replay by more than the tolerance; the rows below show where.")
    diffs = "\n".join(f"| {d['scenario']} | {d['prior']} | {d['repeat']} | {d['predicted']} | {d['live']} | {d['note']} |" for d in c["diffs"])
    return (f"# Routing rule: replay against live\n\nRule: {RULE}. {c['n']} runs present in the replay files and the live batch.\n\n"
            "| | Accuracy | Easy | Hard | To cloud | Cost per call | Mean time | p95 time |\n|---|---|---|---|---|---|---|---|\n"
            + "\n".join(rows) + f"\n\n{verdict}\n\n## Runs where live differs from the replay\n\n"
            + ("| Scenario | Prior | Repeat | Predicted | Live | Why |\n|---|---|---|---|---|---|\n" + diffs if diffs else "None.") + "\n")


def markdown(results: list[dict], feats: dict, n_keys: int) -> str:
    def f(v, kind="f"):
        if v is None:
            return "–"
        return {"f": f"{v:.2f}", "pct": f"{v:.0%}", "usd": f"${v:.4f}", "s": f"{v:.1f} s"}[kind]
    head = ("| Policy | Accuracy | Easy | Hard | Sent to cloud | Cost per call | Mean time | p95 time |\n"
            "|---|---|---|---|---|---|---|---|\n")
    body = "\n".join(f"| {r['policy']} | {f(r['accuracy'])} | {f(r['accuracy_easy'])} | {f(r['accuracy_hard'])} | "
                     f"{f(r['cloud_share'], 'pct')} | {f(r['cost_per_call'], 'usd')} | {f(r['mean_s'], 's')} | {f(r['p95_s'], 's')} |"
                     for r in results)
    tags = "\n".join(f"| {sid} | {v['difficulty']}{' (held out)' if v['holdout'] else ''} | {', '.join(v['tags']) or 'none'} |"
                     for sid, v in feats.items())
    return ("# Routing policies, simulated from logged runs\n\n"
            f"{n_keys} runs that exist on both tiers. Each policy sees only the regex evidence tags, which are known "
            "before any model call. No model was called to make this table.\n\n" + head + body +
            "\n\nAssumptions: a call sent to the cloud makes no local call first; local calls cost $0 unless their rows "
            "carry a price; a failed run counts as wrong. The oracle needs to know the answer, so it only marks the ceiling.\n\n"
            "## Evidence tags per scenario\n\n| Scenario | Difficulty | Tags |\n|---|---|---|\n" + tags + "\n")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Simulate routing policies over logged local and cloud runs.")
    p.add_argument("--local", nargs="+", required=True, type=Path, help="CSV files from local-tier batches")
    p.add_argument("--cloud", nargs="+", required=True, type=Path, help="CSV files from cloud-tier batches, same scenarios")
    p.add_argument("--scenarios", default=str(ROOT / "eval" / "scenarios.yaml"), type=Path)
    p.add_argument("--out", type=Path, help="also write the Markdown table here, e.g. docs/results/routing.md")
    p.add_argument("--actual", nargs="+", type=Path, help="CSV files from a live --tiers auto batch, to check the rule's prediction")
    p.add_argument("--check-out", type=Path, help="write the replay-against-live comparison here")
    a = p.parse_args(argv)
    local, cloud = load_rows(a.local), load_rows(a.cloud)
    feats = scenario_features(a.scenarios)
    n = len(set(local) & set(cloud))
    if not n:
        print("No runs appear in both the local and the cloud files; nothing to compare.", file=sys.stderr)
        return 2
    md = markdown(simulate(local, cloud, feats), feats, n)
    print(md)
    if a.out:
        a.out.write_text(md)
        print(f"wrote {a.out}")
    if a.actual:
        cmd = check_markdown(compare(local, cloud, load_rows(a.actual), feats))
        print(cmd)
        if a.check_out:
            a.check_out.write_text(cmd)
            print(f"wrote {a.check_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
