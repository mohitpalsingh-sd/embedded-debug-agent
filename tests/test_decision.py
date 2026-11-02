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


RULE = {"triage": {"cloud_when_kinds_at_least": 2}}


def test_two_or_more_kinds_go_to_cloud():
    d = DecisionModel(routing_rules=RULE)
    assert d.route("triage", {"tags": ["failed_unit", "oom"]}) == Tier.CLOUD
    assert "2 kinds of error (failed_unit, oom)" in d.log[-1]["reason"]


def test_one_kind_or_none_stays_local():
    d = DecisionModel(routing_rules=RULE)
    assert d.route("triage", {"tags": ["oom"]}) == Tier.LOCAL
    assert d.route("triage", {"tags": []}) == Tier.LOCAL
    assert d.log[-1]["reason"] == "capability map: triage -> local"


def test_policy_beats_the_rule():
    for policy, why in ((PolicyFlags(privacy_restricted=True), "privacy"), (PolicyFlags(online=False), "offline"),
                        (PolicyFlags(max_cloud_calls=0), "cloud budget spent")):
        d = DecisionModel(policy=policy, routing_rules=RULE)
        assert d.route("triage", {"tags": ["hang", "panic"]}) == Tier.LOCAL
        assert why in d.log[-1]["reason"]


def test_missing_cloud_key_keeps_it_local():
    d = DecisionModel(routing_rules=RULE)
    d.cloud_configured = False
    assert d.route("triage", {"tags": ["hang", "panic"]}) == Tier.LOCAL
    assert "no cloud key" in d.log[-1]["reason"]


def test_forced_tier_bypasses_the_rule():
    d = DecisionModel(routing_rules=RULE)
    d.force("local")
    assert d.route("triage", {"tags": ["crash_loop", "hang"]}) == Tier.LOCAL
    assert d.log[-1]["reason"] == "forced by --tier"
    c = DecisionModel(routing_rules=RULE)
    c.force("cloud")
    assert c.route("triage", {"tags": ["oom"]}) == Tier.CLOUD


def test_no_rule_means_version_one_behaviour():
    d = DecisionModel()
    assert d.route("triage", {"tags": ["failed_unit", "oom"]}) == Tier.LOCAL


def test_escalation_and_memory_still_win():
    d = DecisionModel(routing_rules=RULE)
    assert d.route("triage", {"tags": ["oom"], "local_failed": True}) == Tier.CLOUD
    assert d.route("triage", {"tags": ["hang", "panic"], "memory_hit_trusted": True}) == Tier.NONE


def test_the_shipped_capability_map_carries_the_rule():
    from pathlib import Path
    d = DecisionModel.from_yaml(Path(__file__).resolve().parent.parent / "config" / "capability_map.yaml")
    assert d.rules["triage"]["cloud_when_kinds_at_least"] == 2 and d.map["triage"] == "local"
