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


HARD = {  # log: (label, what the regex baseline says by design)
    "h1_panic_on_oom.log": (FaultClass.OOM, FaultClass.PANIC),
    "h2_hung_task_panic.log": (FaultClass.HANG, FaultClass.PANIC),
    "h3_oom_red_herring.log": (FaultClass.FAILED_UNIT, FaultClass.OOM),
    "h4_truncated_wrong_dtb.log": (FaultClass.NO_BOOT, FaultClass.UNKNOWN),
    "h5_rootwait_forever.log": (FaultClass.NO_BOOT, FaultClass.UNKNOWN),
    "h6_watchdog_reset.log": (FaultClass.HANG, FaultClass.UNKNOWN),
    "h7_noisy_crash_loop.log": (FaultClass.CRASH_LOOP, FaultClass.CRASH_LOOP),
    "h8_one_off_user_fault.log": (FaultClass.HANG, FaultClass.CRASH_LOOP),
    "h9_cgroup_oom_then_device_timeout.log": (FaultClass.HANG, FaultClass.OOM),
    "h10_one_off_crash_then_missing_binary.log": (FaultClass.FAILED_UNIT, FaultClass.CRASH_LOOP),
}


@pytest.mark.parametrize("name,expected", HARD.items())
def test_hard_logs_defeat_the_baseline_as_designed(name, expected):
    label, regex = expected
    lines = logs.load_log(ROOT / "samples" / "hard" / name)
    assert rules.classify(logs.extract_evidence(lines)) == regex
    assert (label == regex) == (name == "h7_noisy_crash_loop.log")   # only h7 is right for regex, on purpose


@pytest.mark.parametrize("name", ["h4_truncated_wrong_dtb.log", "h5_rootwait_forever.log", "h6_watchdog_reset.log"])
def test_no_evidence_logs_get_the_whole_log_not_just_the_banner(name):
    # iteration 4 fix: a log with a banner but no evidence used to produce a one-line excerpt
    lines = logs.load_log(ROOT / "samples" / "hard" / name)
    assert len(logs.excerpt(lines, logs.extract_evidence(lines)).splitlines()) == len(lines)


def test_long_log_excerpt_stays_small():
    lines = logs.load_log(ROOT / "samples" / "hard" / "h7_noisy_crash_loop.log")
    ex = logs.excerpt(lines, logs.extract_evidence(lines))
    assert len(lines) == 3000 and len(ex.splitlines()) < 60 and "Start request repeated too quickly" in ex
