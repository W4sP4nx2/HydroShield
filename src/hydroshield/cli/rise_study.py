"""Train and freeze, or replay the USGS study from a separately identified snapshot."""

from __future__ import annotations

import argparse
from pathlib import Path

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.evaluation.rise_replay import origins, replay
from hydroshield.evaluation.usgs_buoy_transfer import ANNUAL_DIGESTS, year_source
from hydroshield.pipelines.train_rise_lora import freeze, predictions, read_frozen


FROZEN_SHA256 = "16283fb8f268b17000f3415e53ec57681d346aff25b26c41170ae68279292f16"


def _simulate(data: dict, frozen: dict, run: Path) -> dict:
    cutoff = frozen["cutoff_fnu"]
    queue = origins(data, cutoff)
    if not queue:
        raise ValueError("No eligible origins in the test data")
    responses = {}
    for horizon, model in frozen["models"].items():
        scores, parity = predictions(run, model, queue, int(horizon))
        result = replay(data, cutoff, int(horizon), queue, scores, model["triggers"])
        responses[horizon] = {
            "trained_at_utc": model["training_completed_at_utc"],
            "onnx_sha256": model["onnx"]["sha256"], "parity": parity,
            "partitions": model["partitions"], **result,
        }
    return responses


def evaluate(data_root: Path, run: Path, digest: str) -> dict:
    frozen = read_frozen(run, digest)
    if [source["manifest_sha256"] for source in frozen["sources"]] != [
        ANNUAL_DIGESTS[2023], ANNUAL_DIGESTS[2024],
    ]:
        raise ValueError("The training archive differs from the study plan")
    data, revised, source = year_source(data_root, 2025)
    if source["series"] != frozen["sources"][0]["series"]:
        raise ValueError("Unexpected test station or sensor")
    results = _simulate(data, frozen, run)
    sensitivity = (
        {"excluding_revisions": _simulate({t: v for t, v in data.items() if t not in revised}, frozen, run)}
        if revised else {"excluding_revisions": "IDENTICAL_NO_REVISIONS"}
    )
    return {
        "schema_version": 1, "frozen_sha256": digest, "protocol_sha256": frozen["protocol_sha256"],
        "status": "RESEARCH_ONLY", "deployment_authorized": False,
        "decision": "REQUEST_INDEPENDENT_REVIEW",
        "training_sources": frozen["sources"], "test_source": source,
        "first_utc": source["first_utc"], "last_utc": source["last_utc"], "approved": source["approved"],
        "cutoff_fnu": frozen["cutoff_fnu"], "target": frozen["target"], "policy": frozen["policy"],
        "observed_crossings": results["30"]["observed_crossings"], "forecasts": results,
        "sensitivity": sensitivity,
        "equal_budget": "Retrospective top 5% of eligible origins, earlier timestamps first at tied scores.",
        "uncertainty": "Paired changes in detected crossings, 2000 samples of 7-day UTC blocks of 2025, seed 42.",
        "limits": [
            "One estuary, partial year, correlated readings. No site-transfer or operator outcome measured.",
            "Archived measurement times are used as if immediately available. Actual receipt times are unknown.",
            "A missed rise is a sensor transition. A false selection is a simulated review with no rise in time.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--freeze", action="store_true", help="Fit only on 2023 and 2024 in a new directory")
    modes.add_argument("--output", type=Path, help="Score 2025 and create a new research report")
    parser.add_argument("--expected-sha256", help="Explicit frozen.json digest for a separately saved run")
    args = parser.parse_args()
    if args.freeze:
        if args.expected_sha256 is not None:
            parser.error("Use the expected digest only during evaluation")
        print(freeze(args.data_root, args.run))
    else:
        report = evaluate(args.data_root, args.run, args.expected_sha256 or FROZEN_SHA256)
        write_receipt(args.output, report)
        print(args.output)


if __name__ == "__main__":
    main()
