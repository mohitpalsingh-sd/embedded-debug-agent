from agent.cost import cost_usd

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
