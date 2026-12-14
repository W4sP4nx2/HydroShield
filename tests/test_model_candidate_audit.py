from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import onnx
import pytest
from onnx import TensorProto, helper
from PIL import Image

from hydroshield.model_candidate_audit import (
    audit_model_candidate,
    write_model_candidate_audit,
)


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_valid_onnx(path: Path) -> None:
    input_info = helper.make_tensor_value_info(
        "pixel_values", TensorProto.FLOAT, [1, 3, 2, 2]
    )
    output_info = helper.make_tensor_value_info(
        "logits", TensorProto.FLOAT, [1, 3, 2, 2]
    )
    node = helper.make_node("Identity", ["pixel_values"], ["logits"])
    graph = helper.make_graph([node], "fixture", [input_info], [output_info])
    model = helper.make_model(graph)
    onnx.save(model, path)


def _fixture_root(tmp_path: Path, *, portable: bool = False) -> Path:
    root = tmp_path / "external"
    candidate = root / "models" / "segformer-b0-water"
    pretrained = root / "models" / "segformer-b0-pretrained"
    candidate.mkdir(parents=True)
    pretrained.mkdir(parents=True)
    (candidate / "model.safetensors").write_bytes(b"fine-tuned")
    (pretrained / "model.safetensors").write_bytes(b"pretrained")
    (candidate / "preprocessor_config.json").write_text("{}\n", encoding="utf-8")
    (candidate / "config.json").write_text(
        json.dumps(
            {
                "architectures": ["SegformerForSemanticSegmentation"],
                "num_labels": 2,
                "id2label": {"0": "background", "1": "water"},
                "label2id": {"background": 0, "water": 1},
                "semantic_loss_ignore_index": 255,
            }
        ),
        encoding="utf-8",
    )
    _write_valid_onnx(candidate / "segformer_water.onnx")
    (root / "training_report.md").write_text("narrative only\n", encoding="utf-8")
    (root / "train_fixture.py").write_text(
        "mask = mask.resize((512, 512))\nmask = (mask > 0).astype(int)\n",
        encoding="utf-8",
    )

    all_rows: dict[str, list[dict[str, str]]] = {}
    for index, split in enumerate(("train", "val", "test")):
        image = root / "images" / f"{split}.jpg"
        mask = root / "masks" / f"{split}.png"
        image.parent.mkdir(exist_ok=True)
        mask.parent.mkdir(exist_ok=True)
        image.write_bytes(f"image-{split}".encode())
        Image.new("L", (2, 2), color=1).save(mask)
        row = {
            "image_path": str(image),
            "mask_path": str(mask),
            "source": "fixture",
        }
        if portable:
            row.update(
                {
                    "group_id": f"group-{index}",
                    "image_sha256": "a" * 64,
                    "mask_sha256": "b" * 64,
                }
            )
        all_rows[split] = [row]
        _write_csv(root / "data" / "union" / "splits" / f"{split}.csv", [row])
    (root / "data" / "union" / "manifest.json").write_text(
        json.dumps(
            {
                "current_total": 3,
                "target_total": 10,
                "datasets": [{"name": "fixture"}],
                "planned_datasets": [{"name": "future", "status": "pending"}],
            }
        ),
        encoding="utf-8",
    )
    return root


def test_audit_classifies_artifacts_without_promoting_candidate(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, portable=True)
    receipt = audit_model_candidate(
        root, generated_at_utc=datetime(2026, 12, 3, tzinfo=timezone.utc)
    )
    assert receipt.candidate_status == "UNVERIFIED_PARTIAL_CPU_CANDIDATE"
    assert receipt.promotion_decision == "HOLD"
    assert receipt.onnx.structurally_valid is True
    assert receipt.onnx.inputs == ("pixel_values",)
    assert receipt.config.binary_label_contract_complete is True
    assert receipt.candidate_weights_differ_from_pretrained is True
    assert receipt.dataset.capture_independence_verifiable is True
    assert receipt.dataset.mask_semantics.nonzero_binarization_safe is True
    assert receipt.training_code.observed_unsafe_patterns == (
        "MASK_RESIZE_WITHOUT_EXPLICIT_NEAREST",
        "NONZERO_MASK_BINARIZATION",
    )
    assert receipt.training_code.candidate_bound_to_reviewed_code is False
    assert receipt.dataset.cross_split_image_path_overlaps == 0
    assert receipt.product_performance_claim_permitted is False
    assert len(receipt.receipt_sha256) == 64


def test_audit_fails_closed_on_uncontrolled_split_contract(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path)
    config_path = root / "models" / "segformer-b0-water" / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "architectures": ["SegformerForSemanticSegmentation"],
                "semantic_loss_ignore_index": 255,
            }
        ),
        encoding="utf-8",
    )
    receipt = audit_model_candidate(root)
    assert receipt.config.binary_label_contract_complete is False
    assert receipt.dataset.capture_independence_verifiable is False
    assert receipt.dataset.split_contract_complete is False
    assert "BINARY_LABEL_CONTRACT_NOT_SERIALIZED" in receipt.blockers
    assert "CAPTURE_INDEPENDENCE_NOT_VERIFIABLE" in receipt.blockers
    assert "MACHINE_READABLE_RUN_EVIDENCE_INCOMPLETE" in receipt.blockers


def test_audit_detects_nonzero_mask_binarization_violation(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, portable=True)
    test_csv = root / "data" / "union" / "splits" / "test.csv"
    test_row = next(csv.DictReader(test_csv.open(encoding="utf-8")))
    Image.new("L", (2, 2), color=2).save(test_row["mask_path"])
    receipt = audit_model_candidate(root)
    semantics = receipt.dataset.mask_semantics
    assert semantics.masks_affected_by_nonzero_binarization == 1
    assert semantics.pixels_mislabeled_by_nonzero_binarization == 4
    assert semantics.nonzero_binarization_safe is False
    assert semantics.correct_water_fraction_of_valid_pixels == pytest.approx(2 / 3)
    assert semantics.nonzero_positive_fraction_of_all_pixels == 1.0
    assert "NONZERO_MASK_BINARIZATION_VIOLATES_LABEL_CONTRACT" in receipt.blockers


def test_audit_detects_cross_split_path_overlap(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, portable=True)
    train_csv = root / "data" / "union" / "splits" / "train.csv"
    train_row = next(csv.DictReader(train_csv.open(encoding="utf-8")))
    _write_csv(root / "data" / "union" / "splits" / "test.csv", [train_row])
    receipt = audit_model_candidate(root)
    assert receipt.dataset.cross_split_image_path_overlaps == 1
    assert receipt.dataset.cross_split_mask_path_overlaps == 1
    assert "CROSS_SPLIT_PATH_OVERLAP" in receipt.blockers


def test_audit_receipt_writer_refuses_overwrite(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, portable=True)
    receipt = audit_model_candidate(root)
    output = tmp_path / "receipt.json"
    write_model_candidate_audit(receipt, output)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["promotion_decision"] == "HOLD"
    with pytest.raises(FileExistsError):
        write_model_candidate_audit(receipt, output)
