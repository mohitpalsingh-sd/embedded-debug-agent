from agent.decision import DecisionModel
from agent.schemas import PolicyFlags, Tier


def test_defaults_follow_capability_map():
    d = DecisionModel()
    assert d.route("triage") == Tier.LOCAL
    assert d.route("hypothesis") == Tier.CLOUD


def test_privacy_flag_bars_cloud():
    d = DecisionModel(policy=PolicyFlags(privacy_restricted=True))
    assert d.route("hypothesis") == Tier.LOCAL
    assert d.route("triage", {"local_failed": True}) == Tier.HUMAN


def test_offline_bars_cloud():
    d = DecisionModel(policy=PolicyFlags(online=False))
    assert d.route("regression") == Tier.LOCAL


def test_local_failure_escalates_when_allowed():
    d = DecisionModel()
    assert d.route("triage", {"local_failed": True}) == Tier.CLOUD


def test_trusted_memory_hit_skips_llm():
    d = DecisionModel()
    assert d.route("triage", {"memory_hit_trusted": True}) == Tier.NONE


def test_cloud_budget():
    d = DecisionModel(policy=PolicyFlags(max_cloud_calls=1))
    assert d.route("hypothesis") == Tier.CLOUD
    assert d.route("hypothesis") == Tier.LOCAL  # budget spent, falls back
    assert len(d.log) == 2
