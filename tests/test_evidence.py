from pathlib import Path

from agent.observe import logs
from agent.observe.evidence import check_evidence
from agent.schemas import EvidenceLine

ROOT = Path(__file__).resolve().parent.parent
LINES = logs.load_log(ROOT / "samples" / "oom_kill.log")


def test_verbatim_citation_is_ok():
    e = [EvidenceLine(line_no=42, text=LINES[41], why="oom kill")]
    r = check_evidence(LINES, e)
    assert r["fidelity"] == 1.0 and r["details"][0]["verdict"] == "ok"


def test_mangled_line_number_is_relocated():
    # what llama3.1:8b actually did: L0042 -> 2042, quote shortened with "..."
    e = [EvidenceLine(line_no=2042, text="Out of memory: Killed process 812 (telemetryd) ...", why="x")]
    r = check_evidence(LINES, e)
    d = r["details"][0]
    assert r["fidelity"] == 0.0 and d["verdict"] == "wrong_line_no" and d["text_found_at"] == 42


def test_out_of_range_with_no_matching_text():
    e = [EvidenceLine(line_no=9999, text="completely invented line about usb", why="x")]
    assert check_evidence(LINES, e)["details"][0]["verdict"] == "line_out_of_range"


def test_right_text_wrong_line_in_range():
    e = [EvidenceLine(line_no=5, text="Out of memory: Killed process 812 (telemetryd)", why="x")]
    r = check_evidence(LINES, e)
    assert r["details"][0]["verdict"] == "wrong_line_no" and r["details"][0]["text_found_at"] == 42


def test_invented_text_is_flagged():
    e = [EvidenceLine(line_no=10, text="usb 1-1: device descriptor read/64, error -71", why="x")]
    assert check_evidence(LINES, e)["details"][0]["verdict"] == "not_in_log"
