"""Deterministic log handling: load, find the kernel banner, pull evidence lines,
compute features for the decision model, and build a compact excerpt for the LLM.

Nothing here calls a model. The excerpt keeps token cost down (MLO 3) and the
line numbers let the Triage sub-agent quote evidence a reviewer can check.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

BANNER_RE = re.compile(r"Linux version (\S+)")

# Ordered by diagnostic priority: an unmountable root outranks the panic it causes.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("no_boot", re.compile(r"Unable to mount root|Cannot open root device|No working init found|Failed to execute /sbin/init|Please append a correct \"root=\"")),
    ("panic", re.compile(r"Kernel panic - not syncing|Internal error: Oops|Unable to handle kernel|Oops:|Attempted to kill init")),
    ("oom", re.compile(r"Out of memory: Kill|invoked oom-killer|oom-kill|Memory cgroup out of memory")),
    ("crash_loop", re.compile(r"[Ss]tart request repeated too quickly|code=dumped|segfault at|unhandled level \d translation fault|restart counter is at")),
    ("hang", re.compile(r"blocked for more than \d+ seconds|rcu: INFO|soft lockup|Timed out waiting|hung task|timed out")),
    ("failed_unit", re.compile(r"Failed to start |Dependency failed for |Failed with result|Job .* failed with result")),
]
CONTEXT_RE = re.compile(r"^\s*Call trace:|^\s*pc :|^\s*lr :|ESR = |Mem-Info:|oom_score_adj")


@dataclass
class Evidence:
    line_no: int  # 1-based, as a human reads the file
    text: str
    tag: str


# Real serial captures carry terminal colour codes (systemd's [FAILED], [DEPEND]) and carriage returns.
# Left in, they make quotes impossible to match: on the first real log, both models cited the right lines
# and still scored 0 on fidelity (iteration 7g).
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-Z\\-_]")
CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_line(line: str) -> str:
    """Remove terminal escape sequences and control characters (keeps tabs)."""
    return CTRL_RE.sub("", ANSI_RE.sub("", line))


def last_drawn(line: str) -> str:
    """A line the console redrew with bare carriage returns (systemd's "A start job is running..." spinner), as a
    terminal shows it: the last segment drawn that has visible text."""
    parts = line.split("\r")
    return next((p for p in reversed(parts) if clean_line(p).strip()), parts[-1])


def load_log(path: str | Path) -> list[str]:
    """Lines of a log, cleaned. Read without newline translation and split on newline only, so a bare carriage
    return does not start a new line and line N is line N in an editor or `grep -n`. (Python's default universal
    newlines turned each spinner redraw into a line, and real QEMU logs were numbered about 105 lines ahead of
    the file until iteration 8e.)"""
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        text = f.read()
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [clean_line(last_drawn(ln)) for ln in lines]


def parse_kernel_banner(lines: list[str]) -> str | None:
    for line in lines:
        m = BANNER_RE.search(line)
        if m:
            return m.group(1)
    return None


def extract_evidence(lines: list[str]) -> list[Evidence]:
    found: list[Evidence] = []
    for i, line in enumerate(lines, start=1):
        for tag, rx in PATTERNS:
            if rx.search(line):
                found.append(Evidence(i, line.rstrip(), tag))
                break
    return found


def features(lines: list[str], evidence: list[Evidence]) -> dict:
    """Decision-model inputs that are known before any LLM call."""
    n = max(len(lines), 1)
    tags = {e.tag for e in evidence}
    has_trace = any(CONTEXT_RE.search(line) for line in lines)
    return {
        "n_lines": len(lines),
        "n_evidence": len(evidence),
        "evidence_ratio": round(len(evidence) / n, 4),
        "tags": sorted(tags),
        "has_stack_trace": has_trace,
        "has_banner": parse_kernel_banner(lines) is not None,
    }


COMPLETED_RE = re.compile(r"^\S+ login:|Reached target Multi-User System")
LOGIN_RE = re.compile(r"^\S+ login:")
# A line the journal re-logged from the kernel ring buffer: "kernel[215]: [    0.000000] Linux version ...".
# With the journal forwarded to the console, early kernel messages appear a second time, the banner included.
REPLAY_RE = re.compile(r"\bkernel\[\d+\]:")


def boot_starts(lines: list[str]) -> list[int]:
    """Line numbers of kernel banners that start a boot. Banners the journal replayed are not new boots
    (on the Raspberry Pi the replay arrives after the login prompt; iteration 8d)."""
    return [i for i, ln in enumerate(lines, start=1) if BANNER_RE.search(ln) and not REPLAY_RE.search(ln)]


def boot_completed(lines: list[str]) -> int | None:
    """Line number where the last boot reached a login prompt (or multi-user), else None. Only the last boot
    counts: a reboot after a login prompt is not a completed boot."""
    start = max(boot_starts(lines), default=1)
    return next((i for i, ln in enumerate(lines, start=1) if i >= start and COMPLETED_RE.search(ln)), None)


def completion_kind(line: str) -> str:
    """How a completed boot announced itself, in words."""
    return "a login prompt" if LOGIN_RE.search(line) else "the multi-user target"


UNIT_RE = re.compile(r"([A-Za-z0-9@_.-]+)\.service")
ERRWORD_RE = re.compile(r"error|fail|cannot|no such file|denied|invalid|abort", re.IGNORECASE)


def _unit_lines(lines: list[str], evidence: list[Evidence], per_unit: int = 12) -> list[int]:
    """The failing services' own messages: the lines that mention a unit named in the evidence, error-looking
    lines first, then those closest to the evidence. On the first real log the script's own
    'modem-config: error: cannot open ...' line was the cause, and no regex pattern matched it."""
    names = {n for e in evidence for n in UNIT_RE.findall(lines[e.line_no - 1]) if not n.startswith("systemd-")}
    picked: list[int] = []
    ev = [e.line_no for e in evidence]
    for name in sorted(names):
        cands = [i for i, ln in enumerate(lines, start=1) if name in ln]
        cands.sort(key=lambda i: (0 if ERRWORD_RE.search(lines[i - 1]) else 1, min(abs(i - j) for j in ev)))
        picked.extend(cands[:per_unit])
    return picked


def excerpt(lines: list[str], evidence: list[Evidence], window: int = 3, max_lines: int = 120) -> str:
    """Numbered excerpt for the model, filled in priority order up to max_lines: evidence with its context and
    the kernel banner, then the failing services' own messages, then stack traces and memory reports."""
    first: list[int] = []
    for e in evidence:
        first.extend(range(max(1, e.line_no - window), min(len(lines), e.line_no + window) + 1))
    banner_idx = next((i for i, ln in enumerate(lines, start=1) if BANNER_RE.search(ln)), None)
    if not first and not any(CONTEXT_RE.search(ln) for ln in lines):
        # No evidence and no context lines: show the head and the tail, because the absence of an error is
        # itself the clue (a capture that stops, a root device that never appears). (Iteration 4 fix.)
        first = list(range(1, min(len(lines), 30) + 1)) + list(range(max(1, len(lines) - 30), len(lines) + 1))
    if banner_idx:
        first.insert(0, banner_idx)
    context = [i for i, ln in enumerate(lines, start=1) if CONTEXT_RE.search(ln)]
    keep: list[int] = []
    seen: set[int] = set()
    for i in first + _unit_lines(lines, evidence) + context:
        if i not in seen and len(keep) < max_lines:
            seen.add(i)
            keep.append(i)
    out, prev = [], None
    for i in sorted(keep):
        if prev is not None and i != prev + 1:
            out.append("...")
        out.append(f"L{i:04d}: {lines[i - 1].rstrip()}")
        prev = i
    return "\n".join(out)


_NUMS = re.compile(r"0x[0-9a-fA-F]+|\d+")


def signature(evidence: list[Evidence]) -> str | None:
    """Stable key for case memory: the first evidence line with numbers and addresses removed."""
    if not evidence:
        return None
    first = _NUMS.sub("#", evidence[0].text)
    first = re.sub(r"\s+", " ", first).strip()
    return hashlib.sha1(first.encode()).hexdigest()[:16]
