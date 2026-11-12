"""Decision model v1.5: a capability-map table, one measured routing rule, and policy limits.

Chooses the cheapest compute route that should get a call right. It never chooses actions;
T0..T3 belong to the gate.

The routing rule (iteration 6): for triage, if the regex scan found two or more different kinds of
error, ask the cloud; otherwise follow the table (local). It was chosen by replaying logged runs
(eval/route_sim.py, iteration 5): on 78 runs it matched all-cloud accuracy (0.96) at $0.0136 instead
of $0.0209 per log. Policy is a hard limit: --privacy, --offline, a spent cloud budget or a missing
cloud key keep the log local whatever the rule says. A forced tier (--tier local|cloud) bypasses the
rule. v2 replaces table and rule with a classifier trained on the evaluation's own labels.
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
    "fix": "cloud",
}


class DecisionModel:
    def __init__(self, capability_map: dict[str, str] | None = None, policy: PolicyFlags | None = None,
                 routing_rules: dict | None = None):
        self.map = {**DEFAULT_MAP, **(capability_map or {})}
        self.policy = policy or PolicyFlags()
        self.rules = routing_rules or {}
        self.cloud_calls = 0
        self.forced = False
        self.cloud_configured = True  # set False when no cloud key is available; the rule then stays local
        self.log: list[dict] = []

    @classmethod
    def from_yaml(cls, path: str | Path, policy: PolicyFlags | None = None) -> DecisionModel:
        data = yaml.safe_load(Path(path).read_text()) or {}
        table = data.get("capability_map", {k: v for k, v in data.items() if k != "routing_rules"})
        return cls(table, policy, data.get("routing_rules") or {})

    def force(self, tier: str) -> None:
        """--tier local|cloud: every sub-agent uses that tier and routing rules are bypassed."""
        self.map = {k: tier for k in self.map}
        self.forced = True

    def cloud_barred_reason(self) -> str | None:
        if not self.policy.online:
            return "offline"
        if self.policy.privacy_restricted:
            return "privacy"
        if self.cloud_calls >= self.policy.max_cloud_calls:
            return "cloud budget spent"
        if not self.cloud_configured:
            return "no cloud key configured"
        return None

    def cloud_allowed(self) -> bool:
        return self.cloud_barred_reason() is None

    def route(self, subagent: str, features: dict | None = None) -> Tier:
        f = features or {}
        default = Tier(self.map.get(subagent, "local"))
        barred = self.cloud_barred_reason()
        if f.get("healthy_boot"):
            tier, reason = Tier.NONE, f"no failure evidence and the boot reached a login prompt (L{f['healthy_boot']:04d}): no model needed"
        elif f.get("memory_hit_trusted"):
            tier, reason = Tier.NONE, "trusted memory match: no model needed"
        elif f.get("force_tier"):
            tier, reason = Tier(f["force_tier"]), "forced by caller"
        elif f.get("local_failed"):
            tier = Tier.CLOUD if barred is None else Tier.HUMAN
            reason = "local failed twice; escalating to cloud" if barred is None else f"local failed twice; cloud barred ({barred})"
        else:
            tier, reason = default, ("forced by --tier" if self.forced else f"capability map: {subagent} -> {default.value}")
            kinds = sorted(f.get("tags") or [])
            threshold = (self.rules.get(subagent) or {}).get("cloud_when_kinds_at_least")
            if not self.forced and threshold and default == Tier.LOCAL and len(kinds) >= threshold:
                if barred is None:
                    tier, reason = Tier.CLOUD, f"{len(kinds)} kinds of error ({', '.join(kinds)}): rule sends to cloud"
                else:
                    reason = f"{len(kinds)} kinds of error ({', '.join(kinds)}): rule wants cloud, but {barred}; staying local"
            elif default == Tier.CLOUD and barred is not None:
                tier, reason = Tier.LOCAL, f"capability map says cloud, but {barred}; using local"
        if tier == Tier.CLOUD:
            self.cloud_calls += 1
        self.log.append({"subagent": subagent, "tier": tier.value, "reason": reason, "features": f})
        return tier
