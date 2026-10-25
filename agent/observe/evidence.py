"""Evidence fidelity check: did the model cite real lines, verbatim?

Found in testing: llama3.1:8b returned the right fault class but cited L2021 for L0021
and truncated quotes with "...". The class metric was 1.0 while the citations were
fabricated. This deterministic check scores every evidence line against the log, so
fidelity is a first-class metric next to accuracy.
"""
from __future__ import annotations

import re

from agent.schemas import EvidenceLine

_WS = re.compile(r"\s+")
_TS = re.compile(r"^\[\s*\d+\.\d+\]\s*")


def _norm(s: str) -> str:
    s = s.replace("...", " ").replace("…", " ")
    s = _TS.sub("", s.strip())
    return _WS.sub(" ", s).strip().lower()


def _find(lines: list[str], text: str) -> int | None:
    t = _norm(text)
    if len(t) < 12:
        return None
    for i, line in enumerate(lines, start=1):
        if t in _norm(line):
            return i
    return None


def check_evidence(lines: list[str], evidence: list[EvidenceLine]) -> dict:
    """Per-line verdicts plus a fidelity score in [0, 1]."""
    details = []
    for e in evidence:
        in_range = 1 <= e.line_no <= len(lines)
        actual = lines[e.line_no - 1] if in_range else None
        text_ok = bool(actual) and _norm(e.text) != "" and _norm(e.text) in _norm(actual)
        found_at = None if text_ok else _find(lines, e.text)
        details.append({
            "line_no": e.line_no,
            "line_exists": in_range,
            "text_matches_line": text_ok,
            "text_found_at": found_at,
            "verdict": "ok" if text_ok else ("wrong_line_no" if found_at else ("not_in_log" if in_range else "line_out_of_range")),
        })
    ok = sum(1 for d in details if d["verdict"] == "ok")
    return {"total": len(details), "ok": ok, "fidelity": round(ok / len(details), 3) if details else 0.0, "details": details}
