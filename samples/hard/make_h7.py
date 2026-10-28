"""Regenerates h7_noisy_crash_loop.log: about 3,000 lines of ordinary Raspberry Pi 4 boot and
runtime chatter with a camera-service crash loop buried around line 1,700. Seeded, so the output is
identical on every run. The noise deliberately avoids every pattern in agent/observe/logs.py, so the
only evidence lines are the crash loop itself.

    python samples/hard/make_h7.py
"""
import random
from pathlib import Path

rng = random.Random(530)
HEAD = [
    "U-Boot 2024.01 (Oct 07 2026 - 09:02:11 +0000)",
    "DRAM:  3.9 GiB",
    "RPI 4 Model B (0xd03114)",
    "Starting kernel ...",
    "[    0.000000] Booting Linux on physical CPU 0x0000000000 [0x410fd083]",
    "[    0.000000] Linux version 6.6.22-v8 (oe-user@oe-host) (aarch64-poky-linux-gcc (GCC) 13.2.0, GNU ld (GNU Binutils) 2.42) #1 SMP PREEMPT Tue Oct  7 09:12:44 UTC 2026",
    "[    0.000000] Machine model: Raspberry Pi 4 Model B Rev 1.5",
    "[    0.000000] Kernel command line: coherent_pool=1M 8250.nr_uarts=1 console=ttyS0,115200 root=/dev/mmcblk0p2 rootfstype=ext4 rootwait",
]
BOOT = [
    "bcm2835-dma fe007000.dma: DMA legacy API manager, dmachans=0x1",
    "raspberrypi-firmware soc:firmware: Attached to firmware from 2026-09-30T12:01:44",
    "mmc0: SDHCI controller on fe340000.mmc [fe340000.mmc] using ADMA",
    "usbcore: registered new interface driver usbfs",
    "bcmgenet fd580000.ethernet: GENET 5.0 EPHY: 0x0000",
    "xhci_hcd 0000:01:00.0: xHCI Host Controller",
    "vc4-drm gpu: bound fe600000.firmwarekms (ops vc4_fkms_ops)",
    "EXT4-fs (mmcblk0p2): mounted filesystem with ordered data mode. Quota mode: none.",
    "systemd[1]: Reached target Local File Systems.",
    "systemd[1]: Started Network Time Synchronization.",
]
UNITS = ["Telemetry Collector", "GNSS daemon", "CAN bus gateway", "OTA update agent", "Metrics exporter", "Log rotation", "Bluetooth service"]


def ts(t):
    return f"[{t:12.6f}]"


def noise(t):
    k = rng.random()
    if k < 0.30:
        return f"{ts(t)} telemetryd[812]: uploaded batch {rng.randint(1000, 9999)} ({rng.randint(40, 400)} records, {rng.randint(12, 90)} ms)"
    if k < 0.50:
        return f"{ts(t)} gnssd[701]: fix 3D sats={rng.randint(6, 14)} hdop={rng.uniform(0.6, 2.2):.1f}"
    if k < 0.62:
        return f"{ts(t)} cangw[744]: frames rx={rng.randint(10000, 99999)} tx={rng.randint(1000, 9999)} errors=0"
    if k < 0.72:
        return f"{ts(t)} systemd[1]: Starting {rng.choice(UNITS)}..."
    if k < 0.82:
        return f"{ts(t)} systemd[1]: Started {rng.choice(UNITS)}."
    if k < 0.90:
        return f"{ts(t)} bcmgenet fd580000.ethernet eth0: Link is Up - 1Gbps/Full - flow control rx/tx"
    if k < 0.96:
        return f"{ts(t)} audit: type=1334 audit({t:.3f}:{rng.randint(100, 999)}): prog-id={rng.randint(10, 99)} op=LOAD"
    return f"{ts(t)} ota-agent[790]: checked for updates, none available"


def crash_loop(t):
    out = [f"{ts(t)} systemd[1]: Starting Camera service...", f"{ts(t + 0.01)} systemd[1]: Started Camera service."]
    pid = 1820
    for n in range(1, 6):
        t += 0.1
        out += [
            f"{ts(t)} cameraservice[{pid}]: unhandled level 3 permission fault (11) at 0x0000ffff9a3c2000, esr 0x000000009200004f, in libcamhal.so.3[ffff9a3a0000+40000]",
            f"{ts(t + 0.001)} CPU: 2 PID: {pid} Comm: cameraservice Not tainted 6.6.22-v8 #1",
            f"{ts(t + 0.002)} systemd[1]: cameraservice.service: Main process exited, code=dumped, status=11/SEGV",
        ]
        if n < 5:
            out += [f"{ts(t + 0.1)} systemd[1]: cameraservice.service: Scheduled restart job, restart counter is at {n}.",
                    f"{ts(t + 0.11)} systemd[1]: Started Camera service."]
        pid += 14
        t += 0.1
    out += [f"{ts(t + 0.2)} systemd[1]: cameraservice.service: Start request repeated too quickly.",
            f"{ts(t + 0.2)} systemd[1]: cameraservice.service: Failed with result 'core-dump'.",
            f"{ts(t + 0.2)} systemd[1]: Failed to start Camera service."]
    return out, t + 0.3


lines = list(HEAD)
t = 0.4
for b in BOOT:
    t += rng.uniform(0.05, 0.3)
    lines.append(f"{ts(t)} {b}")
while len(lines) < 1700:
    t += rng.uniform(0.05, 0.4)
    lines.append(noise(t))
loop, t = crash_loop(t + 1)
lines += loop
while len(lines) < 3000:
    t += rng.uniform(0.05, 0.4)
    lines.append(noise(t))
Path(__file__).with_name("h7_noisy_crash_loop.log").write_text("\n".join(lines) + "\n")
print(f"wrote {len(lines)} lines")
