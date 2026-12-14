"""Rehearse local pre-training review with one synthetic IoT evidence packet."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from hydroshield.pretraining_replay import SyntheticReplayInput, replay_synthetic_input
from hydroshield.research_runs import ResearchRunRegistry, build_research_run_receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    args = parser.parse_args()
    with args.input.open("rb") as stream:
        payload = stream.read(1024 * 1024 + 1)
    if len(payload) > 1024 * 1024:
        parser.error("the synthetic packet exceeds 1 MiB")
    started = datetime.now(UTC)
    try:
        result = replay_synthetic_input(SyntheticReplayInput.model_validate_json(payload))
    except ValueError as error:
        parser.error(str(error))

    receipt = build_research_run_receipt(
        engine="matched_direct_vs_fixed_langgraph",
        candidate_revision=result.candidate_revision,
        evidence_manifest_sha256=result.evidence_manifest_sha256,
        decision=result.model_dump(mode="json"),
        started_at_utc=started,
    )
    path = ResearchRunRegistry(args.registry).write(receipt)
    print(json.dumps({"receipt": str(path), **result.model_dump(mode="json")}, sort_keys=True))
    return 0 if result.status == "FIXTURE_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
