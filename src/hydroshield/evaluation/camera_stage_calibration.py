"""Fit a camera-to-gauge mapping and check it on independent paired events."""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path

from hydroshield.camera_runtime import collect_runtime_identity, device_label
from hydroshield.camera_stage import CameraStagePlan, evaluate_stage_map, fit_stage_map
from hydroshield.evaluation.benchmark_target_camera import read_bound_bytes
from hydroshield.evaluation.camera_stage_inputs import score_stage_pairs
from hydroshield.evaluation.evaluate_target_camera import _write_attempt


def _measure(args: argparse.Namespace) -> Path:
    plan = CameraStagePlan.model_validate_json(
        read_bound_bytes(args.plan, args.approved_plan_sha256, "camera stage study plan")
    )
    runtime = collect_runtime_identity()
    device = device_label()
    args.output.mkdir()
    attempt_path = args.output / "attempt.json"
    attempt = {
        "status": "STARTED",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "plan_sha256": args.approved_plan_sha256,
        "calibration_pairs_sha256": plan.calibration_pairs_sha256,
        "validation_pairs_sha256": plan.validation_pairs_sha256,
    }
    _write_attempt(attempt_path, attempt)
    phase = "calibration"
    try:
        inputs = {
            "plan": plan,
            "data_root": args.data_root,
            "model_path": args.model,
            "vision_calibration_path": args.vision_calibration,
        }
        calibration = score_stage_pairs(
            **inputs, role="calibration", pairs_path=args.calibration_pairs,
            capture_index_path=args.calibration_captures,
        )
        fit = fit_stage_map(calibration, min_calibration_events=plan.limits.min_calibration_events)
        phase = "validation"
        validation = score_stage_pairs(
            **inputs, role="validation", pairs_path=args.validation_pairs,
            capture_index_path=args.validation_captures, disjoint_from=calibration,
        )
        measurement = evaluate_stage_map(fit, validation, limits=plan.limits)
        report = {
            "schema_version": 1,
            "status": measurement.status,
            "plan_sha256": args.approved_plan_sha256,
            "plan": plan.model_dump(mode="json"),
            "method": "event_weighted_linear_stage_on_serving_shoreline_median",
            "measured_device": device,
            "runtime_identity": runtime.model_dump(mode="json"),
            "fit": fit.model_dump(mode="json"),
            "validation": measurement.model_dump(mode="json"),
            "calibration_observations": [row.model_dump(mode="json") for row in calibration],
            "validation_observations": [row.model_dump(mode="json") for row in validation],
        }
        output_path = args.output / "camera_stage_calibration.json"
        with output_path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")
        _write_attempt(attempt_path, {
            **attempt,
            "status": measurement.status,
            "camera_stage_calibration_sha256": sha256(output_path.read_bytes()).hexdigest(),
        })
    except Exception as error:
        _write_attempt(attempt_path, {
            **attempt, "status": "FAILED", "phase": phase, "error_type": type(error).__name__,
        })
        raise
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "plan", "model", "vision-calibration", "calibration-pairs", "calibration-captures",
        "validation-pairs", "validation-captures", "data-root", "output",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--approved-plan-sha256", required=True)
    try:
        print(_measure(parser.parse_args()))
    except (OSError, ValueError, RuntimeError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
