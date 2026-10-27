import pytest

from agent.cost import cost_usd, load_pricing

PRICED = {"cloud": {"m-cloud": {"input_per_mtok": 3.0, "output_per_mtok": 15.0}}, "local": {"usd_per_hour": 0.36}}


def test_unpriced_is_none():
    assert cost_usd({"tier": "cloud", "model": "m-cloud", "input_tokens": 1000, "output_tokens": 100}, {}) is None
    assert cost_usd({"tier": "local", "latency_ms": 1000}, {}) is None


def test_cloud_cost_uses_per_million_rates():
    c = cost_usd({"tier": "cloud", "model": "m-cloud", "input_tokens": 1_000_000, "output_tokens": 100_000}, PRICED)
    assert abs(c - (3.0 + 1.5)) < 1e-9


def test_unknown_cloud_model_is_none():
    assert cost_usd({"tier": "cloud", "model": "other", "input_tokens": 10, "output_tokens": 10}, PRICED) is None


def test_local_cost_from_wall_clock():
    assert abs(cost_usd({"tier": "local", "latency_ms": 10_000}, PRICED) - 0.001) < 1e-12


def test_no_llm_route_is_free():
    assert cost_usd({"tier": "none"}, PRICED) == 0.0


def test_typo_in_pricing_file_fails_fast(tmp_path):
    f = tmp_path / "pricing.yaml"
    f.write_text("local:\n  usd_per_hour: null.\n")      # the trailing period makes it the text "null."
    with pytest.raises(ValueError, match="usd_per_hour"):
        load_pricing(f)


def test_valid_pricing_file_loads(tmp_path):
    f = tmp_path / "pricing.yaml"
    f.write_text("cloud:\n  m:\n    input_per_mtok: 2.0\n    output_per_mtok: 10\nlocal:\n  usd_per_hour: null\n")
    assert load_pricing(f)["cloud"]["m"]["output_per_mtok"] == 10


def test_unquoted_date_becomes_text(tmp_path):
    f = tmp_path / "pricing.yaml"
    f.write_text("checked_on: 2026-10-26\ncloud:\n  m:\n    input_per_mtok: 2.0\n    output_per_mtok: 10.0\n")
    assert load_pricing(f)["checked_on"] == "2026-10-26"
