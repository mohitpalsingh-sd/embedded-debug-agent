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


def load_log(path: str | Path) -> list[str]:
    return Path(path).read_text(errors="replace").splitlines()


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


def excerpt(lines: list[str], evidence: list[Evidence], window: int = 3, max_lines: int = 120) -> str:
    """Evidence lines plus a few lines of context around each, numbered, deduplicated."""
    keep: set[int] = set()
    for e in evidence:
        for j in range(max(1, e.line_no - window), min(len(lines), e.line_no + window) + 1):
            keep.add(j)
    for i, line in enumerate(lines, start=1):
        if CONTEXT_RE.search(line):
            keep.add(i)
    if not keep:
        # No evidence and no context lines: show the head and the tail, because the absence of an
        # error is itself the clue (a capture that stops, a root device that never appears).
        # Iteration 4 fix: this check used to run after the banner was added, so a log with a banner
        # but no evidence produced a one-line excerpt.
        keep = set(range(1, min(len(lines), 30) + 1)) | set(range(max(1, len(lines) - 30), len(lines) + 1))
    banner_idx = next((i for i, ln in enumerate(lines, start=1) if BANNER_RE.search(ln)), None)
    if banner_idx:
        keep.add(banner_idx)
    ordered = sorted(keep)[:max_lines]
    out, prev = [], None
    for i in ordered:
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
