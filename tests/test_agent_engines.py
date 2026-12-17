"""The same review in each engine: equal outcomes, no dropped hold, no broken handoff, and a stop for a person."""

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("flask")
from backend.evals import comparison, engines  # noqa: E402
from backend.evals.comparison import HANDOFFS, build, compare, review_cases, run_handoff, run_review  # noqa: E402

ROOT = Path(__file__).parents[1]
NAMES = ["direct_python", "langgraph", pytest.param("google_adk", marks=pytest.mark.filterwarnings("ignore"))]


def engine(tmp_path, name, case=None):
    found, missing = engines.engines(build(tmp_path, case))
    if name in missing:
        pytest.skip(missing[name])
    return found[name]


@pytest.mark.parametrize("name", NAMES)
def test_every_review_case_ends_as_expected(tmp_path, name):
    one = engine(tmp_path, name)
    cases = review_cases()
    assert len(cases) == 30 and {case.id for case in cases} >= {"INTAKE-01", "INTAKE-02", "FLOOD-01", "WATER-01", "SAT-01", "SAT-02"}
    for case in cases:
        row = run_review(one, case)
        assert not row["failed"] and not row["missed_hold"] and not row["false_hold"] and row["waited"] and not row["notes"], row


@pytest.mark.parametrize("case", HANDOFFS, ids=lambda case: case.title)
@pytest.mark.parametrize("name", NAMES)
def test_every_handoff_scenario_ends_as_expected(tmp_path, name, case):
    row = run_handoff(engine(tmp_path, name, case), case)
    assert row["ok"] and not row["let_through"] and not row["missed_hold"], row


def test_the_scores_notice_a_dropped_hold_and_a_broken_handoff(tmp_path, monkeypatch):
    """The comparison must be able to fail."""
    real = engines.merge

    def careless(state, update):
        real(state, {name: value for name, value in update.items() if name != "held"})
    monkeypatch.setattr(engines, "merge", careless)
    case = next(item for item in review_cases() if item.id == "INTAKE-02")
    with pytest.raises(comparison.ContractError):  # The result's own contract refuses a held case without a hold.
        run_review(engine(tmp_path, "direct_python"), case)
    row = {"case": "x", "failed": [], "missed_hold": True, "false_hold": False, "waited": True, "notes": ["STALE_HANDOVER"], "ms": 1.0}
    bad = {"case": "y", "ok": False, "let_through": True, "missed_hold": False, "false_hold": True, "waited": True, "notes": []}
    found = comparison.score([row], [bad], "Broken")
    assert (found["matched_runs"], found["missed_blockers"], found["false_blockers"], found["broken_handoffs_let_through"]) == (0, 1, 1, 1)
    assert found["notes_fired"] == 1


def test_a_missing_adk_is_reported_and_not_hidden(tmp_path, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "backend.agents.adk_engine", None)
    monkeypatch.setattr(comparison, "review_cases", lambda: review_cases()[:2])
    monkeypatch.setattr(comparison, "HANDOFFS", HANDOFFS[:1])
    report = compare(tmp_path, 1)
    assert report["status"] == "PARTLY_RUN" and report["engines"]["google_adk"]["status"] == "NOT_RUN" and report["engines"]["google_adk"]["reason"]


def test_the_page_and_the_document_show_the_same_matched_result():
    text = (ROOT / "frontend/demo/framework-receipt.js").read_text(encoding="utf-8")
    report = json.loads(text[text.index("{"):text.rindex(";")])
    document = (ROOT / "docs/AGENT_ENGINES.md").read_text(encoding="utf-8")
    assert report["status"] == "MATCHED" and report["provider_calls"] == 0
    assert (report["review_cases"], report["handoff_scenarios"]) == (len(review_cases()), len(HANDOFFS))
    for item in report["engines"].values():
        assert item["matched_runs"] == item["runs"] == report["review_cases"] * report["repeats"] + len(HANDOFFS)
        assert re.search(rf"\| {item['label']} \| {item['matched_runs']} / {item['runs']} \|.*\| {item['p50_ms']:.1f} ms \| {item['p95_ms']:.1f} ms \|", document)


def test_the_comparison_stays_out_of_the_public_build():
    assert "scripts/bundle_files.py" in (ROOT / "scripts/build_vercel.sh").read_text(encoding="utf-8")  # test_module_boundaries.py checks its list.
    hosted = (ROOT / "deploy/vercel/pyproject.toml").read_text(encoding="utf-8")
    assert re.findall(r'"(google[^"]*|litellm[^"]*)"', hosted) == ["google-adk==2.15.1"]  # The second engine, pinned. No other Google or model package.
