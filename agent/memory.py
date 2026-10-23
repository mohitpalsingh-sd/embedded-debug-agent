"""Episodic case memory: JSON-backed, provenance- and platform-tagged, provisional until a human promotes it."""
from __future__ import annotations

import json
from pathlib import Path

from agent.schemas import MemoryEntry


class CaseMemory:
    def __init__(self, path: str | Path = "runs/memory.json"):
        self.path = Path(path)
        self.entries: list[MemoryEntry] = []
        if self.path.exists():
            self.entries = [MemoryEntry.model_validate(e) for e in json.loads(self.path.read_text() or "[]")]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps([e.model_dump() for e in self.entries], indent=2))

    def lookup(self, signature: str | None, platform: str) -> MemoryEntry | None:
        """Same signature on the same platform only. A Qualcomm fact is never an NXP fact."""
        if not signature:
            return None
        hits = [e for e in self.entries if e.signature == signature and e.platform == platform]
        hits.sort(key=lambda e: (e.trusted, e.confidence), reverse=True)
        return hits[0] if hits else None

    def add(self, entry: MemoryEntry) -> None:
        self.entries.append(entry)
        self.save()

    def promote(self, signature: str, platform: str) -> bool:
        """Human validation step: marks an entry trusted so it can serve the no-LLM route."""
        hit = self.lookup(signature, platform)
        if not hit:
            return False
        hit.trusted = True
        self.save()
        return True
