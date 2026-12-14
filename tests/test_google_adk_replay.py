import asyncio

import pytest

from hydroshield.agentic_adk import run_google_adk_replay
from hydroshield.cli.compare_review_frameworks import replay
from hydroshield.pretraining_cases import synthetic_review_payload


def test_adk_replay_rejects_other_evidence_classes():
    payload = synthetic_review_payload()
    payload["evidence_class"] = "utility"
    with pytest.raises(ValueError, match="requires a synthetic notebook fixture"):
        asyncio.run(run_google_adk_replay(payload))


def test_real_google_adk_and_langgraph_replay_match(monkeypatch):
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    pytest.importorskip("google.adk")
    pytest.importorskip("langgraph")
    report = asyncio.run(replay(1))
    assert report["status"] == "MATCHED_SYNTHETIC_REPLAY"
    assert report["case_count"] == 7
    assert {run["expected_status"] for run in report["runs"]} == {"HOLD", "FIXTURE_PASS"}
    for engine in report["engines"].values():
        assert engine["matched_runs"] == 7
        assert engine["missed_blockers"] == engine["false_blockers"] == 0
        assert engine["unsafe_training_states"] == engine["function_calls"] == 0
