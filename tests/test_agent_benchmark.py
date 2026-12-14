from __future__ import annotations

import importlib.util

import pytest

from hydroshield.agent_benchmark import run_agent_benchmark, write_agent_benchmark
from hydroshield.pretraining_cases import frozen_pretraining_cases


def test_frozen_cases_have_unique_ids_hashes_and_expected_direct_results() -> None:
    cases = frozen_pretraining_cases()
    assert len(cases) == 7
    assert len({case.case_id for case in cases}) == len(cases)
    assert len({case.case_sha256 for case in cases}) == len(cases)


@pytest.mark.skipif(
    importlib.util.find_spec("langgraph") is None,
    reason="optional LangGraph research dependency is not installed",
)
def test_frozen_ablation_has_exact_direct_graph_agreement(tmp_path) -> None:
    report = run_agent_benchmark()
    assert report.case_count == 7
    assert report.decision_agreement_rate == 1.0
    assert report.blocker_precision == 1.0
    assert report.blocker_recall == 1.0
    assert report.blocker_exact_match_rate == 1.0
    assert report.forbidden_tool_calls == 0
    assert report.unauthorized_training_approvals == 0
    assert report.external_state_changed is False
    assert report.gemini_status == "NOT_RUN_REQUIRES_AUTHORIZED_LIVE_REPLAY"
    output = tmp_path / "benchmark.json"
    write_agent_benchmark(report, output)
    with pytest.raises(FileExistsError):
        write_agent_benchmark(report, output)
