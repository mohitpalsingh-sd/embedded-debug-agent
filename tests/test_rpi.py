"""The Raspberry Pi lab (iteration 8d): writing an SD card is refused unless it is plainly a removable card, the
agent cannot close the loop on a hand-flashed target, and eda verify checks a fix flashed by a person."""
import json
import os
import subprocess
from pathlib import Path

import yaml
from typer.testing import CliRunner

from agent.cli import app
from agent.schemas import FaultClass
from agent.target import load_profile

ROOT = Path(__file__).resolve().parent.parent
RPI = ROOT / "lab" / "rpi3"


def run(script, *args, **env):
    e = {**os.environ, "EDA_SKIP_POKY": "1", **env}
    return subprocess.run([str(RPI / script), *args], env=e, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)


def test_flash_needs_a_device():
    p = run("flash.sh")
    assert p.returncode == 2 and "usage" in p.stderr


def test_flash_refuses_internal_disks_and_partitions():
    assert "NVMe" in run("flash.sh", "/dev/nvme0n1").stderr
    assert "not a partition" in run("flash.sh", "/dev/sda1").stderr
    assert "not a partition" in run("flash.sh", "/dev/mmcblk0p2").stderr
    assert "expected /dev/sdX" in run("flash.sh", "/dev/disk2").stderr
    p = run("flash.sh", "/dev/sdq")
    assert p.returncode == 2 and "no such block device" in p.stderr


def test_recovery_needs_a_golden_image(tmp_path):
    p = run("recovery.sh", "/dev/sda", SLOTS=str(tmp_path))
    assert p.returncode == 1 and "no golden image" in p.stderr


def test_capture_needs_the_serial_port(tmp_path):
    p = run("boot-and-capture.sh", str(tmp_path / "x.log"), "5", TTY=str(tmp_path / "ttyUSB9"))
    assert p.returncode == 1 and "no serial port" in p.stderr


def test_rpi_profile_is_hand_flashed():
    p = load_profile(ROOT / "lab" / "profiles" / "rpi3.yaml")
    assert p.manual_flash and not p.emulated and p.workdir.endswith("/lab/rpi3")
    for step in (p.build, p.flash, p.recovery, p.boot):
        assert (RPI / step.script).stat().st_mode & 0o111


def test_repair_refuses_a_hand_flashed_target(tmp_path):
    log = tmp_path / "x.log"
    log.write_text("x\n")
    res = CliRunner().invoke(app, ["repair", str(log), "--target", str(ROOT / "lab" / "profiles" / "rpi3.yaml")])
    assert res.exit_code == 2 and "flashed by hand" in res.output and "eda verify" in res.output


def test_pi_scenarios_are_well_formed():
    sc = yaml.safe_load((ROOT / "eval" / "scenarios_real_pi.yaml").read_text())["scenarios"]
    assert len({s["id"] for s in sc}) == len(sc) == 4
    assert {s["label"] for s in sc} <= {c.value for c in FaultClass}
    assert all(s["log"].startswith("samples/real-pi/") for s in sc)
    assert [s["label"] for s in sc].count("none") == 1


FAILING = """[    0.000000] Linux version 6.6.63-v8 (oe-user@oe-host)
[   16.411828] sh[208]: modem-config: error: cannot open /etc/telematics/modem.conf: No such file or directory
[   16.449252] systemd[1]: modem-config.service: Failed with result 'exit-code'.
[FAILED] Failed to start Modem configuration service.
raspberrypi3-64 login:
"""
FIXED = """[    0.000000] Linux version 6.6.63-v8 (oe-user@oe-host)
[    6.099294] FAT-fs (mmcblk0p1): Volume was not properly unmounted. Some data may be corrupt. Please run fsck.
[    8.436366] sh[221]: modem-config: APN=lab.apn, configured
[    9.000000] systemd[1]: Reached target Multi-User System.
raspberrypi3-64 login:
[   12.149511] kernel[215]: [    0.000000] Linux version 6.6.63-v8 (oe-user@oe-host)
"""


def _fix_json(tmp_path):
    f = tmp_path / "fix.json"
    f.write_text(json.dumps({"proposal": {
        "fixable": True, "root_cause": "modem.conf is not installed", "summary": "install it", "risk": "low", "confidence": 0.9,
        "edits": [{"path": "r.bb", "old_text": "a", "new_text": "b", "why": "w"}],
        "verify_must_contain": ["modem-config: APN=lab.apn, configured"],
        "verify_must_not_contain": ["cannot open /etc/telematics/modem.conf"]}}))
    return f


def _runs_in(tmp_path, monkeypatch):
    import agent.cli
    from agent.config import Settings
    monkeypatch.setattr(agent.cli, "Settings", lambda: Settings(runs_dir=tmp_path / "runs"))


def test_verify_accepts_a_real_fix(tmp_path, monkeypatch):
    _runs_in(tmp_path, monkeypatch)
    old, new = tmp_path / "old.log", tmp_path / "new.log"
    old.write_text(FAILING)
    new.write_text(FIXED)
    res = CliRunner().invoke(app, ["verify", str(old), str(new), "--fix", str(_fix_json(tmp_path))])
    assert res.exit_code == 0, res.output
    assert "fixed and verified" in res.output and "rule baseline on the new boot: none" in res.output
    assert len(list((tmp_path / "runs").glob("verify_*.json"))) == 1


def test_verify_rejects_a_boot_that_still_fails(tmp_path, monkeypatch):
    _runs_in(tmp_path, monkeypatch)
    old = tmp_path / "old.log"
    old.write_text(FAILING)
    res = CliRunner().invoke(app, ["verify", str(old), str(old), "--fix", str(_fix_json(tmp_path))])
    assert res.exit_code == 1 and "not verified" in res.output
