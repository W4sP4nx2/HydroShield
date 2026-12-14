from hashlib import sha256
import json

import numpy as np
import pytest

from hydroshield.evaluation.modd2_waterline_pilot import HEIGHT, STUDY, WIDTH, evaluate, score_columns
from hydroshield.evaluation.waterline_columns import first_water_rows, waterline_counts


def roster():
    groups = [f"fixture-{index}" for index in range(5)]
    selected = {group: {"pair_ids": [f"{group}/{index}" for index in range(12)]} for group in groups}
    ids = [key for entry in selected.values() for key in entry["pair_ids"]]
    return {
        "study_id": STUDY,
        "pilot": {
            "selected_groups": selected,
            "advance_to_broader_offline_camera_evaluation": {
                "required_group_count": 5, "minimum_improved_groups": 4,
                "minimum_mean_relative_error_reduction": 0.1, "minimum_prediction_coverage_each_group": 0.95,
            },
        },
    }, ids


def test_missing_predictions_receive_full_image_penalty():
    inventory, ids = roster()
    truth = np.full((60, WIDTH), 300, dtype=np.int16)
    prediction = truth.copy()
    prediction[:12, :128] = -1
    result = score_columns(inventory, ids, truth, prediction, 0.5)
    first = result["group_scores"]["fixture-0"]
    assert first["candidate_rmse"] == pytest.approx((128 / WIDTH) ** 0.5)
    assert first["coverage"] == (WIDTH - 128) / WIDTH
    assert result["mean_candidate_rmse"] == pytest.approx(first["candidate_rmse"] / 5)
    assert result["improved_groups"] == 4
    assert result["decision"] == "HOLD_ADVANCEMENT"


def test_frozen_roster_rejects_repeated_ids_and_zero_baseline_does_not_advance():
    inventory, ids = roster()
    truth = np.full((60, WIDTH), HEIGHT // 2, dtype=np.int16)
    result = score_columns(inventory, ids, truth, truth, 0.5)
    assert result["relative_rmse_reduction"] is None
    assert result["decision"] == "HOLD_ADVANCEMENT"
    with pytest.raises(ValueError, match="exact frozen"):
        score_columns(inventory, ids[:-1] + ids[:1], truth, truth, 0.5)


def test_reference_exclusions_and_row_bounds():
    truth = first_water_rows(np.array([[0, 255, 0], [0, 255, 1], [1, 255, 1]]))
    assert truth.tolist() == [2, -1, 1]
    assert waterline_counts(truth, np.array([1, 1, -1]), height=3) == pytest.approx((2, 1, 1 + 1 / 9))
    with pytest.raises(ValueError, match="valid row indices"):
        waterline_counts(truth, np.array([1, 1, 3]), height=3)


def test_scoring_requires_bound_authority_and_rejects_modified_columns(tmp_path):
    def write(name, payload):
        path = tmp_path / name
        path.write_text(json.dumps(payload))
        return path

    def digest(path):
        return sha256(path.read_bytes()).hexdigest()

    inventory, ids = roster()
    clean = "a" * 64
    inventory["source_repository_commit"] = "fixture-revision"
    source = write("inventory.json", inventory)
    baseline = write("baseline.json", {
        "study_id": STUDY, "dataset": "mastr1325", "split": "calibration",
        "supported_samples": 12, "onnx_sha256": clean, "bundle_manifest_sha256": clean,
        "row_fraction": 0.5,
    })
    truth = np.full((60, WIDTH), 300, dtype=np.int16)
    columns = tmp_path / "columns.npz"
    np.savez(columns, pair_ids=ids, reference_rows=truth, prediction_rows=truth)
    terms = write("ASSET_TERMS.json", {
        "status": "APPROVED_FOR_OFFLINE_RESEARCH",
        "source_repository_commit": inventory["source_repository_commit"],
    })
    overlap = write("CAPTURE_OVERLAP_AUDIT.json", {
        "status": "CLEARED", "mastr_manifest_sha256": clean, "checked_pair_ids": ids,
    })
    reference = write("REFERENCE_COLUMNS.json", {
        "columns_sha256": digest(columns), "asset_hashes_by_pair": {
            key: {"image_sha256": clean, "annotation_sha256": clean} for key in ids
        },
    })
    admission = {
        "status": "APPROVED_FOR_OFFLINE_RESEARCH", "schema_version": 1, "reviewer": None,
        "inventory_sha256": digest(source), "baseline_sha256": digest(baseline),
        "onnx_sha256": clean, "files": {path.name: digest(path) for path in (terms, overlap, reference, columns)},
    }
    name = "MODD2_ADMISSION.v1.json"
    write(name, admission)
    with pytest.raises(ValueError, match="admission is required"):
        evaluate(tmp_path, source, baseline)
    write(name, {**admission, "reviewer": "test fixture only"})
    assert evaluate(tmp_path, source, baseline)["decision"] == "ADVANCE_TO_BROADER_OFFLINE_CAMERA_EVALUATION"
    np.savez(columns, pair_ids=ids, reference_rows=truth, prediction_rows=truth + 1)
    with pytest.raises(ValueError, match="input bytes differ"):
        evaluate(tmp_path, source, baseline)
