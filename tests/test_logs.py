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


# ---- real serial captures (iteration 7g): colour codes, carriage returns, long logs ----
ESC = "\x1b"
REAL_TAIL = [
    "[   16.440000] sh[211]: modem-config: reading /etc/telematics/modem.conf",
    "[   16.440100] sh[211]: modem-config: error: cannot open /etc/telematics/modem.conf: No such file or directory",
    "[   16.440200] sh[211]: modem-config: aborting: configuration missing",
    "[   16.449000] systemd[1]: modem-config.service: Main process exited, code=exited, status=1/FAILURE",
    f"[   16.449252] systemd[1]: {ESC}[0;1;38;5;185mmodem-config.service: Failed with result 'exit-code'.{ESC}[0m",
    f"[{ESC}[0;1;31mFAILED{ESC}[0m] Failed to start {ESC}[0;1;39mModem configuration service{ESC}[0m.",
    f"[{ESC}[0;1;38;5;185mDEPEND{ESC}[0m] Dependency failed for {ESC}[0;1;39mTelematics gateway{ESC}[0m.",
]


def _real_like_log(tmp_path, preamble=700, context_lines=0):
    body = [f"[    {i / 100:8.6f}] kernel: boot message {i}" for i in range(preamble)]
    body += ["  Call trace: dump_backtrace+0x0/0x1a0"] * context_lines
    path = tmp_path / "real.log"
    path.write_bytes(("\r\n".join(body + REAL_TAIL) + "\r\n").encode())
    return path


def test_real_logs_are_cleaned_and_keep_their_line_numbers(tmp_path):
    lines = logs.load_log(_real_like_log(tmp_path))
    assert len(lines) == 707                                   # same count as `wc -l`
    assert not any(ESC in ln or "\r" in ln for ln in lines)
    assert lines[705] == "[FAILED] Failed to start Modem configuration service."


def test_a_quote_of_the_cleaned_line_passes_the_citation_check(tmp_path):
    from agent.observe.evidence import check_evidence
    from agent.schemas import EvidenceLine
    lines = logs.load_log(_real_like_log(tmp_path))
    res = check_evidence(lines, [EvidenceLine(line_no=706, text="[FAILED] Failed to start Modem configuration service.", why="")])
    assert res["fidelity"] == 1.0


def test_excerpt_includes_the_failing_services_own_error(tmp_path):
    lines = logs.load_log(_real_like_log(tmp_path))
    ex = logs.excerpt(lines, logs.extract_evidence(lines))
    assert "modem-config: error: cannot open /etc/telematics/modem.conf" in ex


def test_evidence_near_the_end_survives_a_full_excerpt(tmp_path):
    # 300 stack-trace lines early on used to fill the 120-line excerpt before the real failure was reached
    lines = logs.load_log(_real_like_log(tmp_path, preamble=50, context_lines=300))
    ex = logs.excerpt(lines, logs.extract_evidence(lines))
    assert len(ex.splitlines()) <= 125 and "Failed to start Modem configuration service" in ex


# ---- healthy boots (iteration 8c): the agent must be able to say that nothing failed ----
HEALTHY = ["[    0.000000] Linux version 6.6.160-yocto-standard (oe-user@oe-host)",
           "[    0.100000] efi: UEFI not found.",
           "[   10.514416] sh[211]: modem-config: APN=lab.apn, configured",
           "[   12.000000] systemd[1]: Reached target Multi-User System.",
           "qemuarm64 login:"]


def test_a_healthy_boot_is_none_for_the_rules():
    assert logs.boot_completed(HEALTHY) == 4
    assert rules.classify(logs.extract_evidence(HEALTHY), HEALTHY) == FaultClass.NONE


def test_a_reboot_after_login_is_not_a_completed_boot():
    rebooted = HEALTHY + ["[    0.000000] Linux version 6.6.160-yocto-standard (oe-user@oe-host)", "[    1.0] random: crng init done"]
    assert logs.boot_completed(rebooted) is None


def test_no_existing_scenario_is_called_healthy():
    import yaml
    for sc in yaml.safe_load((ROOT / "eval" / "scenarios.yaml").read_text())["scenarios"]:
        lines = logs.load_log(ROOT / sc["log"])
        assert rules.classify(logs.extract_evidence(lines), lines) != FaultClass.NONE, sc["id"]


def test_orchestrator_asks_no_model_about_a_healthy_boot(tmp_path):
    from agent.decision import DecisionModel
    from agent.memory import CaseMemory
    from agent.orchestrator import Orchestrator
    from agent.schemas import SessionContext

    class Refuse:
        def complete(self, *a, **k):
            raise AssertionError("no model should be called for a healthy boot")

    orch = Orchestrator(lambda tier: Refuse(), DecisionModel(), CaseMemory(tmp_path / "m.json"), ROOT / "prompts", tmp_path)
    report = orch.run_triage(HEALTHY, SessionContext(platform="qemuarm64"))
    assert report["triage"]["fault_class"] == "none" and report["call"]["tier"] == "none"
    assert "boot completed" in orch.decision.log[-1]["reason"]
    assert report["call"]["attempts"] == 0
    assert report["triage"]["evidence"][0]["why"] == "the last boot reached the multi-user target"


def test_a_journal_replayed_banner_is_not_a_reboot():
    # On the Pi, journald replays early kernel messages, banner included, after the login prompt (iteration 8d)
    replayed = HEALTHY + ["[   12.149511] kernel[215]: [    0.000000] Linux version 6.6.63-v8 (oe-user@oe-host)",
                          "[   12.150000] kernel[215]: [    4.815812] systemd[1]: Starting Load Kernel Module drm..."]
    assert logs.boot_starts(replayed) == [1]
    assert logs.boot_completed(replayed) == 4
    assert rules.classify(logs.extract_evidence(replayed), replayed) == FaultClass.NONE


def test_real_board_noise_is_not_failure_evidence():
    noise = ["[    6.099294] FAT-fs (mmcblk0p1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck.",
             "[    6.624206] lan78xx 1-1.1.1:1.0 eth0: Link is Down",
             "[    2.100000] hwmon hwmon1: Undervoltage detected!",
             "[    5.098244] systemd[1]: FUSE Control File System was skipped because of an unmet condition check.",
             "[    5.027567] systemd[1]: modprobe@configfs.service: Deactivated successfully."]
    assert logs.extract_evidence(noise) == []


# ---- bare carriage returns (iteration 8e): systemd redraws its progress line with \r ----
def test_line_numbers_match_grep_when_the_console_redraws_a_line(tmp_path):
    raw = (b"[    0.000000] Linux version 6.6.160-yocto-standard (oe-user@oe-host)\r\n"
           b"[ ***  ] A start job is running for /dev/vdb1 (1s / 1min 30s)\r"
           b"[  *** ] A start job is running for /dev/vdb1 (2s / 1min 30s)\r"
           b"\x1b[0;1;31m[ TIME ]\x1b[0m Timed out waiting for device /dev/vdb1.\x1b[K\r\n"
           b"[   16.411828] sh[208]: modem-config: error: cannot open /etc/telematics/modem.conf\r\n")
    path = tmp_path / "redraw.log"
    path.write_bytes(raw)
    lines = logs.load_log(path)
    assert len(lines) == raw.count(b"\n") == 3                     # what wc -l and an editor see
    assert lines[1] == "[ TIME ] Timed out waiting for device /dev/vdb1."  # what the terminal showed last
    assert lines[2].endswith("cannot open /etc/telematics/modem.conf")   # grep -n says line 3
    assert [e.tag for e in logs.extract_evidence(lines)] == ["hang"]
    assert logs.extract_evidence(lines)[0].line_no == 2
