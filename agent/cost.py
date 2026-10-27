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

from datetime import date
from pathlib import Path

import yaml


def _check(name: str, value) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int | float)):
        raise ValueError(f"pricing file: {name} must be a number or left empty (null), got {value!r}")


def load_pricing(path: str | Path) -> dict:
    """Reads the pricing file and rejects anything that is not a number or empty, so a typo such
    as `null.` stops the batch at the start instead of crashing it halfway through."""
    p = Path(path)
    if not p.exists():
        return {}
    data = yaml.safe_load(p.read_text()) or {}
    for model, rates in (data.get("cloud") or {}).items():
        for key in ("input_per_mtok", "output_per_mtok"):
            _check(f"cloud.{model}.{key}", (rates or {}).get(key))
    _check("local.usd_per_hour", (data.get("local") or {}).get("usd_per_hour"))
    if isinstance(data.get("checked_on"), date):  # YAML turns an unquoted 2026-10-26 into a date object
        data["checked_on"] = data["checked_on"].isoformat()
    return data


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
