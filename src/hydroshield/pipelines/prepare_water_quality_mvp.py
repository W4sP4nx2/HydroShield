from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

from hydroshield.water_quality import (
    FEATURE_COLUMNS,
    TARGET_COLUMN,
    canonicalize_potability_frame,
    evaluate_exploratory_baselines,
    profile_table,
)

DATASET_DECISIONS = (
    {
        "dataset": "Kaggle Water Potability",
        "decision": "exploratory baseline only",
        "model_track": "drinking-water risk screening",
        "reason": "Has a binary proxy target but lacks site, time, units, methods, and group identities.",
    },
    {
        "dataset": "NASA Clear Lake WQ",
        "decision": "catalog; ingest pinned official release later",
        "model_track": "environmental representation and shift evaluation",
        "reason": "Useful multi-year lake monitoring; not a potable/non-potable label.",
    },
    {
        "dataset": "NASA Great Lakes WQ",
        "decision": "catalog; ingest pinned official release later",
        "model_track": "geographic holdout candidate",
        "reason": "Environmental measurements can test transfer but do not establish potability.",
    },
    {
        "dataset": "NASA coastal ancillary",
        "decision": "exclude pending license and value review",
        "model_track": "geospatial context only",
        "reason": "Ancillary grids and EEZ buffers are not drinking-water observations.",
    },
    {
        "dataset": "Kaggle Water and Air Quality",
        "decision": "exclude from drinking-water model",
        "model_track": "contextual EDA only",
        "reason": "Contains city indices and WHO particulate data rather than laboratory water samples.",
    },
    {
        "dataset": "OT-ICS CyberSecReason",
        "decision": "exclude from water and operator-formatter models",
        "model_track": "separate security research",
        "reason": "Exploit-heavy security Q&A has no water target and changes formatter behavior risk.",
    },
    {
        "dataset": "Brisbane monitoring",
        "decision": "audit before use",
        "model_track": "auxiliary time-series candidate",
        "reason": "Needs pinned provenance, units, station groups, and target mapping.",
    },
    {
        "dataset": "BATADAL",
        "decision": "separate track",
        "model_track": "defensive telemetry anomaly detection",
        "reason": "Industrial telemetry is not a drinking-water potability target.",
    },
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _csv_audit(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"status": "missing", "path": str(path)}
    frame = pd.read_csv(path)
    return {
        "status": "available",
        "path": str(path),
        "sha256": _sha256(path),
        **profile_table(frame),
    }


def _archive_audit(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"status": "missing", "path": str(path)}
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if not name.endswith("/")]
    return {
        "status": "available_unverified",
        "path": str(path),
        "sha256": _sha256(path),
        "member_count": len(members),
        "sample_members": members[:20],
    }


def _feature_summary(frame: pd.DataFrame) -> pd.DataFrame:
    summary = frame.loc[:, FEATURE_COLUMNS].describe(percentiles=[0.05, 0.5, 0.95]).T
    summary["missing_count"] = frame.loc[:, FEATURE_COLUMNS].isna().sum()
    summary["missing_percent"] = summary["missing_count"] / len(frame) * 100.0
    return summary.reset_index(names="feature")


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _relative_artifacts(root: Path, paths: list[Path]) -> list[dict[str, Any]]:
    return [
        {
            "path": str(path.relative_to(root)),
            "bytes": path.stat().st_size,
            "sha256": _sha256(path),
        }
        for path in paths
    ]


def prepare(root: Path) -> dict[str, Any]:
    raw = root / "data" / "raw"
    processed = root / "data" / "processed" / "water_quality"
    reports = root / "data" / "reports" / "water_quality"
    processed.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)

    source_path = raw / "kaggle" / "water_potability" / "water_potability.csv"
    if not source_path.exists():
        raise FileNotFoundError(f"required source is missing: {source_path}")
    source = pd.read_csv(source_path)
    prepared = canonicalize_potability_frame(source)
    metrics = evaluate_exploratory_baselines(prepared)

    model_table_path = processed / "potability_model_table.csv"
    metrics_path = reports / "baseline_metrics.csv"
    summary_path = reports / "feature_summary.csv"
    missingness_path = reports / "missingness.csv"
    decisions_path = reports / "dataset_decisions.csv"
    prepared.to_csv(model_table_path, index=False)
    metrics.to_csv(metrics_path, index=False)
    _feature_summary(prepared).to_csv(summary_path, index=False)
    pd.DataFrame(
        {
            "feature": FEATURE_COLUMNS,
            "missing_count": [
                int(prepared[column].isna().sum()) for column in FEATURE_COLUMNS
            ],
            "missing_percent": [
                float(prepared[column].isna().mean() * 100.0)
                for column in FEATURE_COLUMNS
            ],
        }
    ).to_csv(missingness_path, index=False)
    pd.DataFrame(DATASET_DECISIONS).to_csv(decisions_path, index=False)

    audits = {
        "water_potability": _csv_audit(source_path),
        "water_and_air_cities": _csv_audit(
            raw / "kaggle" / "water_and_air_quality" / "Cities1.csv"
        ),
        "water_and_air_who_pm": _csv_audit(
            raw / "kaggle" / "water_and_air_quality" / "WHO_PM.csv"
        ),
        "ot_ics_train": _csv_audit(
            raw / "kaggle" / "ot_ics_cybersecreason" / "main_train.csv"
        ),
        "ot_ics_test": _csv_audit(
            raw / "kaggle" / "ot_ics_cybersecreason" / "main_test.csv"
        ),
        "brisbane": _csv_audit(
            raw
            / "brisbane"
            / "datasets"
            / "downshift"
            / "water-quality-monitoring-dataset"
            / "versions"
            / "1"
            / "brisbane_water_quality.csv"
        ),
        "clear_lake_local_archive": _archive_audit(
            raw / "clear_lake" / "clear_lake_repo.zip"
        ),
    }
    audit_path = reports / "dataset_audit.json"
    _write_json(audit_path, audits)

    readiness = {
        "mission": "human-reviewed drinking-water risk screening",
        "status": "exploratory_baseline_ready_not_release_ready",
        "rows": len(prepared),
        "positive_rows": int(prepared[TARGET_COLUMN].sum()),
        "positive_prevalence": float(prepared[TARGET_COLUMN].mean()),
        "exploratory_folds": int(prepared["exploratory_fold"].nunique()),
        "blocking_gaps": [
            "sample timestamps are absent",
            "site/facility and group identifiers are absent",
            "measurement units and laboratory methods are not recorded in the file",
            "the target's adjudication and regulatory basis are not recorded",
            "there is no geographic or facility holdout",
        ],
        "accelerator_decision": (
            "Use CPU baselines; TPU/GPU fine-tuning is not justified for this "
            "3,276-row table."
        ),
        "metric_warning": (
            "All scores are row-stratified exploratory estimates, not deployment "
            "or geographic-transfer evidence."
        ),
    }
    readiness_path = reports / "readiness.json"
    _write_json(readiness_path, readiness)

    artifacts = [
        model_table_path,
        metrics_path,
        summary_path,
        missingness_path,
        decisions_path,
        audit_path,
        readiness_path,
    ]
    manifest_path = reports / "artifact_manifest.json"
    _write_json(
        manifest_path,
        {
            "source": {
                "path": str(source_path.relative_to(root)),
                "sha256": _sha256(source_path),
            },
            "artifacts": _relative_artifacts(root, artifacts),
        },
    )
    return {"readiness": readiness, "metrics": metrics.to_dict(orient="records")}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare the HydroShield water-quality MVP table and audit"
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    result = prepare(args.root.resolve())
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
