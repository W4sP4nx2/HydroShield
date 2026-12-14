"""Research-only fixture. Public samples keep their original site and date outside the replay clock."""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import StringIO
from math import isfinite
from pathlib import Path
from statistics import median

from backend.app.rag.chunking import chunk_approved_text
from backend.app.release import ReleaseRuntime
from backend.app.schemas import CaseEvaluateRequest
from hydroshield.case_engine import evaluate_case, scope_is_approved
from hydroshield.evaluation.usgs_buoy_transfer import SERIES, STEP
from hydroshield.release_bundle import ReleaseValidation
from hydroshield.telemetry import RobustRule

SCOPE = dict(
    jurisdiction="demo-only", basin_id="unrelated-samples", station_id="replay"
)
FIXTURE = "offline-replay-v1"
CSV_SHA = "fca63e00b8814748419b93dad3a4a83defbf2016b29d0eaaeb08fa83a6375a75"
CLOCK = datetime(2026, 12, 1, 12, tzinfo=UTC)
PROCEDURES = {
    "CHECK": "For a turbidity flag, check the original sensor times, units and calibration record. Keep unrelated images separate.",
    "CLOUD": "For low satellite coverage, mark the scene incomplete and request another observation.",
    "CAMERA": "For a camera example, compare the mask with the original frame before interpreting a boundary.",
    "EXPIRED": "Archived turbidity procedure. This obsolete text must never be retrieved.",
    "OTHER": "Turbidity procedure for another basin. This text must never be retrieved.",
}


def observations(data: Path) -> tuple[dict, dict, RobustRule]:
    raw = (data / "data/raw/usgs-07380260-2023/2023-Q2.csv").read_bytes()
    if sha256(raw).hexdigest() != CSV_SHA:
        raise ValueError("USGS development file differs")
    readings = {}
    for row in csv.DictReader(StringIO(raw.decode("utf-8-sig"))):
        t, value = datetime.fromisoformat(row["time"]), float(row["value"])
        if (
            any(row[key] != expected for key, expected in SERIES.items())
            or row["qualifier"]
            or not isfinite(value)
            or value < 0
            or t in readings
            or t.utcoffset() != timedelta(0)
            or t.minute not in (0, 30)
            or t.second
        ):
            raise ValueError("Invalid USGS sample")
        readings[t] = dict(
            time=t.isoformat(), value=value, last_modified=row["last_modified"]
        )
    start = datetime(2023, 5, 10, tzinfo=UTC)
    base = [readings[start + i * STEP]["value"] for i in range(7 * 48)]
    center = median(base)
    mad = median(abs(v - center) for v in base)
    rule = RobustRule(
        **SCOPE,
        rule_id="demo-turbidity",
        source_kind="iot",
        measurement="turbidity",
        unit="FNU",
        baseline_median=center,
        baseline_mad=mad,
        robust_z_threshold=4,
        required_observations=3,
        minimum_breaches=2,
    )
    rule.validate()
    samples = {}
    for t in sorted(readings):
        if (
            t < start + timedelta(days=7) + 2 * STEP
            or t - STEP not in readings
            or t - 2 * STEP not in readings
        ):
            continue
        window = [readings[t - i * STEP] for i in (2, 1, 0)]
        z = [(r["value"] - center) / (1.4826 * mad) for r in window]
        if sum(x >= 4 for x in z) >= 2:
            samples.setdefault("trigger", window)
        if all(abs(x) < 4 for x in z):
            samples.setdefault("normal", window)
        if len(samples) == 2:
            break
    if len(samples) != 2:
        raise ValueError("Both sample branches are required")
    return (
        dict(
            source=SERIES["monitoring_location_id"],
            parameter="63680",
            unit="FNU",
            csv_sha256=CSV_SHA,
            baseline_from=start.isoformat(),
            baseline_count=len(base),
            median=center,
            mad=mad,
            robust_z_threshold=4,
            required_breaches=2,
        ),
        samples,
        rule,
    )


def build_release(store, rule):
    policies = []
    for key, text in PROCEDURES.items():
        basin = "excluded" if key == "OTHER" else SCOPE["basin_id"]
        start = CLOCK - timedelta(days=60)
        stop = CLOCK + timedelta(days=-1 if key == "EXPIRED" else 30)
        (chunk,) = chunk_approved_text(key, "v1", text)
        uri = f"fixture://{key}/v1"
        policies.append(
            dict(
                policy_id=key,
                revision="v1",
                content_sha256=chunk.sha256,
                source_uri=uri,
                approved_by=FIXTURE,
                allowed_actions=[],
                basin_id=basin,
                jurisdiction=SCOPE["jurisdiction"],
                effective_from_utc=start.isoformat(),
                effective_to_utc=stop.isoformat(),
            )
        )
        store.upsert_sop(
            key,
            chunk.text,
            basin,
            SCOPE["jurisdiction"],
            "v1",
            start,
            stop,
            uri,
            FIXTURE,
            chunk.sha256,
            [],
            point_external_id=chunk.chunk_id,
            chunk_index=chunk.index,
            chunk_sha256=chunk.sha256,
        )
    # Ephemeral test fixture following lake_erie_rag_pilot, never installed in a service.
    return ReleaseRuntime(
        validation=ReleaseValidation(
            ready=True,
            release_id=FIXTURE,
            blockers=(),
            bundle={
                "feature_flags": {"rag": True, "vision": False},
                "approved_scopes": [
                    {
                        "basin_id": SCOPE["basin_id"],
                        "jurisdiction": SCOPE["jurisdiction"],
                        "station_ids": [SCOPE["station_id"]],
                    }
                ],
            },
        ),
        bundle_path=Path("in-memory-research-fixture"),
        policies=tuple(policies),
        rules=(rule,),
    )


def assemble(branch, samples, optical, release):
    camera, sat = optical["camera"], optical["satellite"]
    common = dict(**SCOPE, source_revision=FIXTURE, quality_status="valid")
    sensor = [
        dict(
            **common,
            record_id=f"{branch}-sensor-{i + 1}",
            source_kind="iot",
            observed_at_utc=CLOCK - (2 - i) * STEP,
            measurement_name="turbidity",
            value=r["value"],
            unit="FNU",
            calibration_revision="unavailable-in-public-data",
            sensor_id=SERIES["monitoring_location_id"],
        )
        for i, r in enumerate(samples)
    ]
    context = [
        dict(
            **common,
            source_kind="climate",
            record_id="s2-coverage",
            observed_at_utc=CLOCK,
            provider="Copernicus",
            variable="usable_rgb_fraction",
            value=sat["coverage"],
            unit="fraction",
            dataset_revision=sat["scene"],
            event_status="INDETERMINATE",
            decision_basis="Unrelated scene. Coverage only. No event inference.",
        ),
        dict(
            **common,
            source_kind="camera",
            record_id="camera-frame",
            observed_at_utc=CLOCK,
            camera_id=camera["group"],
            frame_sha256=camera["frame_sha256"],
            model_revision=optical["model"]["revision"],
            mask_artifact_sha256=camera["mask_sha256"],
            decision_status="NEEDS_HUMAN_REVIEW",
        ),
    ]
    request = CaseEvaluateRequest(
        **SCOPE,
        case_id=f"{FIXTURE}-{branch}",
        case_time_utc=CLOCK,
        window_minutes=60,
        records=sensor + context,
    )
    if not release.ready or not scope_is_approved(release.approved_scopes, **SCOPE):
        raise ValueError("Replay outside fixture scope")
    payload = request.model_dump(mode="json")
    case = evaluate_case(**payload, rules=release.rules, policies=release.policies)
    if case["validation_errors"] or sorted(case["evidence_record_ids"]) != [
        "camera",
        "climate",
        "iot",
    ]:
        raise ValueError("Incomplete replay inputs")
    return dict(case=case, replay_input=payload, source_observations=samples)
