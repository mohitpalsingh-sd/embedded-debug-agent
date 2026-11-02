"""Command-line interface. `python -m agent.cli --help` or, after `pip install -e .`, `eda --help`."""
from __future__ import annotations

import os
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent import intake
from agent.config import Settings, make_llm_factory
from agent.cost import cost_usd, load_pricing
from agent.decision import DecisionModel
from agent.memory import CaseMemory
from agent.observe import logs, rules
from agent.orchestrator import Orchestrator

app = typer.Typer(help="Autonomous Embedded Debug Agent — Phase 1: T0 triage from captured serial logs.", no_args_is_help=True)
memory_app = typer.Typer(help="Inspect and promote case memory.")
app.add_typer(memory_app, name="memory")
console = Console()


def _orchestrator(settings: Settings, ctx, tier: str, prompt: str | None = None) -> Orchestrator:
    mock = tier == "mock"
    decision = DecisionModel.from_yaml(settings.capability_map, ctx.policy)
    if tier in ("local", "cloud"):
        decision.force(tier)
    decision.cloud_configured = mock or bool(os.environ.get("ANTHROPIC_API_KEY"))
    factory = make_llm_factory(settings, mock=mock)
    return Orchestrator(factory, decision, CaseMemory(settings.memory_path), settings.prompts_dir, settings.runs_dir,
                        triage_prompt=prompt or settings.triage_prompt)


@app.command()
def triage(
    log: Path = typer.Argument(..., exists=True, help="Captured serial log or journal export"),
    symptom: str | None = typer.Option(None, help="What the user observed (a prior, not truth)"),
    suspect: str | None = typer.Option(None, help="What the user thinks caused it (one candidate among others)"),
    image: str | None = typer.Option(None, help="Image or kernel string the user believes is flashed"),
    good_image: str | None = typer.Option(None, help="Last known-good image, for regression work"),
    build_tree: Path | None = typer.Option(None, help="Yocto build tree for buildhistory and vmlinux (Phase 2)"),
    platform: str = typer.Option("unknown", help="Platform tag for case memory, e.g. qcom-rb3gen2, qemuarm64"),
    tier: str = typer.Option("auto", help="auto | local | cloud | mock"),
    offline: bool = typer.Option(False, help="No connectivity: cloud tier barred"),
    privacy: bool = typer.Option(False, help="Logs may not leave the bench: cloud tier barred"),
    prompt: str | None = typer.Option(None, help="Triage prompt version, e.g. v1 or v2 (default from EDA_TRIAGE_PROMPT)"),
    temperature: float | None = typer.Option(None, help="Sampling temperature (default from EDA_TEMPERATURE, 0)"),
):
    """Classify a failure from a captured log (T0 only; nothing touches a board)."""
    settings = Settings()
    if temperature is not None:
        settings = settings.model_copy(update={"temperature": temperature})
    ctx = intake.build_context(symptom, suspect, image, good_image, str(build_tree) if build_tree else None, platform, offline, privacy)
    orch = _orchestrator(settings, ctx, tier, prompt)
    report = orch.run_triage(logs.load_log(log), ctx, source=str(log))
    report["cost_usd"] = cost_usd(report["call"], load_pricing(settings.pricing))
    _render(report)


@app.command()
def baseline(log: Path = typer.Argument(..., exists=True)):
    """Rule-based classification only. The LLM has to beat this."""
    lines = logs.load_log(log)
    ev = logs.extract_evidence(lines)
    console.print(f"[bold]{rules.classify(ev).value}[/bold]  ({len(ev)} evidence lines, kernel {logs.parse_kernel_banner(lines)})")
    for e in ev[:10]:
        console.print(f"  L{e.line_no:04d} [{e.tag}] {e.text}")


@memory_app.command("list")
def memory_list():
    settings = Settings()
    mem = CaseMemory(settings.memory_path)
    t = Table("signature", "platform", "class", "confidence", "provenance", "trusted")
    for e in mem.entries:
        t.add_row(e.signature, e.platform, e.fault_class.value, f"{e.confidence:.2f}", e.provenance, "yes" if e.trusted else "no")
    console.print(t)


@memory_app.command("promote")
def memory_promote(signature: str, platform: str):
    """Human validation: mark an entry trusted so it can serve the no-LLM route."""
    settings = Settings()
    ok = CaseMemory(settings.memory_path).promote(signature, platform)
    console.print("promoted" if ok else "no such entry")


def _render(report: dict) -> None:
    tri, call = report["triage"], report["call"]
    head = (f"[bold]{tri['fault_class']}[/bold]  confidence {tri['confidence']:.2f}   "
            f"tier={call['tier']} model={call['model']} attempts={call['attempts']} escalated={call['escalated']} "
            f"latency={call['latency_ms']:.0f}ms tokens={call['input_tokens']}/{call['output_tokens']}"
            + (f" cost=${report['cost_usd']:.4f}" if report.get("cost_usd") is not None else ""))
    console.print(Panel(head, title="Triage"))
    if report.get("route_reason"):
        console.print(f"[dim]route: {report['route_reason']}[/dim]")
    console.print(tri["summary"])
    t = Table("line", "evidence", "why")
    for e in tri["evidence"]:
        t.add_row(f"L{e['line_no']:04d}", e["text"], e["why"])
    console.print(t)
    console.print(f"baseline (rules): {report['baseline_rule_class']}  agrees={report['agrees_with_baseline']}   prompt={report['prompt_version']}")
    ec = report["evidence_check"]
    color = "green" if ec["fidelity"] == 1.0 else "red"
    console.print(f"[{color}]evidence fidelity: {ec['ok']}/{ec['total']} cited lines are real and verbatim ({ec['fidelity']:.2f})[/{color}]")
    for d in ec["details"]:
        if d["verdict"] != "ok":
            hint = f" (text actually at L{d['text_found_at']:04d})" if d["text_found_at"] else ""
            console.print(f"  [red]L{d['line_no']:04d}: {d['verdict']}{hint}[/red]")
    if tri.get("notes"):
        console.print(f"[yellow]notes:[/yellow] {tri['notes']}")
    if report.get("image_identity_note"):
        console.print(f"[red]{report['image_identity_note']}[/red]")
    console.print(f"[dim]saved {report.get('saved_to')}[/dim]")


if __name__ == "__main__":
    app()
