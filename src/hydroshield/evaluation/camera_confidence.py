"""Fit and measure camera confidence on separately approved event rosters."""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path

from hydroshield.camera_confidence import (
    ConfidenceFitReceipt,
    ConfidencePlan,
    evaluate_event_threshold,
    fit_event_threshold,
)
from hydroshield.camera_runtime import collect_runtime_identity, device_label
from hydroshield.evaluation.camera_confidence_inputs import score_roster
from hydroshield.evaluation.evaluate_target_camera import _read_verified, _write_attempt


def _write_report(path: Path, payload: dict) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, allow_nan=False)
        stream.write("\n")


def _measure(args: argparse.Namespace) -> Path:
    plan = ConfidencePlan.model_validate_json(
        _read_verified(args.plan, args.approved_plan_sha256, "confidence study plan"),
    )
    runtime = collect_runtime_identity()
    device = device_label()
    scored_inputs = {
        "plan": plan,
        "capture_index_path": args.capture_index,
        "roster_path": args.roster,
        "development_inventory_path": args.development_inventory,
        "data_root": args.data_root,
        "model_path": args.model,
        "vision_calibration_path": args.vision_calibration,
    }
    scope = {
        "schema_version": 1,
        "evidence_class": plan.evidence_class,
        "plan_sha256": args.approved_plan_sha256,
        "model_sha256": plan.model_sha256,
        "score_method": "mean_top_pixel_decile",
        "method": "event_max_split_conformal",
        "measured_device": device,
    }
    if args.phase == "fit":
        args.output.mkdir()
        frames = score_roster(role="calibration", **scored_inputs)
        threshold = fit_event_threshold(frames, plan.alpha)
        receipt = ConfidenceFitReceipt(
            **scope, runtime_identity=runtime, status=threshold.status, threshold=threshold, frames=frames,
        )
        path = args.output / "confidence_fit.json"
        _write_report(path, receipt.model_dump(mode="json"))
        return path

    fit_path = args.fit.resolve(strict=True)
    candidate = ConfidenceFitReceipt.model_validate_json(
        _read_verified(fit_path, args.approved_fit_sha256, "confidence fit receipt"),
    )
    threshold = fit_event_threshold(candidate.frames, plan.alpha)
    if (
        candidate.plan_sha256 != args.approved_plan_sha256
        or candidate.model_sha256 != plan.model_sha256
        or candidate.evidence_class != plan.evidence_class
        or candidate.threshold != threshold
        or candidate.status != threshold.status
        or candidate.runtime_identity != runtime
        or candidate.measured_device != device
    ):
        raise ValueError("confidence fit differs from the approved plan, scores, or measured runtime")
    if threshold.status != "FITTED":
        raise ValueError(f"confidence evaluation remains sealed: {threshold.status}")

    claim_directory = Path(plan.evaluation_claim_directory)
    if (
        not claim_directory.is_absolute()
        or claim_directory.resolve(strict=True) != claim_directory
        or not claim_directory.is_dir()
    ):
        raise ValueError("evaluation claim directory must be an existing canonical absolute path")

    args.output.mkdir()
    attempt_path = args.output / "attempt.json"
    attempt = {
        "status": "STARTED",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "plan_sha256": args.approved_plan_sha256,
        "evaluation_roster_sha256": plan.evaluation_roster_sha256,
        "fit_sha256": args.approved_fit_sha256,
    }
    _write_attempt(attempt_path, attempt)
    try:
        # Reserve the approved roster even if the fit was copied elsewhere.
        _write_report(claim_directory / f"{plan.evaluation_roster_sha256}.json", attempt)
        frames = score_roster(role="evaluation", disjoint_from=candidate.frames, **scored_inputs)
        path = args.output / "confidence_evaluation.json"
        _write_report(path, {
            **scope,
            "status": "MEASURED",
            "runtime_identity": runtime.model_dump(mode="json"),
            "fit_sha256": args.approved_fit_sha256,
            "evaluation_roster_sha256": plan.evaluation_roster_sha256,
            "threshold": threshold.model_dump(mode="json"),
            "metrics": evaluate_event_threshold(frames, threshold.qhat),
            "frames": [row.model_dump(mode="json") for row in frames],
        })
        _write_attempt(attempt_path, {
            **attempt,
            "status": "MEASURED",
            "confidence_evaluation_sha256": sha256(path.read_bytes()).hexdigest(),
        })
    except Exception as error:
        _write_attempt(attempt_path, {**attempt, "status": "FAILED", "error_type": type(error).__name__})
        raise
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="phase", required=True)
    for phase in ("fit", "evaluate"):
        command = subcommands.add_parser(phase)
        for name in ("plan", "roster", "capture-index", "development-inventory", "data-root", "model",
                     "vision-calibration", "output"):
            command.add_argument(f"--{name}", type=Path, required=True)
        command.add_argument("--approved-plan-sha256", required=True)
        if phase == "evaluate":
            command.add_argument("--fit", type=Path, required=True)
            command.add_argument("--approved-fit-sha256", required=True)
    args = parser.parse_args()
    try:
        print(_measure(args))
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
