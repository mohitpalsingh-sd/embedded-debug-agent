"""Decision model v1: a capability-map table plus policy constraints.

Chooses the cheapest compute route that should get a call right. It never
chooses actions; T0..T3 belong to the gate. v2 replaces the table lookup with a
classifier trained on the deployment study's labels (see docs).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from agent.schemas import PolicyFlags, Tier

DEFAULT_MAP = {
    "triage": "local",
    "hypothesis": "cloud",
    "probe": "local",
    "verify": "local",
    "regression": "cloud",
    "skeptic": "cloud",
}


class DecisionModel:
    def __init__(self, capability_map: dict[str, str] | None = None, policy: PolicyFlags | None = None):
        self.map = {**DEFAULT_MAP, **(capability_map or {})}
        self.policy = policy or PolicyFlags()
        self.cloud_calls = 0
        self.log: list[dict] = []

    @classmethod
    def from_yaml(cls, path: str | Path, policy: PolicyFlags | None = None) -> DecisionModel:
        data = yaml.safe_load(Path(path).read_text()) or {}
        return cls(data.get("capability_map", data), policy)

    def cloud_allowed(self) -> bool:
        return self.policy.online and not self.policy.privacy_restricted and self.cloud_calls < self.policy.max_cloud_calls

    def route(self, subagent: str, features: dict | None = None) -> Tier:
        f = features or {}
        if f.get("memory_hit_trusted"):
            tier = Tier.NONE
        elif f.get("force_tier"):
            tier = Tier(f["force_tier"])
        else:
            default = Tier(self.map.get(subagent, "local"))
            if f.get("local_failed"):
                tier = Tier.CLOUD if self.cloud_allowed() else Tier.HUMAN
            elif default == Tier.CLOUD and not self.cloud_allowed():
                tier = Tier.LOCAL
            else:
                tier = default
        if tier == Tier.CLOUD:
            self.cloud_calls += 1
        self.log.append({"subagent": subagent, "tier": tier.value, "features": f})
        return tier
