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
target_app = typer.Typer(help="Target profiles: where the source lives and how to build, flash, recover and boot.")
app.add_typer(target_app, name="target")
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
    console.print(f"[bold]{rules.classify(ev, lines).value}[/bold]  ({len(ev)} evidence lines, kernel {logs.parse_kernel_banner(lines)})")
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
    if call["model"] is None:  # healthy boot or trusted memory: no model was asked, so there is nothing to meter
        head = f"[bold]{tri['fault_class']}[/bold]  confidence {tri['confidence']:.2f}   tier={call['tier']}  no model called"
    else:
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



@target_app.command("check")
def target_check(profile: Path = typer.Argument(..., exists=True, help="Target profile YAML")):
    """Read-only checks: the host answers over SSH, the scripts exist, the source is a git repository."""
    from agent.target import Runner, check_profile, load_profile

    p = load_profile(profile)
    results = check_profile(p, Runner(p.host))
    for name, ok, detail in results:
        console.print(f"{'[green]ok  [/green]' if ok else '[red]FAIL[/red]'} {name}" + ("" if ok else f"  [dim]{detail}[/dim]"))
    raise typer.Exit(0 if all(ok for _, ok, _ in results) else 1)


@app.command()
def fix(
    log: Path = typer.Argument(..., exists=True, help="Serial log of the failing boot"),
    target: Path = typer.Option(..., exists=True, help="Target profile YAML (source tree and scripts)"),
    symptom: str | None = typer.Option(None, help="What you observed (a prior, not ground truth)"),
    platform: str = typer.Option("unknown"),
    tier: str = typer.Option("auto", help="auto | local | cloud | mock"),
    prompt: str | None = typer.Option(None, help="Triage prompt version (default EDA_TRIAGE_PROMPT)"),
    fix_prompt: str = typer.Option("v1", help="Fix prompt version"),
    source_branch: str | None = typer.Option(None, help="Check out this branch of the source tree first, e.g. fault/missing-modem-conf"),
    offline: bool = typer.Option(False), privacy: bool = typer.Option(False),
):
    """Diagnose a failing boot, then propose a fix to the target's source. Proposal only: nothing is applied (T3)."""
    import json
    from datetime import UTC, datetime

    from rich.syntax import Syntax

    from agent.fix import run_fix
    from agent.schemas import TriageResult
    from agent.target import Runner, load_profile

    settings = Settings()
    profile = load_profile(target)
    runner = Runner(profile.host)
    if source_branch:
        import shlex
        rc, out = runner.run(f"git -C {shlex.quote(profile.source.path)} checkout -q {shlex.quote(source_branch)}")
        if rc != 0:
            console.print(f"[red]cannot check out {source_branch}:[/red] {out}")
            raise typer.Exit(1)
    ctx = intake.build_context(symptom, None, None, None, None, platform, offline, privacy)
    orch = _orchestrator(settings, ctx, tier, prompt)
    lines = logs.load_log(log)
    report = orch.run_triage(lines, ctx, source=str(log))
    _render(report)
    triage = TriageResult.model_validate(report["triage"])
    if triage.fault_class.value == "none":
        console.print("[green]No failure found: nothing to fix.[/green]")
        return

    console.print(f"[dim]reading the source tree at {profile.source.path} on {profile.host or 'this machine'}...[/dim]")
    excerpt = logs.excerpt(lines, logs.extract_evidence(lines))
    out_fix = run_fix(profile, runner, triage, excerpt, orch.llm_factory, orch.decision, settings.prompts_dir, fix_prompt)
    proposal, record, route = out_fix["proposal"], out_fix["record"], out_fix["route"]
    patch, applies, apply_msg, gate = out_fix["patch"], out_fix["applies"], out_fix["apply_check"], out_fix["gate"]

    head = (f"[bold]{'fixable' if proposal.fixable else 'not fixable here'}[/bold]  confidence {proposal.confidence:.2f}   "
            f"tier={record.tier.value} model={record.model} attempts={record.attempts} latency={record.latency_ms:.0f}ms")
    console.print(Panel(head, title="Fix proposal"))
    if route:
        console.print(f"[dim]route: {route}[/dim]")
    console.print(f"[bold]Root cause:[/bold] {proposal.root_cause}\n[bold]Change:[/bold] {proposal.summary}\n[bold]Risk:[/bold] {proposal.risk}")
    if patch:
        console.print(Syntax(patch, "diff", theme="ansi_dark", word_wrap=True))
        verdict = "[green]applies cleanly[/green]" if applies else f"[red]does not apply[/red] {apply_msg}"
        console.print(f"git apply --check on {profile.host or 'this machine'}: {verdict}")
    console.print("[bold]Verify in the next boot log:[/bold] must contain " + (", ".join(repr(v) for v in proposal.verify_must_contain) or "-")
                  + "; must not contain " + (", ".join(repr(v) for v in proposal.verify_must_not_contain) or "-"))
    console.print(Panel("\n".join(f"{k}: {v}" for k, v in gate.items()), title="Gate: T3 pre-approval statement"))

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(settings.runs_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"fix_{stamp}.json").write_text(json.dumps({
        "log": str(log), "target": profile.name, "triage": report["triage"], "proposal": proposal.model_dump(mode="json"),
        "call": record.model_dump(mode="json"), "route": route, "patch_applies": applies, "apply_check": apply_msg, "gate": gate}, indent=2))
    if patch:
        (out / f"fix_{stamp}.patch").write_text(patch)
    console.print(f"[dim]saved {out / f'fix_{stamp}.json'}" + (" and .patch" if patch else "") + "[/dim]")




@app.command("repair")
def repair_cmd(
    log: Path = typer.Argument(..., exists=True, help="Serial log of the failing boot"),
    target: Path = typer.Option(..., exists=True, help="Target profile YAML (source tree and scripts)"),
    symptom: str | None = typer.Option(None, help="What you observed (a prior, not ground truth)"),
    platform: str = typer.Option("unknown"),
    tier: str = typer.Option("auto", help="auto | local | cloud | mock"),
    prompt: str | None = typer.Option(None, help="Triage prompt version (default EDA_TRIAGE_PROMPT)"),
    fix_prompt: str = typer.Option("v1", help="Fix prompt version"),
    source_branch: str | None = typer.Option(None, help="Check out this branch of the source tree first"),
    approve_all: bool = typer.Option(False, help="Approve every step in advance; only for profiles marked emulated: true"),
    capture_seconds: int | None = typer.Option(None, help="How long to record the new boot (default: the boot script's)"),
    offline: bool = typer.Option(False), privacy: bool = typer.Option(False),
):
    """Diagnose, propose a fix, then apply, build, flash, boot and verify it, with your approval at each step (T3)."""
    import json
    import shlex

    from rich.syntax import Syntax

    from agent.repair import repair as run_repair
    from agent.target import Runner, load_profile

    settings = Settings()
    profile = load_profile(target)
    if profile.manual_flash:
        console.print(f"[red]{profile.name} is flashed by hand, so the agent cannot close the loop on it.[/red] Use "
                      "[bold]eda fix[/bold] for the proposal, apply it, build and write the card yourself, capture the "
                      "next boot, then [bold]eda verify OLD_LOG NEW_LOG --fix runs/fix_<stamp>.json[/bold].")
        raise typer.Exit(2)
    if approve_all and not profile.emulated:
        console.print("[red]--approve-all is accepted only for profiles marked emulated: true (QEMU), never a physical board.[/red]")
        raise typer.Exit(2)
    runner = Runner(profile.host)
    if source_branch:
        rc, out = runner.run(f"git -C {shlex.quote(profile.source.path)} checkout -q {shlex.quote(source_branch)}")
        if rc != 0:
            console.print(f"[red]cannot check out {source_branch}:[/red] {out}")
            raise typer.Exit(1)
    ctx = intake.build_context(symptom, None, None, None, None, platform, offline, privacy)
    orch = _orchestrator(settings, ctx, tier, prompt)
    report = orch.run_triage(logs.load_log(log), ctx, source=str(log))
    _render(report)

    def approve(step: str, stmt: dict) -> bool:
        if approve_all:
            console.print(f"[dim]{step}: approved in advance (--approve-all on an emulated target)[/dim]")
            return True
        keys = ("description", "hypothesis", "expected_observation", "refuting_observation", "command", "recovery_precondition")
        console.print(Panel("\n".join(f"{k}: {stmt.get(k)}" for k in keys), title=f"Gate T3: {step}"))
        if stmt.get("patch"):
            console.print(Syntax(stmt["patch"], "diff", theme="ansi_dark", word_wrap=True))
        return typer.confirm(f"Approve: {step}?", default=(step == "recover"))

    out = run_repair(profile, runner, log, report, orch.llm_factory, orch.decision, settings.prompts_dir, approve, fix_prompt,
                     capture_seconds, notify=lambda m: console.print(f"[dim]{m}[/dim]"), local_dir=settings.runs_dir)
    t = Table(title="Repair steps")
    for col in ("step", "ok", "seconds", "detail"):
        t.add_column(col)
    for st in out["steps"]:
        t.add_row(st["step"], "[green]yes[/green]" if st["ok"] else "[red]no[/red]", str(st["seconds"]), (st.get("detail") or "")[:90])
    console.print(t)
    for st in out["steps"]:
        if not st["ok"] and st.get("detail"):
            console.print(Panel(st["detail"], title=f"{st['step']}: output", border_style="red"))
    for c in out["verification"]:
        console.print(f"{'[green]ok  [/green]' if c['ok'] else '[red]FAIL[/red]'} {c['check']} {c.get('detail', '')}")
    colour = "green" if out.get("verified") else "yellow"
    console.print(Panel(f"[bold {colour}]{out['status']}[/bold {colour}]  ({out['seconds']} s)", title="Result"))
    path = Path(settings.runs_dir) / f"repair_{out['stamp']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2, default=str))
    console.print(f"[dim]saved {path}[/dim]")



@app.command("verify")
def verify_cmd(
    old_log: Path = typer.Argument(..., exists=True, help="Serial log of the failing boot"),
    new_log: Path = typer.Argument(..., exists=True, help="Serial log of the boot after the fix"),
    fix: Path | None = typer.Option(None, exists=True, help="The fix_<stamp>.json that eda fix saved: its success and failure lines are checked"),
    baseline: Path | None = typer.Option(None, exists=True, help="A healthy boot log: its lines never count as the failure still being present"),
    must_contain: list[str] = typer.Option(["login:"], help="Text the new boot must contain (repeatable)"),
):
    """Check a fix applied and flashed by hand: compare the failing boot with the boot after the fix (no model is called)."""
    import json
    from datetime import UTC, datetime

    from agent.repair import verify
    from agent.schemas import FixProposal

    old_lines, new_lines = logs.load_log(old_log), logs.load_log(new_log)
    if fix:
        proposal = FixProposal.model_validate(json.loads(fix.read_text())["proposal"])
    else:
        proposal = FixProposal(fixable=False, root_cause="(no proposal given)", summary="", risk="", confidence=0.0)
    base = logs.load_log(baseline) if baseline else None
    checks = verify(old_lines, new_lines, proposal, must_contain, [], True, base)
    new_ev = logs.extract_evidence(new_lines)
    healthy = rules.classify(new_ev, new_lines).value
    for c in checks:
        console.print(f"{'[green]ok  [/green]' if c['ok'] else '[red]FAIL[/red]'} {c['check']} {c.get('detail', '')}")
    console.print(f"[dim]rule baseline on the new boot: {healthy} ({len(new_ev)} failure lines)[/dim]")
    verified = all(c["ok"] for c in checks)
    colour = "green" if verified else "yellow"
    status = "fixed and verified by a fresh boot" if verified else "not verified: the failure, or part of it, is still there"
    console.print(Panel(f"[bold {colour}]{status}[/bold {colour}]", title="Verify"))
    settings = Settings()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(settings.runs_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"verify_{stamp}.json"
    path.write_text(json.dumps({"old_log": str(old_log), "new_log": str(new_log), "fix": str(fix) if fix else None,
                                "baseline": str(baseline) if baseline else None, "checks": checks, "verified": verified,
                                "new_boot_rule_class": healthy}, indent=2))
    console.print(f"[dim]saved {path}[/dim]")
    raise typer.Exit(0 if verified else 1)


if __name__ == "__main__":
    app()
