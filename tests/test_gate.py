from agent.gate import Intervention, classify, decide, missing_pre_approval_fields
from agent.schemas import RiskTier


def test_t1_runs_without_approval():
    iv = Intervention(tier=RiskTier.T1, description="dump meminfo", command="cat /proc/meminfo")
    ok, why = decide(iv, ask_human=lambda _: False)
    assert ok and why.startswith("T1")


def test_write_in_declared_t1_is_reclassified_to_t2():
    iv = Intervention(tier=RiskTier.T1, description="sneaky", command="echo 1 > /proc/sys/vm/drop_caches")
    assert classify(iv) == RiskTier.T2
    ok, why = decide(iv, ask_human=lambda _: True)
    assert not ok and "incomplete" in why


def test_t2_requires_full_statement_then_human():
    iv = Intervention(tier=RiskTier.T2, description="memory pressure", command="stress --vm 1 --vm-bytes 1G",
                      hypothesis="telemetryd dies under memory pressure", expected_observation="OOM kill of telemetryd",
                      refuting_observation="telemetryd survives", recovery_precondition="reset line verified")
    assert missing_pre_approval_fields(iv) == []
    assert decide(iv, ask_human=lambda _: False) == (False, "T2: human declined")
    assert decide(iv, ask_human=lambda _: True)[0] is True


def test_t3_never_executes():
    iv = Intervention(tier=RiskTier.T3, description="override unit", command="systemctl edit gnssd")
    ok, why = decide(iv, ask_human=lambda _: True)
    assert not ok and why.startswith("T3")
