from pathlib import Path

import pytest

from agent import intake
from agent.config import Settings, make_llm_factory
from agent.decision import DecisionModel
from agent.llm.mock_client import MockClient
from agent.memory import CaseMemory
from agent.observe import logs
from agent.orchestrator import Orchestrator
from agent.schemas import FaultClass, Tier

ROOT = Path(__file__).resolve().parent.parent
LABELS = {"oom_kill.log": "oom", "panic_early.log": "panic", "failed_unit.log": "failed_unit",
          "crash_loop.log": "crash_loop", "no_boot.log": "no_boot", "hang.log": "hang"}


def make(tmp_path, **kw):
    settings = Settings()
    decision = DecisionModel.from_yaml(settings.capability_map)
    factory = make_llm_factory(settings, mock=True, **kw)
    return Orchestrator(factory, decision, CaseMemory(tmp_path / "memory.json"), settings.prompts_dir, tmp_path / "runs")


@pytest.mark.parametrize("name,label", LABELS.items())
def test_end_to_end_mock_triage(tmp_path, name, label):
    orch = make(tmp_path)
    ctx = intake.build_context(platform="qemuarm64")
    r = orch.run_triage(logs.load_log(ROOT / "samples" / name), ctx, source=name)
    assert r["triage"]["fault_class"] == label
    kinds = r["features"]["tags"]
    expected = "cloud" if len(kinds) >= 2 else "local"          # the routing rule (capability_map.yaml)
    assert r["call"]["tier"] == expected and r["call"]["attempts"] == 1
    assert ("rule sends to cloud" in r["route_reason"]) == (expected == "cloud")
    assert all(e["line_no"] > 0 for e in r["triage"]["evidence"])
    assert Path(r["saved_to"]).exists()


def test_malformed_first_reply_is_retried(tmp_path):
    orch = make(tmp_path, mock_fail_first=True)
    ctx = intake.build_context(platform="qemuarm64")
    r = orch.run_triage(logs.load_log(ROOT / "samples" / "oom_kill.log"), ctx)
    assert r["triage"]["fault_class"] == "oom" and r["call"]["attempts"] == 2


def test_image_mismatch_is_reported(tmp_path):
    orch = make(tmp_path)
    ctx = intake.build_context(image_claimed="6.6.52-yocto-standard-image2", platform="qemuarm64")
    r = orch.run_triage(logs.load_log(ROOT / "samples" / "oom_kill.log"), ctx)
    assert r["image_identity_note"] and r["image_identity_note"].startswith("MISMATCH")


def test_second_run_hits_memory_and_trusted_entry_skips_llm(tmp_path):
    orch = make(tmp_path)
    ctx = intake.build_context(platform="qemuarm64")
    lines = logs.load_log(ROOT / "samples" / "crash_loop.log")
    r1 = orch.run_triage(lines, ctx)
    assert r1["features"]["memory_hit"] is False
    sig = logs.signature(logs.extract_evidence(lines))
    assert orch.memory.promote(sig, "qemuarm64")
    r2 = orch.run_triage(lines, ctx)
    assert r2["call"]["tier"] == Tier.NONE.value and r2["call"]["model"] is None
    assert r2["triage"]["fault_class"] == FaultClass.CRASH_LOOP.value


def test_memory_is_platform_scoped(tmp_path):
    orch = make(tmp_path)
    lines = logs.load_log(ROOT / "samples" / "oom_kill.log")
    orch.run_triage(lines, intake.build_context(platform="qcom-rb3gen2"))
    sig = logs.signature(logs.extract_evidence(lines))
    orch.memory.promote(sig, "qcom-rb3gen2")
    r = orch.run_triage(lines, intake.build_context(platform="nxp-imx8mp"))
    assert r["features"]["memory_hit"] is False and r["call"]["tier"] == "local"


def test_mock_client_handles_empty_excerpt():
    out = MockClient().complete("sys", "no numbered lines here")
    assert '"fault_class": "unknown"' in out.text


def test_privacy_keeps_a_multi_kind_log_local(tmp_path):
    orch = make(tmp_path)
    ctx = intake.build_context(platform="qemuarm64", privacy=True)
    orch.decision.policy = ctx.policy
    r = orch.run_triage(logs.load_log(ROOT / "samples" / "hang.log"), ctx)
    assert len(r["features"]["tags"]) >= 2 and r["call"]["tier"] == "local"
    assert "rule wants cloud, but privacy" in r["route_reason"]
