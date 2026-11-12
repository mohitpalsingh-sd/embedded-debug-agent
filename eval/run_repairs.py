"""The closed loop over every real lab fault: diagnose, propose, apply, build, flash, boot, verify, recover.

Runs unattended, so it only accepts a profile marked emulated: true (QEMU): approving every step in advance is
never allowed for a physical board. Each fault's branch is checked out first; at the end the source is returned
to its base branch and the known-good image restored.

    python eval/run_repairs.py --target lab/profiles/qemuarm64.yaml --label v2
"""
from __future__ import annotations

import argparse
import json
import shlex
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml  # noqa: E402

from agent import intake  # noqa: E402
from agent.config import Settings, make_llm_factory  # noqa: E402
from agent.cost import cost_usd, load_pricing  # noqa: E402
from agent.decision import DecisionModel  # noqa: E402
from agent.memory import CaseMemory  # noqa: E402
from agent.observe import logs  # noqa: E402
from agent.orchestrator import Orchestrator  # noqa: E402
from agent.repair import repair  # noqa: E402
from agent.target import Runner, load_profile  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def fmt_usd(v: float | None) -> str:
    return "–" if v is None else f"${v:.4f}"


def run(profile_path: Path, scenarios_path: Path, tier: str = "auto", label: str = "v2", capture_seconds: int | None = None,
        out_dir: Path = ROOT / "docs" / "results", factory=None) -> dict:
    settings = Settings()
    profile = load_profile(profile_path)
    if not profile.emulated:
        raise SystemExit("run_repairs approves every step in advance, so it accepts only profiles marked emulated: true")
    runner = Runner(profile.host)
    pricing = load_pricing(settings.pricing)
    scenarios = yaml.safe_load(scenarios_path.read_text())["scenarios"]
    src = shlex.quote(profile.source.path)
    rows, runs_dir = [], Path(tempfile.mkdtemp())
    try:
        for sc in (s for s in scenarios if s["label"] != "none"):   # the healthy control has nothing to repair
            name = Path(sc["log"]).stem
            rc, out = runner.run(f"git -C {src} checkout -q fault/{shlex.quote(name)}")
            if rc != 0:
                rows.append({"fault": name, "status": f"cannot check out fault/{name}: {out[:120]}", "verified": False})
                continue
            ctx = intake.build_context(symptom=sc.get("symptom"), platform=sc.get("platform", "unknown"))
            decision = DecisionModel.from_yaml(settings.capability_map, ctx.policy)
            if tier in ("local", "cloud"):
                decision.force(tier)
            llm = factory or make_llm_factory(settings, mock=tier == "mock")
            orch = Orchestrator(llm, decision, CaseMemory(runs_dir / "memory.json"), settings.prompts_dir, runs_dir,
                                triage_prompt=settings.triage_prompt)
            report = orch.run_triage(logs.load_log(ROOT / sc["log"]), ctx, source=sc["log"])
            res = repair(profile, runner, ROOT / sc["log"], report, llm, decision, settings.prompts_dir, lambda *_: True,
                         capture_seconds=capture_seconds, notify=lambda m, n=name: print(f"[{n}] {m}", flush=True), local_dir=runs_dir)
            fix_call = (res.get("fix") or {}).get("call") or {}
            costs = [c for c in (cost_usd(report["call"], pricing), cost_usd(fix_call, pricing) if fix_call else None) if c is not None]
            rows.append({
                "fault": name, "label": sc["label"], "diagnosed": report["triage"]["fault_class"],
                "fixable": (res.get("fix") or {}).get("proposal", {}).get("fixable"), "patch_applies": (res.get("fix") or {}).get("applies"),
                "verified": res.get("verified", False), "exact_restore": res.get("diff_vs_base", "x") == "",
                "diff_vs_golden": res.get("diff_vs_base", ""), "status": res["status"], "seconds": res["seconds"],
                "fix_model": fix_call.get("model"), "triage_model": report["call"]["model"],
                "cost_usd": round(sum(costs), 4) if costs else None,
                "checks": [f"{'ok' if c['ok'] else 'FAIL'}: {c['check']}" for c in res.get("verification", [])],
                "root_cause": (res.get("fix") or {}).get("proposal", {}).get("root_cause"),
                "change": (res.get("fix") or {}).get("proposal", {}).get("summary"),
                "patch": (res.get("fix") or {}).get("patch", ""),
                "steps": res.get("steps", []),
            })
    finally:
        runner.run(f"git -C {src} checkout -q {shlex.quote(profile.source.base_branch)}")
        runner.run(f"cd {shlex.quote(profile.workdir)} && {profile.recovery.script}", timeout=profile.recovery.timeout_s)
    summary = {"label": label, "created": datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"), "target": profile.name, "tier": tier,
               "n": len(rows), "verified": sum(1 for r in rows if r["verified"]),
               "exact_restore": sum(1 for r in rows if r.get("exact_restore")), "rows": rows}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"repairs-{label}.json").write_text(json.dumps(summary, indent=2))
    lines = [f"# Closed-loop repairs ({label})", "", f"{summary['verified']} of {summary['n']} faults fixed and verified by a fresh boot; "
             f"{summary['exact_restore']} restored the golden source exactly.", "",
             "| Fault | Diagnosed | Verified | Exact restore | Seconds | Cost | Status |", "|---|---|---|---|---|---|---|"]
    lines += [f"| {r['fault']} | {r.get('diagnosed', '–')} | {'yes' if r['verified'] else 'no'} | {'yes' if r.get('exact_restore') else 'no'} | "
              f"{r.get('seconds', '–')} | {fmt_usd(r.get('cost_usd'))} | {r['status']} |" for r in rows]
    (out_dir / f"repairs-{label}.md").write_text("\n".join(lines) + "\n")
    return summary


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="Run the closed loop over the real lab faults (emulated targets only).")
    a.add_argument("--target", default=str(ROOT / "lab" / "profiles" / "qemuarm64.yaml"))
    a.add_argument("--scenarios", default=str(ROOT / "eval" / "scenarios_real.yaml"))
    a.add_argument("--tier", default="auto")
    a.add_argument("--label", default="v2")
    a.add_argument("--capture-seconds", type=int, default=None)
    args = a.parse_args()
    s = run(Path(args.target), Path(args.scenarios), args.tier, args.label, args.capture_seconds)
    print((ROOT / "docs" / "results" / f"repairs-{args.label}.md").read_text())
