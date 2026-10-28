import csv
from pathlib import Path

from eval.route_sim import load_rows, scenario_features, simulate

ROOT = Path(__file__).resolve().parent.parent
HARD = ["h1_panic_on_oom", "h2_hung_task_panic", "h3_oom_red_herring", "h4_truncated_wrong_dtb", "h5_rootwait_forever",
        "h6_watchdog_reset", "h7_noisy_crash_loop", "h8_one_off_user_fault"]
MISLEADING = {"h1_panic_on_oom", "h2_hung_task_panic", "h3_oom_red_herring", "h8_one_off_user_fault"}


def _write(path, wrong, lat, cost):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["scenario", "prior", "repeat", "correct", "latency_ms", "cost_usd"])
        w.writeheader()
        for sc in HARD:
            for prior in ("none", "misleading") if sc in MISLEADING else ("none",):
                for rep in range(3):
                    w.writerow({"scenario": sc, "prior": prior, "repeat": rep, "correct": 0 if sc in wrong else 1,
                                "latency_ms": lat, "cost_usd": cost})


def _results(tmp_path):
    # shaped like the first hard batches: llama3.1:8b missed h3 and h8, the cloud got everything
    _write(tmp_path / "local.csv", {"h3_oom_red_herring", "h8_one_off_user_fault"}, 20000, "")
    _write(tmp_path / "cloud.csv", set(), 11300, 0.0208)
    feats = scenario_features(ROOT / "eval" / "scenarios.yaml")
    return {r["policy"]: r for r in simulate(load_rows([tmp_path / "local.csv"]), load_rows([tmp_path / "cloud.csv"]), feats)}, feats


def test_all_local_and_all_cloud_reproduce_the_batches(tmp_path):
    res, _ = _results(tmp_path)
    assert res["all local"]["accuracy_hard"] == 0.667 and res["all local"]["cost_per_call"] == 0     # 24 of 36 runs
    assert res["all cloud"]["accuracy_hard"] == 1.0 and res["all cloud"]["cloud_share"] == 1.0


def test_oracle_sends_only_the_misses_to_the_cloud(tmp_path):
    res, _ = _results(tmp_path)
    o = res["oracle (needs the answer, not deployable)"]
    assert o["accuracy"] == 1.0 and o["cloud_share"] == 0.333                                        # 12 of 36 runs


def test_competing_tags_catches_both_misses(tmp_path):
    res, feats = _results(tmp_path)
    assert len(feats["h3_oom_red_herring"]["tags"]) >= 2 and len(feats["h8_one_off_user_fault"]["tags"]) >= 2
    r = res["competing tags → cloud"]
    assert r["accuracy"] == 1.0 and r["cloud_share"] < 1.0
