import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from hydroshield.pipelines.build_vision_eda import build_vision_eda


def _write_contract(path: Path) -> None:
    path.write_text(
        """version: 1
manifest:
  required_columns: [sample_id, manifest_version, modality, dataset, source_revision, license_id, authorization_status, site_id, group_id, condition_tags, file_path, content_sha256, label_provenance, quality_status, split, split_rationale]
  allowed_modalities: [image]
  allowed_splits: [train, calibration, test, excluded]
mask_mappings:
  binary:
    background_values: [0]
    water_values: [1]
    ignore_values: [255]
    output_ignore_value: 255
duplicate_detection:
  max_dhash_distance: 0
""",
        encoding="utf-8",
    )


def test_build_vision_eda_writes_split_metrics_and_overlays(tmp_path: Path) -> None:
    rows = []
    for index, split in enumerate(("train", "calibration", "test"), start=1):
        image_path = tmp_path / f"image-{index}.png"
        mask_path = tmp_path / f"mask-{index}.png"
        image = np.zeros((16, 24, 3), dtype=np.uint8)
        image[:, :, 1] = np.arange(24, dtype=np.uint8) * 10
        mask = np.zeros((16, 24), dtype=np.uint8)
        mask[8:, :] = 1
        Image.fromarray(image, "RGB").save(image_path)
        Image.fromarray(mask, "L").save(mask_path)
        rows.append(
            {
                "sample_id": f"sample-{index}",
                "manifest_version": "1",
                "modality": "image",
                "dataset": "binary",
                "source_revision": "fixture-v1",
                "license_id": "test-only",
                "authorization_status": "public_data",
                "site_id": "fixture-site",
                "camera_id": "fixture-camera",
                "sequence_id": f"sequence-{index}",
                "group_id": f"group-{index}",
                "condition_tags": "glare" if index == 1 else "",
                "file_path": image_path.name,
                "content_sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                "mask_path": mask_path.name,
                "mask_sha256": hashlib.sha256(mask_path.read_bytes()).hexdigest(),
                "label_provenance": "fixture",
                "quality_status": "accepted",
                "split": split,
                "split_rationale": "fixture_groups",
            }
        )
    manifest = tmp_path / "manifest.csv"
    pd.DataFrame(rows).to_csv(manifest, index=False)
    contract = tmp_path / "contract.yaml"
    _write_contract(contract)

    report = build_vision_eda(
        manifest_path=manifest,
        contract_path=contract,
        output_root=tmp_path / "eda",
        overlays_per_split=1,
        image_size=32,
    )

    assert report["learnability_data_gate_passed"] is True
    assert report["generalization_data_gate_passed"] is False
    assert report["split_counts"] == {"calibration": 1, "test": 1, "train": 1}
    assert report["condition_tags"]["tagged_samples"] == 1
    assert len(report["overlays"]) == 3
    assert (tmp_path / "eda/VISION_EDA.json").is_file()
    assert (tmp_path / "eda/vision_eda_samples.csv").is_file()
    for overlay in report["overlays"]:
        assert (tmp_path / "eda" / overlay["path"]).is_file()
