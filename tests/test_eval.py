import json
from pathlib import Path

import pytest

from agent.config import Settings, make_llm_factory
from eval.run_eval import run, summarize

ROOT = Path(__file__).resolve().parent.parent
SCEN = ROOT / "eval" / "scenarios.yaml"


def test_mock_batch_counts_and_consistency(tmp_path):
    res = run(SCEN, ["mock"], repeats=2, out_dir=tmp_path, mock=True, only="easy")
    s = res["summary"]["tiers"]["mock"]
    assert s["n"] == 20 and s["errors"] == 0          # 7 easy scenarios, 3 with a misleading prior, x2 repeats
    assert s["accuracy"] == 1.0 and s["consistency"] == 1.0
    assert s["mean_cost_usd"] is None                  # no prices in the test
    assert Path(res["csv"]).exists() and Path(res["summary_path"]).exists()


def test_failed_runs_become_rows_not_crashes(tmp_path):
    failing = make_llm_factory(Settings(), mock=True, mock_fail_always=True)
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, factory=failing, fail_fast=0, only="easy")
    s = res["summary"]["tiers"]["mock"]
    assert s["n"] == 10 and s["errors"] == 10 and s["accuracy"] == 0.0
    assert s["consistency"] is None and s["anchoring_gap"] is None   # identical "error" answers are not agreement
    assert s["mean_evidence_fidelity"] is None
    text = Path(res["csv"]).read_text()
    assert "NoValidOutput" in text and "Sure! Here is my analysis" in text   # the raw reply is kept for diagnosis


def test_publish_requires_label(tmp_path):
    with pytest.raises(ValueError):
        run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True, publish=True, publish_dir=tmp_path / "pub")


def test_publish_copies_csv_and_summary(tmp_path):
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True, label="mock-check", publish=True, publish_dir=tmp_path / "pub")
    assert res["published"] and (tmp_path / "pub" / "mock-check.csv").exists()
    assert json.loads((tmp_path / "pub" / "mock-check.summary.json").read_text())["label"] == "mock-check"


def test_overrides_reach_the_settings(tmp_path):
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True, prompt="v2", temperature=0.7, local_model="llama3.2:3b")
    a = res["summary"]["args"]
    assert (a["prompt"], a["temperature"], a["local_model"]) == ("v2", 0.7, "llama3.2:3b")


def test_consistency_detects_disagreement():
    base = {"tier": "local", "prior": "none", "scenario": "s", "label": "oom", "baseline_correct": 1, "error": "", "prompt": "v2"}
    rows = [{**base, "predicted": "oom", "correct": 1}, {**base, "predicted": "panic", "correct": 0}]
    assert summarize(rows)["local"]["consistency"] == 0.0


def test_summary_survives_a_dated_pricing_file(tmp_path, monkeypatch):
    priced = tmp_path / "pricing.yaml"
    priced.write_text("checked_on: 2026-10-26\nsource: https://example.com\ncloud:\n  claude-sonnet-5-5:\n"
                      "    input_per_mtok: 2.0\n    output_per_mtok: 10.0\nlocal:\n  usd_per_hour: null\n")
    monkeypatch.setenv("EDA_PRICING", str(priced))
    import importlib

    import agent.config
    import eval.run_eval
    importlib.reload(agent.config)
    importlib.reload(eval.run_eval)
    res = eval.run_eval.run(SCEN, ["mock"], repeats=1, out_dir=tmp_path / "out", mock=True)
    assert json.loads(Path(res["summary_path"]).read_text())["pricing_checked_on"] == "2026-10-26"


def test_fail_fast_stops_before_publishing(tmp_path):
    from eval.run_eval import BatchAborted

    failing = make_llm_factory(Settings(), mock=True, mock_fail_always=True)
    with pytest.raises(BatchAborted, match="first 3 runs"):
        run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, factory=failing, label="x", publish=True, publish_dir=tmp_path / "pub")
    assert not (tmp_path / "pub").exists() and not list(tmp_path.glob("*.csv"))


def _split_factory():
    """Local always fails, cloud always answers: every call escalates."""
    from agent.llm.mock_client import MockClient
    from agent.schemas import Tier

    bad, good = MockClient(fail_always=True), MockClient(model="mock-cloud")
    return lambda tier: good if tier == Tier.CLOUD else bad


def test_escalations_are_reported_separately(tmp_path):
    res = run(SCEN, ["local"], repeats=1, out_dir=tmp_path, factory=_split_factory(), only="easy")
    s = res["summary"]["tiers"]["local"]
    assert s["errors"] == 0 and s["escalations"] == 10 and s["escalation_rate"] == 1.0
    assert s["without_escalation"]["n"] == 0 and s["models"] == ["mock-cloud"]


def test_no_escalation_keeps_local_failures_local(tmp_path):
    res = run(SCEN, ["local"], repeats=1, out_dir=tmp_path, factory=_split_factory(), no_escalation=True, fail_fast=0, only="easy")
    s = res["summary"]["tiers"]["local"]
    assert s["errors"] == 10 and s["escalations"] == 0 and res["summary"]["args"]["no_escalation"] is True


def test_preflight_catches_a_missing_local_model(tmp_path, monkeypatch):
    import sys
    import types

    from eval.run_eval import BatchAborted

    class Client:
        def __init__(self, host=None):
            pass

        def show(self, model):
            raise RuntimeError(f"model '{model}' not found")

    monkeypatch.setitem(sys.modules, "ollama", types.SimpleNamespace(Client=Client))
    with pytest.raises(BatchAborted, match="ollama pull llama3.2:3b"):
        run(SCEN, ["local"], repeats=1, out_dir=tmp_path, local_model="llama3.2:3b")
    assert not list(tmp_path.glob("*.csv"))


def test_difficulty_split_and_only_flag(tmp_path):
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True, only="hard")
    s = res["summary"]["tiers"]["mock"]
    assert set(s["by_difficulty"]) == {"hard"} and s["n"] == 16      # 10 hard scenarios, 6 with a misleading prior
    # the mock applies the regex rules, so on the hard set it scores exactly the baseline
    h = s["by_difficulty"]["hard"]
    assert h["accuracy"] == h["baseline_accuracy"] == 0.1
    assert s["per_scenario"]["h1_panic_on_oom"]["answers"] == {"panic": 1}


def test_full_run_reports_both_difficulties(tmp_path):
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True)
    bd = res["summary"]["tiers"]["mock"]["by_difficulty"]
    assert bd["easy"]["accuracy"] == 1.0 and bd["hard"]["accuracy"] == 0.1


def test_paired_anchoring_counts_changed_answers_not_scenario_mix():
    # the first hard batch: 2 of 4 misleading pairs wrong, but wrong with the honest symptom too
    base = {"tier": "local", "label": "x", "baseline_correct": 0, "error": "", "prompt": "v2", "repeat": 0}
    rows = []
    for sc, ok in (("a", 1), ("b", 1), ("c", 0), ("d", 0)):
        for prior in ("none", "misleading"):
            rows.append({**base, "scenario": sc, "prior": prior, "predicted": "right" if ok else "wrong", "correct": ok})
    rows += [{**base, "scenario": s, "prior": "none", "predicted": "right", "correct": 1} for s in ("e", "f", "g", "h")]
    s = summarize(rows)["local"]
    assert s["anchoring_gap"] == 0.25                                   # the misleading unpaired figure
    assert s["anchoring_paired"] == {"pairs": 4, "changed": 0, "change_rate": 0.0, "flipped_to_wrong": 0, "flipped_to_right": 0}


def test_paired_anchoring_detects_a_flip():
    base = {"tier": "local", "label": "x", "baseline_correct": 0, "error": "", "prompt": "v2", "repeat": 0, "scenario": "a"}
    rows = [{**base, "prior": "none", "predicted": "oom", "correct": 1}, {**base, "prior": "misleading", "predicted": "panic", "correct": 0}]
    ap = summarize(rows)["local"]["anchoring_paired"]
    assert ap["changed"] == 1 and ap["flipped_to_wrong"] == 1


def test_ids_filter_runs_only_the_held_out_cases(tmp_path):
    ids = ["h9_cgroup_oom_then_device_timeout", "h10_one_off_crash_then_missing_binary"]
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True, ids=ids)
    ps = res["summary"]["tiers"]["mock"]["per_scenario"]
    assert set(k.replace(" (misleading)", "") for k in ps) == set(ids)
    assert all(v["holdout"] for v in ps.values()) and res["summary"]["tiers"]["mock"]["n"] == 4


def test_unknown_id_is_refused(tmp_path):
    from eval.run_eval import BatchAborted
    with pytest.raises(BatchAborted, match="Unknown scenario"):
        run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, mock=True, ids=["h99_nope"])


def test_auto_tier_applies_the_routing_rule(tmp_path):
    # mock answers on every tier, so only the routing is being tested: on the easy set, the GNSS crash loop
    # (two runs) and the eMMC hang (one run) carry two kinds of error, 3 of 10 runs
    res = run(SCEN, ["auto"], repeats=1, out_dir=tmp_path, factory=make_llm_factory(Settings(), mock=True), only="easy")
    s = res["summary"]["tiers"]["auto"]
    assert s["errors"] == 0 and s["cloud_share"] == 0.3
    text = Path(res["csv"]).read_text()
    assert "rule sends to cloud" in text and "capability map: triage -> local" in text
