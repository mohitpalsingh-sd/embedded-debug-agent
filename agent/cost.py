"""Dollar cost of a call, from config/pricing.yaml.

Rates are deliberately left empty in the repository: prices change, so copy the current
rates from the provider's pricing page into config/pricing.yaml (with the date you checked)
before reporting any dollar figure. With no rates, cost is None and reports fall back to
tokens and latency.

Cloud cost = input tokens x input rate + output tokens x output rate (per million tokens).
Local cost = wall-clock seconds x (usd_per_hour / 3600), if you set what an hour of your
host costs (power plus amortized hardware); otherwise None.

Known simplification: an escalated call's tokens are summed across its local and cloud
attempts and priced at the final tier's rate, which slightly overstates its cost.
"""
from __future__ import annotations

from pathlib import Path

import yaml


def load_pricing(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text()) or {}


def cost_usd(call: dict, pricing: dict) -> float | None:
    tier = call.get("tier")
    if tier == "none":
        return 0.0
    if tier == "cloud":
        rates = (pricing.get("cloud") or {}).get(call.get("model") or "") or {}
        rin, rout = rates.get("input_per_mtok"), rates.get("output_per_mtok")
        if rin is None or rout is None:
            return None
        return (call.get("input_tokens") or 0) / 1e6 * rin + (call.get("output_tokens") or 0) / 1e6 * rout
    if tier == "local":
        per_hour = (pricing.get("local") or {}).get("usd_per_hour")
        if per_hour is None or call.get("latency_ms") is None:
            return None
        return call["latency_ms"] / 3.6e6 * per_hour
    return None
