"""Run a matched direct or fixed-LangGraph pre-training review."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from hydroshield.agents.graph import run_pretraining_graph
from hydroshield.agents.pretraining import run_pretraining_review
from hydroshield.research_runs import ResearchRunRegistry, build_research_run_receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument(
        "--engine",
        choices=("direct_typed_python", "fixed_langgraph_without_model"),
        required=True,
    )
    parser.add_argument(
        "--registry", type=Path, default=Path("artifacts/reports/research-runs")
    )
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    started = datetime.now(timezone.utc)
    if args.engine == "direct_typed_python":
        decision = run_pretraining_review(payload).to_dict()
    else:
        decision = run_pretraining_graph(payload).decision
    receipt = build_research_run_receipt(
        engine=args.engine,
        candidate_revision=str(payload.get("candidate_revision", "unknown")),
        evidence_manifest_sha256=str(
            payload.get("source_control", {}).get("evidence_manifest_sha256", "0" * 64)
        ),
        decision=decision,
        started_at_utc=started,
    )
    target = ResearchRunRegistry(args.registry).write(receipt)
    print(json.dumps({"run_id": receipt.run_id, "path": str(target)}, sort_keys=True))
