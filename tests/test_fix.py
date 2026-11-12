"""The Fix sub-agent and the lab: edits become a checked patch, a bad edit gets one retry, the lab's
fault branches are what they claim, and a proposed fix really applies to the faulty source."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from agent.decision import DecisionModel
from agent.fix import apply_edits, gate_statement, run_fix, unified_patch
from agent.llm.base import LLMResponse
from agent.schemas import Edit, EvidenceLine, FaultClass, FixProposal, TriageResult
from agent.target import Runner, TargetProfile, check_patch, check_profile, load_profile, read_source

ROOT = Path(__file__).resolve().parent.parent
RECIPE = "recipes-telematics/modem-config/modem-config_1.0.bb"
LOST_LINE = "    install -m 0644 ${WORKDIR}/modem.conf ${D}${sysconfdir}/telematics/modem.conf\n"


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    """Runs the real lab/setup-lab.sh (without Yocto) into a scratch folder."""
    yocto = tmp_path_factory.mktemp("yocto")
    env = {**os.environ, "YOCTO": str(yocto), "EDA_SKIP_POKY": "1"}
    p = subprocess.run([str(ROOT / "lab" / "setup-lab.sh")], env=env, capture_output=True, text=True)
    if p.returncode != 0:
        pytest.fail(f"setup-lab.sh failed (exit {p.returncode}):\n{p.stdout}\n{p.stderr}")
    return yocto / "meta-eda-lab"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def profile_for(repo, workdir) -> TargetProfile:
    return TargetProfile.model_validate({
        "name": "test", "host": None, "workdir": str(workdir), "source": {"path": str(repo), "base_branch": "golden"},
        "build": {"script": "./build.sh"}, "flash": {"script": "./flash.sh"}, "recovery": {"script": "./recovery.sh"},
        "boot": {"script": "./boot-and-capture.sh"}})


def test_lab_has_a_golden_branch_and_five_fault_branches(lab):
    branches = {b.strip(" *") for b in git(lab, "branch", "--list").splitlines()}
    assert branches == {"golden", "fault/missing-modem-conf", "fault/wrong-execstart", "fault/gnssd-bad-mode",
                        "fault/data-wrong-device", "fault/logshipper-oom"}


@pytest.mark.parametrize("branch,file,needle", [
    ("fault/missing-modem-conf", RECIPE, "-    install -m 0644 ${WORKDIR}/modem.conf"),
    ("fault/wrong-execstart", "recipes-telematics/telematics-gw/files/telematics-gw.service", "+ExecStart=/usr/bin/telematics-gateway"),
    ("fault/gnssd-bad-mode", "recipes-telematics/gnssd/files/gnssd.conf", "+mode=0"),
    ("fault/data-wrong-device", "recipes-telematics/data-mount/files/data.mount", "+What=/dev/vdb1"),
    ("fault/logshipper-oom", "recipes-telematics/logshipper/files/logshipper.conf", "+buffer_mb=2048"),
])
def test_each_fault_branch_carries_exactly_its_bug(lab, branch, file, needle):
    diff = git(lab, "diff", "golden", branch)
    assert git(lab, "diff", "--name-only", "golden", branch).split() == [file]
    assert needle in diff


def test_lab_scripts_avoid_linux_only_commands():
    # sed -i differs between GNU (Linux) and BSD (macOS): setup-lab.sh failed on macOS until 7b.
    # The setsid command does not exist on macOS: boot-and-capture.sh hung there until 7f.
    import re
    for f in sorted((ROOT / "lab").rglob("*.sh")):
        code = "\n".join(line for line in f.read_text().splitlines() if not line.lstrip().startswith("#"))
        assert "sed -i" not in code, f"{f.name} uses sed -i; use the portable edit() helper"
        assert not re.search(r"(^|[\s;&|])setsid\s", code), f"{f.name} calls the setsid command, which macOS lacks"


def _fake_build(tmp_path):
    deploy = tmp_path / "build-qemu" / "tmp" / "deploy" / "images" / "qemuarm64"
    deploy.mkdir(parents=True)
    for name in ("eda-lab-image-qemuarm64.rootfs.ext4", "eda-lab-image-qemuarm64.rootfs.qemuboot.conf", "Image"):
        (deploy / name).write_text("x")
    return {**os.environ, "YOCTO": str(tmp_path), "SLOTS": str(tmp_path / "slots"), "EDA_SKIP_POKY": "1"}


def test_flash_installs_rootfs_settings_and_kernel_in_one_slot(tmp_path):
    # Yocto 4.2+ names files <image>-<machine>.rootfs.*; runqemu wants "-image-" in the rootfs name and the
    # kernel next to the boot settings. The first real boots failed on each of these until 7c to 7e.
    env = _fake_build(tmp_path)
    p = subprocess.run([str(ROOT / "lab" / "qemuarm64" / "flash.sh")], env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    slot = tmp_path / "slots" / "current"
    assert sorted(f.name for f in slot.iterdir()) == ["Image", "eda-lab-image-current.ext4", "eda-lab-image-current.qemuboot.conf"]
    p = subprocess.run([str(ROOT / "lab" / "qemuarm64" / "recovery.sh")], env=env, capture_output=True, text=True)
    assert p.returncode != 0 and "no golden slot" in p.stderr


def test_boot_stops_at_once_when_runqemu_fails(tmp_path):
    env = _fake_build(tmp_path)
    subprocess.run([str(ROOT / "lab" / "qemuarm64" / "flash.sh")], env=env, check=True, capture_output=True)
    fake = tmp_path / "runqemu"
    fake.write_text("#!/bin/sh\necho 'runqemu - ERROR - KERNEL not found'\nsleep 60\n")
    fake.chmod(0o755)
    env["RUNQEMU"] = str(fake)
    p = subprocess.run([str(ROOT / "lab" / "qemuarm64" / "boot-and-capture.sh"), str(tmp_path / "boot.log"), "120"],
                       env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == 1 and "KERNEL not found" in p.stderr


def test_image_forwards_the_journal_to_the_console():
    lab = ROOT / "lab" / "meta-eda-lab"
    assert "eda-console" in (lab / "recipes-core" / "images" / "eda-lab-image.bb").read_text()
    assert "ForwardToConsole=yes" in (lab / "recipes-core" / "eda-console" / "files" / "10-eda-console.conf").read_text()


def test_lab_scripts_parse():
    for f in sorted((ROOT / "lab").rglob("*.sh")):
        subprocess.run(["bash", "-n", str(f)], check=True)


def test_shipped_profile_loads():
    p = load_profile(ROOT / "lab" / "profiles" / "qemuarm64.yaml")
    assert p.source.base_branch == "golden" and p.boot.timeout_s == 400 and p.verify.must_contain == ["login:"]


def test_edits_become_a_patch_that_git_accepts(lab, tmp_path):
    git(lab, "checkout", "-q", "fault/missing-modem-conf")
    try:
        prof, runner = profile_for(lab, tmp_path), Runner(None)
        files = read_source(prof, runner)
        assert RECIPE in files and "modem.conf ${D}" not in files[RECIPE]
        anchor = "    install -m 0644 ${WORKDIR}/modem-config.sh ${D}${libexecdir}/modem-config.sh\n"
        new, problems = apply_edits(files, [Edit(path=RECIPE, old_text=anchor, new_text=anchor + LOST_LINE, why="restore")])
        assert problems == []
        patch = unified_patch(files, new)
        ok, msg = check_patch(prof, runner, patch)
        assert ok, msg
        assert git(lab, "status", "--porcelain") == ""          # --check changed nothing
    finally:
        git(lab, "checkout", "-q", "golden")


def test_bad_edits_are_reported():
    files = {"a.conf": "x=1\nx=1\n"}
    _, problems = apply_edits(files, [Edit(path="a.conf", old_text="x=1", new_text="x=2", why=""),
                                      Edit(path="b.conf", old_text="y", new_text="z", why="")])
    assert "occurs 2 times" in problems[0] and "not a file" in problems[1]


def test_fixable_needs_edits_and_a_way_to_verify():
    with pytest.raises(ValueError):
        FixProposal(fixable=True, root_cause="r", summary="s", risk="low", confidence=0.5)
    FixProposal(fixable=False, root_cause="hardware", summary="none", risk="none", confidence=0.2)


class Scripted:
    """A fake model that returns prepared replies in order."""

    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    def complete(self, system, user, max_tokens=1500):
        self.calls += 1
        return LLMResponse(text=self.replies.pop(0), model="scripted", input_tokens=100, output_tokens=50)


TRIAGE = TriageResult(fault_class=FaultClass.FAILED_UNIT, confidence=0.9, summary="modem-config cannot open its config file",
                      evidence=[EvidenceLine(line_no=40, text="modem-config: error: cannot open /etc/telematics/modem.conf", why="missing file")])


def reply(old_text):
    return json.dumps({"fixable": True, "root_cause": "the recipe no longer installs modem.conf",
                       "summary": "install modem.conf again", "risk": "none beyond this package", "confidence": 0.9,
                       "edits": [{"path": RECIPE, "old_text": old_text, "new_text": old_text + LOST_LINE, "why": "restore the install line"}],
                       "verify_must_contain": ["modem-config: APN=lab.apn, configured"],
                       "verify_must_not_contain": ["cannot open /etc/telematics/modem.conf"]})


def test_run_fix_retries_a_wrong_edit_then_proposes_a_patch_that_applies(lab, tmp_path):
    git(lab, "checkout", "-q", "fault/missing-modem-conf")
    try:
        anchor = "    install -m 0644 ${WORKDIR}/modem-config.sh ${D}${libexecdir}/modem-config.sh\n"
        model = Scripted([reply("    install -m 0644 modem.conf /etc\n"), reply(anchor)])   # first edit does not match the file
        out = run_fix(profile_for(lab, tmp_path), Runner(None), TRIAGE, "L0040: modem-config: error ...",
                      lambda tier: model, DecisionModel(), ROOT / "prompts")
        assert model.calls == 2 and out["record"].attempts == 2
        assert out["applies"], out["apply_check"]
        assert "+    install -m 0644 ${WORKDIR}/modem.conf" in out["patch"]
        assert out["route"] == "capability map: fix -> cloud"
        assert out["gate"]["tier"] == "T3" and "need a human" in out["gate"]["decision"]
    finally:
        git(lab, "checkout", "-q", "golden")


def test_gate_statement_is_complete():
    p = FixProposal(fixable=True, root_cause="rc", summary="s", risk="r", confidence=0.8,
                    edits=[Edit(path="f", old_text="a", new_text="b", why="w")], verify_must_contain=["ok"], verify_must_not_contain=["bad"])
    g = gate_statement(TRIAGE, p, "./build.sh", "./flash.sh", "./recovery.sh")
    assert all(g[k] for k in ("hypothesis", "expected_observation", "refuting_observation", "command", "recovery_precondition"))


def test_profile_checks_pass_locally(lab, tmp_path):
    for s in ("build.sh", "flash.sh", "recovery.sh", "boot-and-capture.sh"):
        (tmp_path / s).write_text("#!/bin/sh\n")
        (tmp_path / s).chmod(0o755)
    results = check_profile(profile_for(lab, tmp_path), Runner(None))
    assert all(ok for _, ok, _ in results), results


def test_a_declined_proposal_has_nothing_to_apply():
    p = FixProposal(fixable=False, root_cause="the disk comes from the QEMU configuration", summary="none", risk="none", confidence=0.6)
    g = gate_statement(TRIAGE, p, "./build.sh", "./flash.sh", "./recovery.sh")
    assert g["command"].startswith("none") and "nothing to apply" in g["decision"]
