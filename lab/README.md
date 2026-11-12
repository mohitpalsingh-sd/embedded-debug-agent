# Lab: real faults on qemuarm64

`meta-eda-lab` is a small Yocto layer with five simulated telematics services. Its `golden` branch is healthy;
each `fault/*` branch carries one real bug in the source, for the agent to diagnose and, later, fix.

| Branch | The bug | Expected diagnosis |
| --- | --- | --- |
| `fault/missing-modem-conf` | the recipe no longer installs `/etc/telematics/modem.conf` | failed_unit (and the gateway's dependency fails) |
| `fault/wrong-execstart` | the unit starts `/usr/bin/telematics-gateway`, which is not installed | failed_unit (`status=203/EXEC`) |
| `fault/gnssd-bad-mode` | the config selects fix mode 0, which does not exist; the daemon dereferences NULL | crash_loop |
| `fault/data-wrong-device` | the mount unit waits for `/dev/vdb1`, which QEMU does not have | hang (device timeout) |
| `fault/logshipper-oom` | a 2,048 MB buffer on a 512 MB machine | oom |

## One-time setup (on the Yocto build host)

Copy this folder next to your Yocto checkout, from the Mac:

```bash
scp -r lab mohit@mohit-ThinkPad-X1-Carbon-7th.local:/media/new_partition/yocto/
```

Then on the build host:

```bash
cd /media/new_partition/yocto/lab
./setup-lab.sh
```

It creates `meta-eda-lab` as its own git repository with the six branches, adds it to `build-qemu`, and gives
QEMU 512 MB of memory. Paths come from `qemuarm64/env.sh`; override `YOCTO` if your checkout lives elsewhere.

## Capture real logs (on the build host, inside tmux)

```bash
cd /media/new_partition/yocto/lab/qemuarm64
./capture.sh golden
for f in missing-modem-conf wrong-execstart gnssd-bad-mode data-wrong-device logshipper-oom; do ./capture.sh "$f"; done
```

Each capture checks out the branch, builds `eda-lab-image` (incremental after the first), "flashes" it into
`slots/current/` (root filesystem, boot settings and kernel, as a real update would), boots it with
`runqemu ... snapshot` and records 210 seconds of console to `logs/real/<name>.log`, stopping at once if
`runqemu` reports an error. `golden` also saves `slots/golden/`, which `recovery.sh` restores. (`runqemu` looks
for the kernel next to the boot settings, and only accepts a root filesystem whose name contains `-image-`.)

The image includes `eda-console`, which tells journald to forward the journal to the serial console. Without it,
service output and systemd's failure details (`status=203/EXEC`, `restart counter is at 3`) stay in the journal
and the serial capture shows only one-line status messages.

## Evaluate on the real logs (on the Mac)

`eval/scenarios_real.yaml` lists the five fault logs with their labels. After copying them into `samples/real/`:

```bash
make real
```

runs them on local 8B and the cloud (prompt v2) and publishes `real-local-8b-v2` and `real-cloud-v2`. Real
captures carry terminal colour codes and carriage returns; `load_log` strips both and keeps line numbers equal to
the file's, so citations still point at the right lines.

## Close the loop (on the Mac)

`eda repair` does everything `eda fix` does, then applies the patch on a new branch, builds, flashes, boots and
verifies, stopping for your approval before applying and before flashing (T3). If the fix does not verify, it
offers to restore the golden image. The source always goes back to the branch it started on; the fix branch is
kept for you to review.

```bash
eda repair samples/real/missing-modem-conf.log --target lab/profiles/qemuarm64.yaml --platform qemuarm64 \
    --source-branch fault/missing-modem-conf
```

Verification is deterministic: the fix's own success lines must appear in the fresh boot log, its failure lines
must be gone, the original failure's evidence lines must be gone (numbers and PIDs masked, lines in the healthy
`golden.log` ignored), and the login prompt must appear.

`make repairs` runs the loop over all five faults unattended and writes `docs/results/repairs-v2.md`. Approving
every step in advance is accepted only because the profile says `emulated: true`; a physical board is refused.

## A healthy boot is not a failure

`samples/real/golden.log` is a negative control in `eval/scenarios_real.yaml`: the right answer is `none`. Before
iteration 8c, local 8B called it `no_boot`, quoting harmless lines verbatim (so the citation check passed). Now a
boot with no failure lines whose last boot reached a login prompt is reported as `none` without asking a model,
and `eda fix` and `eda repair` stop there.

## Diagnose and propose a fix (on the Mac)

```bash
mkdir -p samples/real
scp 'mohit@mohit-ThinkPad-X1-Carbon-7th.local:/media/new_partition/yocto/logs/real/*.log' samples/real/
eda target check lab/profiles/qemuarm64.yaml
eda fix samples/real/missing-modem-conf.log --target lab/profiles/qemuarm64.yaml --platform qemuarm64 \
    --source-branch fault/missing-modem-conf
```

`eda fix` diagnoses the log, reads the layer over SSH, asks the Fix sub-agent for exact edits, turns them into a
patch, checks it with `git apply --check` (which changes nothing) and prints the gate's T3 statement. Nothing is
applied, built or flashed: that is iteration 8, one human approval per step.
