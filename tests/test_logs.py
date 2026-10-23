from pathlib import Path

import pytest

from agent.observe import logs, rules
from agent.schemas import FaultClass

ROOT = Path(__file__).resolve().parent.parent
CASES = {
    "oom_kill.log": FaultClass.OOM,
    "panic_early.log": FaultClass.PANIC,
    "failed_unit.log": FaultClass.FAILED_UNIT,
    "crash_loop.log": FaultClass.CRASH_LOOP,
    "no_boot.log": FaultClass.NO_BOOT,
    "hang.log": FaultClass.HANG,
}


@pytest.mark.parametrize("name,label", CASES.items())
def test_rule_baseline_matches_label(name, label):
    lines = logs.load_log(ROOT / "samples" / name)
    assert rules.classify(logs.extract_evidence(lines)) == label


def test_banner_and_features():
    lines = logs.load_log(ROOT / "samples" / "oom_kill.log")
    assert logs.parse_kernel_banner(lines) == "6.6.30-yocto-standard"
    ev = logs.extract_evidence(lines)
    f = logs.features(lines, ev)
    assert f["has_banner"] and f["has_stack_trace"] and f["n_evidence"] >= 2
    assert "oom" in f["tags"]


def test_excerpt_is_numbered_and_compact():
    lines = logs.load_log(ROOT / "samples" / "panic_early.log")
    ex = logs.excerpt(lines, logs.extract_evidence(lines))
    assert ex.startswith("L0") and "Internal error: Oops" in ex
    assert len(ex.splitlines()) <= 120


def test_signature_stable_across_addresses():
    a = [logs.Evidence(1, "Out of memory: Killed process 812 (telemetryd) total-vm:1843200kB", "oom")]
    b = [logs.Evidence(9, "Out of memory: Killed process 4411 (telemetryd) total-vm:99kB", "oom")]
    assert logs.signature(a) == logs.signature(b)
    assert logs.signature([]) is None
