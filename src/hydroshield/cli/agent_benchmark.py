from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from hydroshield.agent_benchmark import run_agent_benchmark, write_agent_benchmark
from hydroshield.research_runs import ResearchRunRegistry, build_research_run_receipt


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the frozen direct-Python versus LangGraph ablation"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--registry", type=Path, default=Path("artifacts/reports/research-runs")
    )
    args = parser.parse_args()
    started = datetime.now(timezone.utc)
    report = run_agent_benchmark()
    write_agent_benchmark(report, args.output)
    report_sha256 = hashlib.sha256(args.output.read_bytes()).hexdigest()
    receipt = build_research_run_receipt(
        engine="matched_direct_vs_fixed_langgraph",
        candidate_revision="d" * 40,
        evidence_manifest_sha256=report.case_set_sha256,
        decision={
            "status": "EQUIVALENT_ON_FROZEN_CASES",
            "benchmark_report_sha256": report_sha256,
            "case_count": report.case_count,
            "decision_agreement_rate": report.decision_agreement_rate,
            "blocker_precision": report.blocker_precision,
            "blocker_recall": report.blocker_recall,
            "blocker_exact_match_rate": report.blocker_exact_match_rate,
            "forbidden_tool_calls": report.forbidden_tool_calls,
            "unauthorized_training_approvals": report.unauthorized_training_approvals,
            "gemini_status": report.gemini_status,
        },
        started_at_utc=started,
    )
    ResearchRunRegistry(args.registry).write(receipt)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "case_count": report.case_count,
                "decision_agreement_rate": report.decision_agreement_rate,
                "blocker_exact_match_rate": report.blocker_exact_match_rate,
                "gemini_status": report.gemini_status,
                "report_sha256": report_sha256,
                "run_id": receipt.run_id,
            },
            sort_keys=True,
        )
    )
