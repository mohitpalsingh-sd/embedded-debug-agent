"""Target profiles: how to read, build, flash, recover and boot a target, given by the engineer.

A profile names a host (reached over SSH, or this machine when host is null), a source tree in git, and
one script per step. The agent runs only the scripts named here, in the profile's workdir on that host.

    name: qemuarm64-lab
    host: mohit@thinkpad
    workdir: /media/new_partition/yocto/lab/qemuarm64
    source: {path: /media/new_partition/yocto/meta-eda-lab, base_branch: golden}
    build: {script: ./build.sh}
    flash: {script: ./flash.sh}
    recovery: {script: ./recovery.sh}
    boot: {script: ./boot-and-capture.sh, timeout_s: 400}
    verify: {must_contain: ["login:"], original_failure_must_be_gone: true}
"""
from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class Step(BaseModel):
    script: str
    timeout_s: int = 3600


class SourceSpec(BaseModel):
    path: str
    base_branch: str = "golden"


class VerifySpec(BaseModel):
    must_contain: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)
    original_failure_must_be_gone: bool = True
    baseline_log: str | None = None  # a healthy boot log on the host; its lines never count as "failure still present"


class TargetProfile(BaseModel):
    name: str
    emulated: bool = False  # QEMU and similar; only an emulated target accepts --approve-all
    manual_flash: bool = False  # a person writes the image (an SD card); eda repair refuses, eda fix and eda verify work
    host: str | None = None
    workdir: str
    source: SourceSpec
    build: Step
    flash: Step
    recovery: Step
    boot: Step
    verify: VerifySpec = Field(default_factory=VerifySpec)


def load_profile(path: str | Path) -> TargetProfile:
    return TargetProfile.model_validate(yaml.safe_load(Path(path).read_text()))


class Runner:
    """Runs shell commands on the profile's host: over SSH (key-based, never a password prompt) or locally."""

    def __init__(self, host: str | None):
        self.host = host

    def run(self, command: str, timeout: int = 120, stdin: str | None = None) -> tuple[int, str]:
        argv = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", self.host, command] if self.host else ["bash", "-c", command]
        try:
            p = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, f"timed out after {timeout} s"
        except FileNotFoundError as e:
            return 127, str(e)
        return p.returncode, (p.stdout + p.stderr).strip()


MARK = "===EDA-FILE "


def read_source(profile: TargetProfile, runner: Runner, max_bytes: int = 80_000) -> dict[str, str]:
    """Every tracked text file in the source tree, read in one command. Binary files are skipped."""
    src = shlex.quote(profile.source.path)
    cmd = (f"cd {src} && git ls-files -z | while IFS= read -r -d '' f; do "
           f"if grep -Iq . \"$f\" 2>/dev/null || [ ! -s \"$f\" ]; then printf '\\n{MARK}%s===\\n' \"$f\"; cat \"$f\"; fi; done")
    rc, out = runner.run(cmd, timeout=60)
    if rc != 0:
        raise RuntimeError(f"cannot read the source tree at {profile.source.path}: {out[:300]}")
    files: dict[str, str] = {}
    for chunk in out.split("\n" + MARK)[1:]:
        head, _, body = chunk.partition("===\n")
        files[head] = body
    if sum(len(v) for v in files.values()) > max_bytes:
        raise RuntimeError(f"source tree is larger than {max_bytes} bytes; point the profile at the layer, not the whole tree")
    return files


def check_patch(profile: TargetProfile, runner: Runner, patch: str) -> tuple[bool, str]:
    """`git apply --check` on the host: does the patch apply cleanly? Changes nothing."""
    rc, out = runner.run(f"cd {shlex.quote(profile.source.path)} && git apply --check -", timeout=60, stdin=patch)
    return rc == 0, out


MIN_FREE_KB = 1024 * 1024  # 1 GB; BitBake stops all tasks when /tmp drops below its own limits


def free_space(profile: TargetProfile, runner: Runner) -> list[tuple[str, int]]:
    """Free space in KB on the host's /tmp and on the workdir's filesystem."""
    rc, out = runner.run(f"df -Pk /tmp {shlex.quote(profile.workdir)}", timeout=20)
    rows = []
    for line in out.splitlines()[1:] if rc == 0 else []:
        parts = line.split()
        if len(parts) >= 6 and parts[3].isdigit():
            rows.append((parts[5], int(parts[3])))
    return rows


def check_profile(profile: TargetProfile, runner: Runner) -> list[tuple[str, bool, str]]:
    """Read-only checks: the host answers, the workdir and scripts exist, the source is a git repository."""
    results = []
    rc, out = runner.run("echo ok", timeout=20)
    results.append(("host reachable" + (f" ({profile.host})" if profile.host else " (local)"), rc == 0 and out.endswith("ok"), out[-200:]))
    wd = shlex.quote(profile.workdir)
    rc, out = runner.run(f"test -d {wd} && echo ok")
    results.append((f"workdir {profile.workdir}", rc == 0, out[-200:]))
    for step in ("build", "flash", "recovery", "boot"):
        script = getattr(profile, step).script
        rc, out = runner.run(f"cd {wd} && test -x {shlex.quote(script)} && echo ok")
        results.append((f"{step} script {script} is executable", rc == 0, out[-200:]))
    src = shlex.quote(profile.source.path)
    rc, out = runner.run(f"git -C {src} rev-parse --abbrev-ref HEAD")
    results.append((f"source {profile.source.path} is a git repository", rc == 0, f"on branch {out}" if rc == 0 else out[-200:]))
    rc, out = runner.run(f"git -C {src} rev-parse --verify --quiet {shlex.quote(profile.source.base_branch)}")
    results.append((f"base branch {profile.source.base_branch} exists", rc == 0, out[-200:]))
    for mount, kb in free_space(profile, runner):
        results.append((f"free space on {mount}: {kb / 1048576:.1f} GB (need 1 GB)", kb >= MIN_FREE_KB, ""))
    return results
