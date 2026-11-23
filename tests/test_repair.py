"""The closed loop against the real lab repository, with fake build, flash and boot scripts: the fake boot
produces a healthy log only if the source is really fixed, so verification is tested for real."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from agent.decision import DecisionModel
from agent.llm.base import LLMResponse
from agent.repair import canon, repair, verify
from agent.schemas import EvidenceLine, FaultClass, FixProposal, TriageResult
from agent.target import Runner, TargetProfile

ROOT = Path(__file__).resolve().parent.parent
RECIPE = "recipes-telematics/modem-config/modem-config_1.0.bb"
ANCHOR = "    install -m 0644 ${WORKDIR}/modem-config.sh ${D}${libexecdir}/modem-config.sh\n"
LOST = "    install -m 0644 ${WORKDIR}/modem.conf ${D}${sysconfdir}/telematics/modem.conf\n"
FAILING = """[    0.000000] Linux version 6.6.160-yocto-standard (oe-user@oe-host)
[   16.411828] sh[208]: modem-config: error: cannot open /etc/telematics/modem.conf: No such file or directory
[   16.449252] systemd[1]: modem-config.service: Failed with result 'exit-code'.
[FAILED] Failed to start Modem configuration service.
[DEPEND] Dependency failed for Telematics gateway.
qemuarm64 login:
"""
HEALTHY = """[    0.000000] Linux version 6.6.160-yocto-standard (oe-user@oe-host)
[   10.514416] sh[211]: modem-config: APN=lab.apn, configured
[   10.894136] telematics-gw[216]: telematics-gw: telematics gateway started
qemuarm64 login:
"""


@pytest.fixture()
def lab(tmp_path):
    env = {**os.environ, "YOCTO": str(tmp_path), "EDA_SKIP_POKY": "1"}
    subprocess.run([str(ROOT / "lab" / "setup-lab.sh")], env=env, check=True, capture_output=True)
    layer = tmp_path / "meta-eda-lab"
    subprocess.run(["git", "-C", str(layer), "checkout", "-q", "fault/missing-modem-conf"], check=True)
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "healthy.log").write_text(HEALTHY)
    (tmp_path / "failing.log").write_text(FAILING)
    scripts = {
        "build.sh": "echo built",
        "flash.sh": "echo flashed",
        "recovery.sh": f"touch {work}/recovered; echo recovered",
        # the fake boot is healthy only if the recipe really installs modem.conf again
        "boot-and-capture.sh": f"if grep -q 'modem.conf ${{D}}' {layer}/{RECIPE}; then cp {tmp_path}/healthy.log {work}/boot.log; "
                               f"else cp {tmp_path}/failing.log {work}/boot.log; fi; echo {work}/boot.log",
    }
    for name, body in scripts.items():
        (work / name).write_text("#!/bin/sh\n" + body + "\n")
        (work / name).chmod(0o755)
    profile = TargetProfile.model_validate({
        "name": "fake-qemu", "emulated": True, "host": None, "workdir": str(work),
        "source": {"path": str(layer), "base_branch": "golden"},
        "build": {"script": "./build.sh"}, "flash": {"script": "./flash.sh"}, "recovery": {"script": "./recovery.sh"},
        "boot": {"script": "./boot-and-capture.sh"},
        "verify": {"must_contain": ["login:"], "baseline_log": str(tmp_path / "healthy.log")}})
    return profile, layer, work, tmp_path


class Scripted:
    def __init__(self, replies):
        self.replies = list(replies)

    def complete(self, system, user, max_tokens=1500):
        return LLMResponse(text=self.replies.pop(0), model="scripted", input_tokens=100, output_tokens=50)


TRIAGE = {"triage": TriageResult(fault_class=FaultClass.FAILED_UNIT, confidence=0.9, summary="modem-config cannot open its config",
                                 evidence=[EvidenceLine(line_no=2, text="modem-config: error", why="")]).model_dump(mode="json")}


def fix_reply(new_text):
    return json.dumps({"fixable": True, "root_cause": "the recipe no longer installs modem.conf", "summary": "install modem.conf",
                       "risk": "low", "confidence": 0.9,
                       "edits": [{"path": RECIPE, "old_text": ANCHOR, "new_text": new_text, "why": "restore"}],
                       "verify_must_contain": ["modem-config: APN=lab.apn, configured"],
                       "verify_must_not_contain": ["cannot open /etc/telematics/modem.conf"]})


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def run_loop(lab, reply, approve):
    profile, layer, work, tmp = lab
    model = Scripted([reply])
    return repair(profile, Runner(None), tmp / "failing.log", TRIAGE, lambda tier: model, DecisionModel(), ROOT / "prompts",
                  approve, local_dir=tmp / "runs")


def test_a_correct_fix_is_applied_built_flashed_and_verified(lab):
    out = run_loop(lab, fix_reply(ANCHOR + LOST), lambda step, stmt: True)
    profile, layer, work, _ = lab
    assert out["status"] == "fixed and verified by a fresh boot" and out["verified"]
    assert all(c["ok"] for c in out["verification"])
    assert git(layer, "rev-parse", "--abbrev-ref", "HEAD") == "fault/missing-modem-conf"   # source returned
    assert LOST.strip() in git(layer, "show", f"{out['fix_branch']}:{RECIPE}")            # fix branch kept
    assert out["diff_vs_base"] == ""                                                      # exact restore of golden
    assert not (work / "recovered").exists()


def test_a_fix_that_does_not_work_is_rolled_back(lab):
    wrong = ANCHOR + "    # modem.conf is optional\n"
    out = run_loop(lab, fix_reply(wrong), lambda step, stmt: True)
    _, layer, work, _ = lab
    assert out["status"] == "the fix did not verify; known-good image restored" and not out["verified"]
    assert (work / "recovered").exists()
    assert git(layer, "rev-parse", "--abbrev-ref", "HEAD") == "fault/missing-modem-conf"


def test_declining_before_apply_changes_nothing(lab):
    asked = []
    out = run_loop(lab, fix_reply(ANCHOR + LOST), lambda step, stmt: asked.append(step) or False)
    _, layer, _, _ = lab
    assert asked == ["apply and build"] and out["status"].startswith("declined before applying")
    assert "eda/fix" not in git(layer, "branch", "--list")


def test_declining_the_flash_keeps_the_branch_for_review(lab):
    out = run_loop(lab, fix_reply(ANCHOR + LOST), lambda step, stmt: step == "apply and build")
    _, layer, _, _ = lab
    assert out["status"].startswith("built but not flashed") and out["fix_branch"] in git(layer, "branch", "--list")


def test_every_approval_comes_with_a_complete_statement(lab):
    seen = {}
    run_loop(lab, fix_reply(ANCHOR + LOST), lambda step, stmt: seen.setdefault(step, stmt) or True)
    for step in ("apply and build", "flash and boot"):
        assert all(seen[step][k] for k in ("hypothesis", "expected_observation", "refuting_observation", "command", "recovery_precondition"))
    assert "+" + LOST.rstrip("\n") in seen["apply and build"]["patch"]


def test_verify_masks_numbers_and_ignores_baseline_lines():
    old = ["[   16.449252] systemd[1]: modem-config.service: Failed with result 'exit-code'.",
           "[    2.000000] systemd[1]: Failed to start Y service."]
    p = FixProposal(fixable=False, root_cause="r", summary="s", risk="r", confidence=0.5)
    # the same failure in the next boot, with a different timestamp: still present, so not verified
    again = ["[   18.100000] systemd[1]: modem-config.service: Failed with result 'exit-code'.", old[1]]
    assert canon(old[0]) == canon(again[0])
    gone = verify(old, again, p, [], [], True, baseline=[old[1]])[-1]
    assert not gone["ok"] and "[1]" in gone["detail"]          # line 1 still there; line 2 is in the healthy baseline
    # only the baseline line remains: the original failure is gone
    assert verify(old, [old[1]], p, [], [], True, baseline=[old[1]])[-1]["ok"]


def test_approve_all_is_refused_for_a_physical_board(tmp_path):
    prof = tmp_path / "pi.yaml"
    prof.write_text("name: pi\nemulated: false\nworkdir: /tmp\nsource: {path: /tmp}\nbuild: {script: ./b}\nflash: {script: ./f}\n"
                    "recovery: {script: ./r}\nboot: {script: ./x}\n")
    log = tmp_path / "x.log"
    log.write_text("x\n")
    from typer.testing import CliRunner

    from agent.cli import app
    res = CliRunner().invoke(app, ["repair", str(log), "--target", str(prof), "--approve-all"])
    assert res.exit_code == 2 and "emulated" in res.output


def test_failed_build_output_keeps_bitbakes_error_lines():
    from agent.repair import _tail
    out = "\n".join(["NOTE: Executing Tasks", "WARNING: low space"] + [f"NOTE: line {i}" for i in range(30)] +
                    ["Summary: There were 2 ERROR messages, returning a non-zero exit code.",
                     'ERROR: No new tasks can be executed since the disk space monitor action is "STOPTASKS"!'])
    t = _tail(out)
    assert "STOPTASKS" in t and t.count("STOPTASKS") == 1


def test_repair_stops_before_changing_anything_when_the_disk_is_full(lab, monkeypatch):
    import agent.repair as rep
    monkeypatch.setattr(rep, "free_space", lambda profile, runner: [("/tmp", 0)])
    out = run_loop(lab, fix_reply(ANCHOR + LOST), lambda step, stmt: True)
    _, layer, _, _ = lab
    assert out["status"].startswith("not enough free space") and "eda/fix" not in git(layer, "branch", "--list")


def test_target_check_reports_free_space(lab):
    from agent.target import Runner, check_profile
    profile, _, _, _ = lab
    names = [n for n, ok, _ in check_profile(profile, Runner(None))]
    assert any(n.startswith("free space on") for n in names)


def test_a_healthy_boot_is_never_repaired(lab):
    profile, layer, work, tmp = lab
    healthy = {"triage": TriageResult(fault_class=FaultClass.NONE, confidence=0.9, summary="boot completed",
                                      evidence=[EvidenceLine(line_no=4, text="qemuarm64 login:", why="")]).model_dump(mode="json")}

    class Refuse:
        def complete(self, *a, **k):
            raise AssertionError("no fix should be proposed for a healthy boot")

    out = repair(profile, Runner(None), tmp / "healthy.log", healthy, lambda tier: Refuse(), DecisionModel(), ROOT / "prompts",
                 lambda *_: True, local_dir=tmp / "runs")
    assert out["status"] == "no failure found: nothing to repair" and "eda/fix" not in git(layer, "branch", "--list")


def test_fetched_logs_keep_their_bytes(tmp_path):
    from agent.repair import _fetch_log
    p = tmp_path / "boot.log"
    p.write_bytes(b"a\r\nspinner 1\rspinner 2\r[ TIME ] Timed out waiting for device /dev/vdb1.\r\nlast\r\n")
    lines = _fetch_log(Runner(None), str(p))
    assert lines == ["a", "[ TIME ] Timed out waiting for device /dev/vdb1.", "last"]
