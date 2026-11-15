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
boot with no failure lines whose last boot completed (a login prompt or the multi-user target) is reported as
`none` without asking a model, and `eda fix` and `eda repair` stop there. A kernel banner the journal replays
(`kernel[215]: [ 0.000000] Linux version ...`) is not a new boot; on the Pi that replay arrives after the login
prompt.

## The Raspberry Pi 3B+

The same layer and faults run on a physical board: built for `raspberrypi3-64`, written to an SD card, and
recorded over a 3.3 V USB-TTL serial cable. The build host needs the layer in `build-rpi` once:

```bash
cd /media/new_partition/yocto && source poky/oe-init-build-env build-rpi
bitbake-layers add-layer ../meta-eda-lab
grep -q '^ENABLE_UART' conf/local.conf || echo 'ENABLE_UART = "1"' >> conf/local.conf
```

**Wiring** (Pi unpowered): cable GND to pin 6, the cable's RX to pin 8 (the Pi's TX), the cable's TX to pin 10
(the Pi's RX), the cable's power wire unconnected. Pins 6, 8 and 10 are the 3rd, 4th and 5th pins of the outer
row, counted from the SD-card end. A silent console almost always means RX and TX need swapping.

**Capture** one branch per run, on the build host (`/dev/sdX` is the card in a USB reader; find it with
`lsblk -d -o NAME,SIZE,RM,TRAN,MODEL`):

```bash
cd /media/new_partition/yocto/lab/rpi3
./capture.sh golden /dev/sdX
for f in missing-modem-conf gnssd-bad-mode logshipper-oom; do ./capture.sh "$f" /dev/sdX; done
git -C /media/new_partition/yocto/meta-eda-lab checkout -q golden
```

`capture.sh` builds the branch, writes the card (asking you to type the device name, and refusing NVMe disks,
partitions and anything that is not a removable card), waits while you move the card to the Pi, then records
180 s of console to `logs/real-pi/<name>.log` while you power the Pi on. Flashing `golden` also keeps its
image for `recovery.sh`.

**Evaluate** on the Mac:

```bash
mkdir -p samples/real-pi
scp 'mohit@mohit-ThinkPad-X1-Carbon-7th.local:/media/new_partition/yocto/logs/real-pi/*.log' samples/real-pi/
make real-pi
```

**Fix by hand, verify by the agent.** The card has to move between the reader and the Pi, so `eda repair` refuses
the Pi's profile (`manual_flash: true`). The loop still closes, with a person doing the flashing:

```bash
eda fix samples/real-pi/missing-modem-conf.log --target lab/profiles/rpi3.yaml --platform raspberrypi3-64 \
    --source-branch fault/missing-modem-conf
# on the build host: apply runs/fix_<stamp>.patch on a new branch of meta-eda-lab, ./build.sh, ./flash.sh /dev/sdX,
# move the card, ./boot-and-capture.sh logs/real-pi/missing-modem-conf-fixed.log; copy that log to the Mac
eda verify samples/real-pi/missing-modem-conf.log samples/real-pi/missing-modem-conf-fixed.log \
    --fix runs/fix_<stamp>.json --baseline samples/real-pi/golden.log
```

`eda verify` runs the same deterministic checks as `eda repair` (the fix's success lines present, its failure lines
gone, the original evidence lines gone with numbers masked, a login prompt), without calling a model.

## Keep the build host awake the right way

Builds and captures run for a long time, so the host must not suspend. Do it with logind settings, never by masking
the sleep targets: with `suspend.target` masked, systemd-logind retries the refused suspend in a tight loop and
writes three lines to `auth.log` each time. On this lab's host that wrote 27 GB in a week and filled the root
partition twice, halting BitBake.

```bash
sudo mkdir -p /etc/systemd/logind.conf.d
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\nIdleAction=ignore\n' \
    | sudo tee /etc/systemd/logind.conf.d/50-no-suspend.conf
sudo reboot
```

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
