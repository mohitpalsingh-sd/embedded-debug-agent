import json
from pathlib import Path

import pytest

from agent.config import Settings, make_llm_factory
from eval.run_eval import run, summarize

ROOT = Path(__file__).resolve().parent.parent
SCEN = ROOT / "eval" / "scenarios.yaml"


def test_mock_batch_counts_and_consistency(tmp_path):
    res = run(SCEN, ["mock"], repeats=2, out_dir=tmp_path, mock=True)
    s = res["summary"]["tiers"]["mock"]
    assert s["n"] == 20 and s["errors"] == 0          # 7 scenarios, 3 with a misleading prior, x2 repeats
    assert s["accuracy"] == 1.0 and s["consistency"] == 1.0
    assert s["mean_cost_usd"] is None                  # no prices in the test
    assert Path(res["csv"]).exists() and Path(res["summary_path"]).exists()


def test_failed_runs_become_rows_not_crashes(tmp_path):
    failing = make_llm_factory(Settings(), mock=True, mock_fail_always=True)
    res = run(SCEN, ["mock"], repeats=1, out_dir=tmp_path, factory=failing)
    s = res["summary"]["tiers"]["mock"]
    assert s["n"] == 10 and s["errors"] == 10 and s["accuracy"] == 0.0
    assert s["mean_evidence_fidelity"] is None
    assert "RuntimeError" in Path(res["csv"]).read_text()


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
