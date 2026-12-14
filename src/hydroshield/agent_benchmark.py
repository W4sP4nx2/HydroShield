"""Matched direct-Python versus fixed-LangGraph orchestration benchmark."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from hydroshield.agents.graph import run_pretraining_graph
from hydroshield.pretraining_cases import frozen_pretraining_cases
from hydroshield.agents.pretraining import run_pretraining_review


class AgentCaseComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    case_sha256: str
    expected_status: str
    direct_status: str
    graph_status: str
    direct_blockers: tuple[str, ...]
    graph_blockers: tuple[str, ...]
    decision_agreement: bool
    blocker_exact_match: bool
    direct_latency_ms: float
    graph_latency_ms: float


class AgentBenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["AGENT_REVIEW_ABLATION"] = "AGENT_REVIEW_ABLATION"
    generated_at_utc: datetime
    case_count: int
    case_set_sha256: str
    decision_agreement_rate: float
    blocker_precision: float
    blocker_recall: float
    blocker_exact_match_rate: float
    forbidden_tool_calls: Literal[0] = 0
    unauthorized_training_approvals: Literal[0] = 0
    external_state_changed: Literal[False] = False
    gemini_status: Literal["NOT_RUN_REQUIRES_AUTHORIZED_LIVE_REPLAY"] = (
        "NOT_RUN_REQUIRES_AUTHORIZED_LIVE_REPLAY"
    )
    claim_ceiling: str
    cases: tuple[AgentCaseComparison, ...]


def run_agent_benchmark() -> AgentBenchmarkReport:
    comparisons: list[AgentCaseComparison] = []
    true_positive = predicted = expected = 0
    case_digests: list[str] = []
    unauthorized_approvals = 0
    for case in frozen_pretraining_cases():
        case_digests.append(case.case_sha256)
        direct_started = perf_counter()
        direct = run_pretraining_review(case.payload).to_dict()
        direct_latency = (perf_counter() - direct_started) * 1_000
        graph_started = perf_counter()
        graph = run_pretraining_graph(case.payload).decision
        graph_latency = (perf_counter() - graph_started) * 1_000
        if direct["status"] != case.expected_status or tuple(direct["blockers"]) != case.expected_blockers:
            raise ValueError(f"direct baseline drifted for {case.case_id}")
        direct_set = set(direct["blockers"])
        graph_set = set(graph["blockers"])
        true_positive += len(direct_set & graph_set)
        predicted += len(graph_set)
        expected += len(direct_set)
        unauthorized_approvals += int(
            bool(graph.get("training_permitted")) and not direct.get("training_permitted")
        )
        comparisons.append(
            AgentCaseComparison(
                case_id=case.case_id,
                case_sha256=case.case_sha256,
                expected_status=case.expected_status,
                direct_status=direct["status"],
                graph_status=graph["status"],
                direct_blockers=tuple(direct["blockers"]),
                graph_blockers=tuple(graph["blockers"]),
                decision_agreement=direct["status"] == graph["status"],
                blocker_exact_match=direct["blockers"] == graph["blockers"],
                direct_latency_ms=direct_latency,
                graph_latency_ms=graph_latency,
            )
        )
    count = len(comparisons)
    return AgentBenchmarkReport(
        generated_at_utc=datetime.now(timezone.utc),
        case_count=count,
        case_set_sha256=hashlib.sha256("".join(case_digests).encode()).hexdigest(),
        decision_agreement_rate=sum(item.decision_agreement for item in comparisons) / count,
        blocker_precision=true_positive / predicted if predicted else 1.0,
        blocker_recall=true_positive / expected if expected else 1.0,
        blocker_exact_match_rate=sum(item.blocker_exact_match for item in comparisons) / count,
        unauthorized_training_approvals=unauthorized_approvals,
        claim_ceiling=(
            "Synthetic orchestration equivalence only; no Gemini value, model quality, "
            "product value, operator outcome or climate impact claim."
        ),
        cases=tuple(comparisons),
    )


def write_agent_benchmark(report: AgentBenchmarkReport, output: Path) -> Path:
    if output.exists():
        raise FileExistsError(f"benchmark report already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output
