"""Replay transport: a captured serial log stands in for the board. Phase 1's only transport."""
from __future__ import annotations

from pathlib import Path

from agent.observe.logs import load_log


class ReplayTransport:
    name = "replay"

    def __init__(self, log_path: str | Path):
        self.log_path = Path(log_path)

    def capabilities(self) -> set[str]:
        return {"boot_log"}

    def read_boot_log(self) -> list[str]:
        return load_log(self.log_path)

    def run_readonly(self, script: str) -> str:
        raise NotImplementedError("replay transport has no live target; T1 probes need Phase 2")
