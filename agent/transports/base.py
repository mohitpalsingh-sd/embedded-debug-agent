"""Transport abstraction. Each board advertises what it offers at session start.

Phase 1 ships only the replay transport (captured logs). Serial, ADB, SSH and
power control are stubs with the intended library named, so the interface is
fixed before any hardware arrives.
"""
from __future__ import annotations

from typing import Protocol


class Transport(Protocol):
    name: str

    def capabilities(self) -> set[str]: ...
    def read_boot_log(self) -> list[str]: ...
    def run_readonly(self, script: str) -> str: ...  # T1 only; the gate decides what reaches here


class SerialTransport:
    name = "serial"  # pyserial on /dev/cu.* (macOS) or /dev/ttyUSB* (Linux)

    def __init__(self, device: str, baud: int = 115200):
        raise NotImplementedError("Phase 2: pyserial capture with timestamps and reset-aware framing")


class AdbTransport:
    name = "adb"  # subprocess calls to the platform-tools binary: push, shell, pull

    def __init__(self, serial: str | None = None):
        raise NotImplementedError("Phase 2: adb push/shell/pull wrapper with device detection")


class SshTransport:
    name = "ssh"  # paramiko; fallback where adbd is absent (Jetson, i.MX)

    def __init__(self, host: str, user: str = "root"):
        raise NotImplementedError("Phase 2: paramiko exec with a read-only command allowlist")


class PowerControl:
    name = "power"  # USB relay or smart plug; required before any T2 is approved

    def __init__(self, backend: str):
        raise NotImplementedError("Phase 3: reset and power-cycle with a verified recovery check")
