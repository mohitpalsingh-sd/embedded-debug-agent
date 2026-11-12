"""Fix proposals: turn a Fix sub-agent's exact find-and-replace edits into a checked, reviewable patch.

The agent never writes a raw diff. It proposes edits ("replace this exact text in this file with that"),
which are checked against the real files, each must match exactly once, and then turned into a unified
diff here. The diff is checked against the source tree with `git apply --check`, which changes nothing.
Applying it, building and flashing are T3 steps that need a human (iteration 8).
"""
from __future__ import annotations

import difflib

from agent.schemas import Edit, FaultClass, FixProposal, TriageResult
from agent.subagents.base import SubAgent


def apply_edits(files: dict[str, str], edits: list[Edit]) -> tuple[dict[str, str], list[str]]:
    """Returns (new contents of every edited file, problems). Edits apply in order; later edits see earlier ones."""
    new: dict[str, str] = {}
    problems: list[str] = []
    for i, e in enumerate(edits, start=1):
        if e.path not in files:
            problems.append(f"edit {i}: {e.path} is not a file in the source tree")
            continue
        text = new.get(e.path, files[e.path])
        n = text.count(e.old_text)
        if n != 1:
            problems.append(f"edit {i}: old_text occurs {n} times in {e.path}; it must occur exactly once")
            continue
        new[e.path] = text.replace(e.old_text, e.new_text, 1)
    return new, problems


def unified_patch(files: dict[str, str], new: dict[str, str]) -> str:
    """A git-style unified diff, relative to the source root, that `git apply` accepts."""
    out = []
    for path in sorted(new):
        a, b = files[path].splitlines(keepends=True), new[path].splitlines(keepends=True)
        if a and not a[-1].endswith("\n"):
            a[-1] += "\n"
        if b and not b[-1].endswith("\n"):
            b[-1] += "\n"
        diff = list(difflib.unified_diff(a, b, fromfile=f"a/{path}", tofile=f"b/{path}"))
        if diff:
            out.append(f"diff --git a/{path} b/{path}\n")
            out.extend(diff)
    return "".join(out)


class FixAgent(SubAgent):
    name = "fix"
    schema = FixProposal
    prompt_version = "v1"

    def __init__(self, *args, files: dict[str, str] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.files = files or {}

    def check(self, obj: FixProposal) -> None:
        if obj.fixable:
            _, problems = apply_edits(self.files, obj.edits)
            if problems:
                raise ValueError("; ".join(problems) + ". Copy old_text exactly from the file shown.")

    @staticmethod
    def build_payload(triage: TriageResult, excerpt_text: str, files: dict[str, str], source_label: str) -> str:
        parts = ["# Diagnosis (from the Triage sub-agent)", f"- Fault class: {triage.fault_class.value}",
                 f"- Confidence: {triage.confidence:.2f}", f"- Summary: {triage.summary}", "- Evidence:"]
        parts += [f"  - L{e.line_no:04d}: {e.text}  ({e.why})" for e in triage.evidence]
        if triage.notes:
            parts.append(f"- Notes: {triage.notes}")
        parts += ["", "# Boot log excerpt", excerpt_text, "", f"# Source tree: {source_label} ({len(files)} files)"]
        for path in sorted(files):
            parts += [f"\n=== FILE: {path} ===", files[path].rstrip("\n")]
        return "\n".join(parts)


def gate_statement(triage: TriageResult, proposal: FixProposal, build: str, flash: str, recovery: str) -> dict:
    """The T3 pre-approval statement the gate requires before anything touches the source or the board."""
    if not proposal.fixable:
        return {"tier": "T3", "hypothesis": proposal.root_cause, "change": proposal.summary,
                "command": "none: no change proposed", "recovery_precondition": "not needed: nothing will be applied",
                "decision": "nothing to apply; the proposal says what a human should check"}
    return {
        "tier": "T3",
        "hypothesis": proposal.root_cause,
        "change": proposal.summary,
        "expected_observation": "next boot log contains: " + "; ".join(proposal.verify_must_contain or ["(nothing specific)"]),
        "refuting_observation": ("next boot log still contains: " + "; ".join(proposal.verify_must_not_contain)) if proposal.verify_must_not_contain
        else f"the {triage.fault_class.value} failure is still diagnosed",
        "command": f"apply the patch on a new branch; {build}; {flash}",
        "recovery_precondition": f"{recovery} restores the known-good image",
        "decision": "proposal only: applying, building and flashing need a human (T3)",
    }


def run_fix(profile, runner, triage: TriageResult, excerpt_text: str, llm_factory, decision, prompts_dir, fix_prompt: str = "v1") -> dict:
    """Read the source, ask the Fix sub-agent, turn its edits into a patch, check the patch applies. Changes nothing."""
    from agent.target import check_patch, read_source

    files = read_source(profile, runner)
    label = f"{profile.source.path} on {profile.host or 'this machine'}"
    agent = FixAgent(llm_factory, decision, prompts_dir, prompt_version=fix_prompt, files=files)
    proposal, record = agent.run(FixAgent.build_payload(triage, excerpt_text, files, label), {"fault_class": triage.fault_class.value})
    route = next((e.get("reason") for e in reversed(decision.log) if e["subagent"] == "fix"), "")
    patch, applies, apply_msg = "", False, "no patch: the agent judged this not fixable in the given source"
    if proposal.fixable:
        new, _ = apply_edits(files, proposal.edits)
        patch = unified_patch(files, new)
        applies, apply_msg = check_patch(profile, runner, patch)
    gate = gate_statement(triage, proposal, profile.build.script, profile.flash.script, profile.recovery.script)
    return {"proposal": proposal, "record": record, "route": route, "patch": patch, "applies": applies,
            "apply_check": apply_msg, "gate": gate, "files": len(files)}


__all__ = ["FaultClass", "FixAgent", "apply_edits", "gate_statement", "run_fix", "unified_patch"]
