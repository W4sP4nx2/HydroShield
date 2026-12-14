import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from hydroshield.vision_data_gap import (
    VisionDataGapReceipt,
    audit_vision_data_gaps,
    verify_vision_data_gap_receipt,
)


def _write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    metrics = tmp_path / "vision_eda_samples.csv"
    pd.DataFrame(
        [
            {
                "sample_id": "train-dry",
                "split": "train",
                "group_id": "group-a",
                "water_fraction": 0.0,
                "condition_tags": "glare;rain",
            },
            {
                "sample_id": "train-water",
                "split": "train",
                "group_id": "group-a",
                "water_fraction": 0.5,
                "condition_tags": "shadow",
            },
            {
                "sample_id": "calibration",
                "split": "calibration",
                "group_id": "group-b",
                "water_fraction": 0.4,
                "condition_tags": "night",
            },
            {
                "sample_id": "test",
                "split": "test",
                "group_id": "group-c",
                "water_fraction": 0.6,
                "condition_tags": "",
            },
        ]
    ).to_csv(metrics, index=False)
    eda = tmp_path / "VISION_EDA.json"
    eda.write_text(
        json.dumps(
            {
                "sample_count": 4,
                "split_counts": {"train": 2, "calibration": 1, "test": 1},
                "learnability_data_gate_passed": True,
            }
        ),
        encoding="utf-8",
    )
    duplicate = tmp_path / "DUPLICATE_REVIEW_SUMMARY.json"
    duplicate.write_text(
        json.dumps(
            {
                "review_status": "pending",
                "group_count": 1,
                "sample_count": 2,
            }
        ),
        encoding="utf-8",
    )
    return eda, metrics, duplicate


def test_vision_data_gap_audit_is_typed_and_fail_closed(tmp_path: Path) -> None:
    eda, metrics, duplicate = _write_inputs(tmp_path)
    receipt = audit_vision_data_gaps(
        eda_report_path=eda,
        sample_metrics_path=metrics,
        duplicate_review_summary_path=duplicate,
        generated_at_utc=datetime(2026, 12, 3, tzinfo=timezone.utc),
    )

    assert receipt.sample_count == 4
    assert receipt.negative_example_count == 1
    assert receipt.low_water_example_count == 1
    assert receipt.group_coverage.repeated_group_count == 1
    assert receipt.condition_coverage.tagged_sample_count == 3
    assert receipt.duplicate_review.human_acceptance_complete is False
    assert receipt.overfit_data_gate_status == "HOLD"
    assert receipt.training_permitted is False
    assert "PENDING_DUPLICATE_HUMAN_REVIEW" in receipt.blockers
    assert "NO_GENUINE_DRY_OR_NO_WATER_EXAMPLES" not in receipt.blockers
    assert len(receipt.receipt_sha256) == 64
    assert verify_vision_data_gap_receipt(receipt) is True

    tampered = receipt.model_copy(update={"negative_example_count": 99})
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_vision_data_gap_receipt(tampered)


def test_vision_data_gap_audit_rejects_mismatched_eda_count(tmp_path: Path) -> None:
    eda, metrics, duplicate = _write_inputs(tmp_path)
    payload = json.loads(eda.read_text(encoding="utf-8"))
    payload["sample_count"] = 99
    eda.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="differs from metrics rows"):
        audit_vision_data_gaps(
            eda_report_path=eda,
            sample_metrics_path=metrics,
            duplicate_review_summary_path=duplicate,
        )


def test_receipt_binds_every_input_hash(tmp_path: Path) -> None:
    eda, metrics, duplicate = _write_inputs(tmp_path)
    receipt = audit_vision_data_gaps(
        eda_report_path=eda,
        sample_metrics_path=metrics,
        duplicate_review_summary_path=duplicate,
    )

    assert receipt.eda_report.sha256 == hashlib.sha256(eda.read_bytes()).hexdigest()
    assert receipt.sample_metrics.sha256 == hashlib.sha256(metrics.read_bytes()).hexdigest()
    assert receipt.duplicate_review_summary.sha256 == hashlib.sha256(
        duplicate.read_bytes()
    ).hexdigest()
