"""Charts and a results table from published batches in docs/results/.

Reads every docs/results/*.summary.json (written by `run_eval.py --label NAME --publish`),
writes docs/results/deployment.png and regenerates docs/results/README.md.

    python eval/plot.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "results"


def load(results_dir: Path = RESULTS) -> list[dict]:
    entries = []
    for p in sorted(results_dir.glob("*.summary.json")):
        s = json.loads(p.read_text())
        tiers = s.get("tiers", {})
        for tier, m in tiers.items():
            name = s.get("label") or p.stem.replace(".summary", "")
            entries.append({**m, "name": name if len(tiers) == 1 else f"{name} ({tier})", "tier": tier, "file": p.name,
                            "model": ", ".join(m.get("models") or []) or s.get("args", {}).get("local_model", ""),
                            "prompt": ", ".join(m.get("prompt") or []), "temperature": s.get("args", {}).get("temperature"),
                            "source": s.get("source")})
    return entries


def fmt(v, kind="f2"):
    if v is None:
        return "–"
    return {"f2": f"{v:.2f}", "pct": f"{v:.0%}", "s": f"{v / 1000:.1f} s", "int": f"{v:,.0f}", "usd": f"${v:.4f}"}[kind]


def table(entries: list[dict]) -> str:
    head = ("| Batch | Tier | Model | Prompt | n | Errors | Accuracy | Baseline | Misleading prior | Fidelity | "
            "Consistency | Latency | Tokens | Cost per call | Finished on cloud |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")
    rows = []
    for e in entries:
        rows.append(f"| {e['name']} | {e['tier']} | {e['model'] or '–'} | {e['prompt'] or '–'} | {e.get('n', '–')} | "
                    f"{e.get('errors', '–') if e.get('errors') is not None else '–'} | {fmt(e.get('accuracy'))} | "
                    f"{fmt(e.get('baseline_accuracy'))} | {fmt(e.get('accuracy_with_misleading_prior'))} | "
                    f"{fmt(e.get('mean_evidence_fidelity'))} | {fmt(e.get('consistency'))} | {fmt(e.get('mean_latency_ms'), 's')} | "
                    f"{fmt(e.get('mean_tokens'), 'int')} | {fmt(e.get('mean_cost_usd'), 'usd')} | "
                    f"{(str(e['escalations']) + ' of ' + str(e['n'] - (e.get('errors') or 0))) if e.get('escalations') else '–'} |")
    return head + "\n".join(rows) + "\n"


def difficulty_table(entries: list[dict]) -> str:
    rows = [e for e in entries if e.get("by_difficulty")]
    if not rows:
        return ""
    head = ("| Batch | Easy accuracy | Easy regex | Hard accuracy | Hard regex | Hard, misleading prior | Hard fidelity | Hard errors |\n"
            "|---|---|---|---|---|---|---|---|\n")
    out = []
    for e in rows:
        ez, hd = e["by_difficulty"].get("easy", {}), e["by_difficulty"].get("hard", {})
        out.append(f"| {e['name']} | {fmt(ez.get('accuracy'))} | {fmt(ez.get('baseline_accuracy'))} | {fmt(hd.get('accuracy'))} | "
                   f"{fmt(hd.get('baseline_accuracy'))} | {fmt(hd.get('accuracy_with_misleading_prior'))} | "
                   f"{fmt(hd.get('mean_evidence_fidelity'))} | {hd.get('errors', '–') if hd else '–'} |")
    intro = "Hard scenarios are built so the regex baseline is wrong or blind; this is where a model earns its cost."
    return f"\n## By difficulty\n\n{intro}\n\n" + head + "\n".join(out) + "\n"


def chart(entries: list[dict], out: Path) -> None:
    names = [e["name"] for e in entries]
    hard = [e for e in entries if (e.get("by_difficulty") or {}).get("hard")]
    fig, axes = plt.subplots(1, 3 if hard else 2, figsize=(18 if hard else 12, 4.6))
    a1, a2 = axes[0], axes[1]
    x = range(len(entries))
    w = 0.38
    a1.bar([i - w / 2 for i in x], [e.get("accuracy") or 0 for e in entries], w, label="accuracy", color="#1c6a86")
    a1.bar([i + w / 2 for i in x], [e.get("mean_evidence_fidelity") or 0 for e in entries], w, label="evidence fidelity", color="#2f7d4f")
    a1.set_xticks(list(x), names, rotation=25, ha="right", fontsize=8)
    a1.set_ylim(0, 1.05)
    a1.set_title("Quality per batch")
    a1.legend(fontsize=8, loc="lower right")
    for e in entries:
        lat, fid = e.get("mean_latency_ms"), e.get("mean_evidence_fidelity")
        if lat is None or fid is None:
            continue
        a2.scatter(lat / 1000, fid, s=max(30, (e.get("mean_tokens") or 0) / 15), alpha=0.75,
                   color="#6b4fbb" if e["tier"] == "cloud" else "#1f8a70")
        tag = f"{e['name']} (+{e['escalations']} on cloud)" if e.get("escalations") else e["name"]
        a2.annotate(tag, (lat / 1000, fid), textcoords="offset points", xytext=(6, 4), fontsize=8)
    a2.set_xlabel("seconds per call (lower is better)")
    a2.set_ylabel("evidence fidelity")
    a2.set_ylim(0, 1.08)
    a2.set_xlim(left=0)
    a2.set_title("Cost against quality (marker size = tokens; teal local, violet cloud)")
    if hard:
        a3 = axes[2]
        hx = range(len(hard))
        a3.bar([i - w / 2 for i in hx], [e["by_difficulty"]["hard"].get("accuracy") or 0 for e in hard], w, label="model", color="#1f8a70")
        a3.bar([i + w / 2 for i in hx], [e["by_difficulty"]["hard"].get("baseline_accuracy") or 0 for e in hard], w, label="regex baseline", color="#9aa6ae")
        a3.set_xticks(list(hx), [e["name"] for e in hard], rotation=25, ha="right", fontsize=8)
        a3.set_ylim(0, 1.05)
        a3.set_title("Hard scenarios: accuracy against the regex baseline")
        a3.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def main(results_dir: Path = RESULTS) -> int:
    entries = load(results_dir)
    if not entries:
        print(f"No *.summary.json in {results_dir}. Publish a batch first: run_eval.py --label NAME --publish")
        return 1
    chart(entries, results_dir / "deployment.png")
    notes = [f"- **{e['name']}**: {e['source']}" for e in entries if e.get("source")]
    for e in entries:
        w = e.get("without_escalation")
        if w:
            notes.append(f"- **{e['name']}**: {e['escalations']} call(s) failed twice locally and were answered by the cloud. "
                         f"The {w['n']} calls that stayed local: fidelity {fmt(w.get('mean_evidence_fidelity'))}, "
                         f"latency {fmt(w.get('mean_latency_ms'), 's')}, tokens {fmt(w.get('mean_tokens'), 'int')}. "
                         "Rerun with --no-escalation for a pure local measurement.")
    (results_dir / "README.md").write_text(
        "# Results\n\nPublished evaluation batches. Regenerate with `python eval/plot.py` after "
        "`python eval/run_eval.py ... --label NAME --publish`. Dashes mean the metric did not exist yet "
        "or no prices are set in `config/pricing.yaml`.\n\n![Deployment study](deployment.png)\n\n"
        + table(entries) + difficulty_table(entries) + ("\n## Notes\n\n" + "\n".join(notes) + "\n" if notes else ""))
    print(f"wrote {results_dir / 'deployment.png'} and {results_dir / 'README.md'} from {len(entries)} batch(es)")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else RESULTS))
