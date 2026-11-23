"""The closed loop (iteration 8): propose a fix, apply it on a new branch, build, flash, boot, verify, and
restore the known-good image if the fix does not verify.

Every step that changes the source or the target is a T3 action. It passes the gate with a complete statement
and a human yes: once before applying and building, once before flashing, and once before a recovery flash.
Verification is deterministic, not another model's opinion: in the fresh boot log the fix's success lines must
appear, its failure lines must be gone, the original failure's evidence lines must be gone (numbers, timestamps
and PIDs masked, lines also present in a healthy baseline ignored), and the profile's own checks must pass.
The source is always returned to the branch it started on; the fix branch is kept for a human to review.
"""
from __future__ import annotations

import base64
import re
import shlex
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from agent import gate
from agent.fix import run_fix
from agent.observe import logs
from agent.schemas import FixProposal, RiskTier, TriageResult
from agent.target import MIN_FREE_KB, Runner, TargetProfile, free_space

Approver = Callable[[str, dict], bool]  # (step, statement) -> approved?

_MASK = re.compile(r"0x[0-9a-fA-F]+|\d+")
_WS = re.compile(r"\s+")


def canon(line: str) -> str:
    """A line with every number masked (timestamps, PIDs, addresses), so the same message matches across boots."""
    return _WS.sub(" ", _MASK.sub("#", line)).strip().lower()


def verify(old_lines: list[str], new_lines: list[str], proposal: FixProposal, must_contain: list[str],
           must_not_contain: list[str], original_must_be_gone: bool = True, baseline: list[str] | None = None) -> list[dict]:
    low = "\n".join(new_lines).lower()
    checks = [{"check": f"next boot contains {s!r}", "ok": s.lower() in low} for s in [*proposal.verify_must_contain, *must_contain]]
    checks += [{"check": f"next boot does not contain {s!r}", "ok": s.lower() not in low}
               for s in [*proposal.verify_must_not_contain, *must_not_contain]]
    if original_must_be_gone:
        healthy = {canon(ln) for ln in (baseline or [])}
        failing = [e for e in logs.extract_evidence(old_lines) if canon(old_lines[e.line_no - 1]) not in healthy]
        now = {canon(ln) for ln in new_lines}
        still = [e.line_no for e in failing if canon(old_lines[e.line_no - 1]) in now]
        checks.append({"check": f"the original failure's {len(failing)} evidence lines are gone", "ok": not still,
                       "detail": f"still present: old lines {still[:6]}" if still else ""})
    return checks


def _tail(text: str, n: int = 12) -> str:
    """The error lines (BitBake prints them last, after its summary), then the last n lines, without repeats."""
    lines = text.strip().splitlines()
    errors = [ln for ln in lines if "ERROR" in ln or "error:" in ln][:15]
    out: list[str] = []
    for ln in errors + lines[-n:]:
        if ln not in out:
            out.append(ln)
    return "\n".join(out)


def _fetch_log(runner: Runner, path: str) -> list[str]:
    """The log's exact bytes, carried as base64 so no newline translation renumbers its lines (iteration 8e)."""
    rc, text = runner.run(f"base64 < {shlex.quote(path)}", timeout=120)
    if rc != 0:
        raise RuntimeError(f"cannot read {path}: {text[:200]}")
    with tempfile.NamedTemporaryFile("wb", suffix=".log", delete=False) as f:
        f.write(base64.b64decode("".join(text.split())))
    return logs.load_log(f.name)


def statement(tier: RiskTier, description: str, command: str, proposal: FixProposal, recovery: str) -> gate.Intervention:
    return gate.Intervention(
        tier=tier, description=description, command=command, hypothesis=proposal.root_cause,
        expected_observation="next boot log contains: " + "; ".join(proposal.verify_must_contain or ["the profile's checks"]),
        refuting_observation="next boot log still shows the failure" + (": " + "; ".join(proposal.verify_must_not_contain) if proposal.verify_must_not_contain else ""),
        recovery_precondition=f"{recovery} restores the known-good image")


def repair(profile: TargetProfile, runner: Runner, log_path: str | Path, triage_report: dict, llm_factory, decision,
           prompts_dir, approve: Approver, fix_prompt: str = "v1", capture_seconds: int | None = None,
           notify: Callable[[str], None] = lambda m: None, local_dir: str | Path = "runs") -> dict:
    t0 = time.perf_counter()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    old_lines = logs.load_log(log_path)
    triage = TriageResult.model_validate(triage_report["triage"])
    out: dict = {"stamp": stamp, "target": profile.name, "log": str(log_path), "steps": [], "verification": [], "status": ""}

    def step(name: str, ok: bool, started: float, detail: str = "") -> None:
        out["steps"].append({"step": name, "ok": ok, "seconds": round(time.perf_counter() - started, 1), "detail": detail})
        notify(f"{'ok  ' if ok else 'FAIL'} {name} ({time.perf_counter() - started:.0f} s)")

    if triage.fault_class.value == "none":
        out["status"] = "no failure found: nothing to repair"
        return _done(out, t0)
    s = time.perf_counter()
    fx = run_fix(profile, runner, triage, logs.excerpt(old_lines, logs.extract_evidence(old_lines)), llm_factory, decision,
                 prompts_dir, fix_prompt)
    proposal: FixProposal = fx["proposal"]
    out["fix"] = {"proposal": proposal.model_dump(mode="json"), "patch": fx["patch"], "applies": fx["applies"],
                  "apply_check": fx["apply_check"], "call": fx["record"].model_dump(mode="json"), "route": fx["route"]}
    step("propose fix", proposal.fixable and fx["applies"], s, proposal.summary)
    if not proposal.fixable:
        out["status"] = "not fixable in the given source"
        return _done(out, t0)
    if not fx["applies"]:
        out["status"] = "the proposed patch does not apply"
        return _done(out, t0)

    src = shlex.quote(profile.source.path)
    wd = shlex.quote(profile.workdir)
    _, orig = runner.run(f"git -C {src} rev-parse --abbrev-ref HEAD")
    orig = orig.strip().splitlines()[-1] if orig.strip() else profile.source.base_branch
    branch = f"eda/fix-{stamp}"
    out.update({"source_branch": orig, "fix_branch": branch})

    def restore_source() -> None:
        runner.run(f"git -C {src} checkout -q {shlex.quote(orig)}")

    def recover() -> None:
        iv = statement(RiskTier.T3, "flash the known-good image", profile.recovery.script, proposal, profile.recovery.script)
        ok, why = gate.decide(iv, lambda iv: approve("recover", iv.model_dump()))
        if ok:
            s2 = time.perf_counter()
            rc, text = runner.run(f"cd {wd} && {profile.recovery.script}", timeout=profile.recovery.timeout_s)
            step("recovery: known-good image restored", rc == 0, s2, _tail(text, 4))
        else:
            out["steps"].append({"step": "recovery", "ok": False, "seconds": 0, "detail": why})

    low = [f"{m} has {kb / 1048576:.1f} GB free" for m, kb in free_space(profile, runner) if kb < MIN_FREE_KB]
    if low:
        out["status"] = "not enough free space on the build host (" + "; ".join(low) + "); nothing was changed"
        return _done(out, t0)

    # gate 1: apply on a branch and build
    iv = statement(RiskTier.T3, f"apply the patch on new branch {branch}, then build", f"git apply on {branch}; {profile.build.script}",
                   proposal, profile.recovery.script)
    ok, why = gate.decide(iv, lambda iv: approve("apply and build", {**iv.model_dump(), "patch": fx["patch"]}))
    out["gate"] = [why]
    if not ok:
        out["status"] = "declined before applying: nothing was changed"
        return _done(out, t0)
    s = time.perf_counter()
    msg = shlex.quote(f"eda fix: {proposal.summary}")
    rc, text = runner.run(f"cd {src} && git checkout -q -b {branch} && git apply - && "
                          f"git -c user.name=eda-agent -c user.email=eda-agent@localhost commit -qam {msg}", stdin=fx["patch"])
    step(f"apply on {branch}", rc == 0, s, _tail(text, 4))
    if rc != 0:
        restore_source()
        out["status"] = "applying the patch failed; source returned to " + orig
        return _done(out, t0)
    s = time.perf_counter()
    rc, text = runner.run(f"cd {wd} && {profile.build.script}", timeout=profile.build.timeout_s)
    step("build", rc == 0, s, _tail(text))
    if rc != 0:
        restore_source()
        out["status"] = f"build failed; source returned to {orig}; {branch} kept for review"
        return _done(out, t0)

    # gate 2: flash and boot
    iv = statement(RiskTier.T3, "flash the new image and boot it", f"{profile.flash.script}; {profile.boot.script}", proposal,
                   profile.recovery.script)
    ok, why = gate.decide(iv, lambda iv: approve("flash and boot", iv.model_dump()))
    out["gate"].append(why)
    if not ok:
        restore_source()
        out["status"] = f"built but not flashed (declined); {branch} kept for review"
        return _done(out, t0)
    s = time.perf_counter()
    rc, text = runner.run(f"cd {wd} && {profile.flash.script}", timeout=profile.flash.timeout_s)
    step("flash", rc == 0, s, _tail(text, 4))
    if rc != 0:
        recover()
        restore_source()
        out["status"] = "flash failed; recovery attempted"
        return _done(out, t0)
    s = time.perf_counter()
    env = f"CAPTURE_SECONDS={int(capture_seconds)} " if capture_seconds else ""
    rc, text = runner.run(f"cd {wd} && {env}{profile.boot.script}", timeout=profile.boot.timeout_s)
    remote_log = text.strip().splitlines()[-1] if text.strip() else ""
    step("boot and capture", rc == 0 and bool(remote_log), s, remote_log)
    if rc != 0 or not remote_log:
        recover()
        restore_source()
        out["status"] = "boot or capture failed; recovery attempted"
        return _done(out, t0)

    new_lines = _fetch_log(runner, remote_log)
    local = Path(local_dir)
    local.mkdir(parents=True, exist_ok=True)
    (local / f"repair_{stamp}_boot.log").write_text("\n".join(new_lines) + "\n")
    out["boot_log"] = str(local / f"repair_{stamp}_boot.log")
    baseline = _fetch_log(runner, profile.verify.baseline_log) if profile.verify.baseline_log else None
    out["verification"] = verify(old_lines, new_lines, proposal, profile.verify.must_contain, profile.verify.must_not_contain,
                                 profile.verify.original_failure_must_be_gone, baseline)
    verified = all(c["ok"] for c in out["verification"])
    if verified:
        out["status"] = "fixed and verified by a fresh boot"
    else:
        recover()
        out["status"] = "the fix did not verify; known-good image restored"
    restore_source()
    _, diff = runner.run(f"git -C {src} diff --stat {shlex.quote(profile.source.base_branch)} {branch}")
    out["diff_vs_base"] = diff.strip()
    out["verified"] = verified
    return _done(out, t0)


def _done(out: dict, t0: float) -> dict:
    out.setdefault("verified", False)
    out["seconds"] = round(time.perf_counter() - t0, 1)
    return out
