"""Combine the pinned research study with a compact, independently bound rise report."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from hydroshield.public_indicator_advisory import review_focus
from hydroshield.public_indicator_receipt import MAX_BYTES, read_public_indicators


RISE_SHA256 = "cd131adbce74d0a2d2e973c25b2d70433dc65175b9b53294f87916ecff996e51"


def _summary(report: dict, digest: str = RISE_SHA256) -> dict:
    summary = {key: report[key] for key in (
        "status", "deployment_authorized", "first_utc", "last_utc", "approved",
        "observed_crossings", "policy", "target", "cutoff_fnu", "frozen_sha256",
    )}
    summary["report_sha256"] = digest
    summary["station_id"] = report["test_source"]["series"]["monitoring_location_id"]
    summary["forecasts"] = {}
    for horizon, result in report["forecasts"].items():
        forecast = {key: result[key] for key in (
            "trained_at_utc", "eligible_crossings", "eligible_origins", "eligible_days",
            "example", "paired_crossing_differences", "meets_additional_trial_criteria",
        )}
        forecast["methods"] = {}
        for name, metrics in result["methods"].items():
            selected = {key: metrics[key] for key in (
                "trigger", "ap", "detected", "reviews", "false", "unknown", "missed",
            )}
            matched = metrics["equal_budget"]
            selected["equal_budget"] = {key: matched[key] for key in ("reviews", "detected", "unknown")}
            forecast["methods"][name] = selected
        summary["forecasts"][horizon] = forecast
    return summary


def packet(study: Path, rise: Path) -> bytes:
    evidence = read_public_indicators(study)
    if evidence["schema_version"] != 2:
        raise ValueError("Require the frozen version 2 packet as the parent study")
    raw = rise.read_bytes()
    if sha256(raw).hexdigest() != RISE_SHA256:
        raise ValueError("Expected the pinned USGS rise evaluation")
    del evidence["evidence_sha256"], evidence["advisory"]
    evidence.update(schema_version=3, rise_study=_summary(json.loads(raw)))
    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = sha256(canonical.encode()).hexdigest()
    result = {
        **evidence, "evidence_sha256": digest,
        "advisory": {
            **review_focus(None, digest, study=True), "mode": "LOCAL_DEFAULT", "network_called": False,
        },
    }
    payload = (json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if len(payload) > MAX_BYTES:
        raise ValueError("Study packet exceeds the read-only service limit")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("outputs/HydroShield-public-study.json"))
    parser.add_argument("--rise", type=Path, default=Path("outputs/HydroShield-rise-study.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    content = packet(args.parent, args.rise)
    with args.output.open("xb") as output:
        output.write(content)
    print(sha256(content).hexdigest())


if __name__ == "__main__":
    main()
