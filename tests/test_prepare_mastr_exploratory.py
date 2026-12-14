import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from hydroshield.pipelines.prepare_mastr_exploratory import (
    EVIDENCE_TIER,
    SPLIT_RATIONALE,
    build_exploratory_bundle,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_builder_keeps_dhash_groups_together_and_caps_claim(tmp_path: Path) -> None:
    bundle = tmp_path / "source"
    audit = tmp_path / "audit"
    output = tmp_path / "output"
    (bundle / "images").mkdir(parents=True)
    (bundle / "masks").mkdir(parents=True)
    audit.mkdir()
    rows = []
    for index in range(8):
        sample_id = f"{index:04d}"
        image_path = bundle / "images" / f"{sample_id}.jpg"
        mask_path = bundle / "masks" / f"{sample_id}m.png"
        image_seed = 0 if index == 1 else index
        image = np.random.default_rng(image_seed).integers(
            0, 256, size=(384, 512, 3), dtype=np.uint8
        )
        mask = np.zeros((384, 512), dtype=np.uint8)
        mask[192:, :] = 1
        Image.fromarray(image, "RGB").save(image_path)
        Image.fromarray(mask, "L").save(mask_path)
        rows.append(
            {
                "sample_id": sample_id,
                "file_path": f"images/{sample_id}.jpg",
                "mask_path": f"masks/{sample_id}m.png",
                "content_sha256": _sha256(image_path),
                "mask_sha256": _sha256(mask_path),
                "quality_status": "accepted",
            }
        )
    pd.DataFrame(rows).to_csv(audit / "sample_inventory.csv", index=False)
    (audit / "SOURCE_RECEIPT.json").write_text(
        json.dumps(
            {
                "source_revision": "fixture-v1",
                "license_id": "CC-BY-4.0",
                "authorization_status": "public_data",
            }
        )
    )
    (audit / "DATA_READINESS.json").write_text(
        json.dumps(
            {
                "structural_audit_passed": True,
                "generalization_training_ready": False,
                "identical_dhash_image_groups": [["0000", "0001"]],
                "blockers": ["capture_groups_missing"],
            }
        )
    )

    scope = build_exploratory_bundle(
        bundle_root=bundle,
        audit_root=audit,
        output_root=output,
        contract_path=Path(__file__).parents[1] / "configs/data_contract.yaml",
    )

    manifest = pd.read_csv(output / "manifest.csv", dtype=str, keep_default_na=False)
    grouped = manifest.set_index("sample_id")
    assert grouped.loc["0000", "split"] == grouped.loc["0001", "split"]
    assert set(manifest["split"]) == {"train", "calibration", "test"}
    assert set(manifest["split_rationale"]) == {SPLIT_RATIONALE}
    assert scope["evidence_tier"] == EVIDENCE_TIER
    assert scope["generalization_claim_allowed"] is False
    assert json.loads((output / "manifest_audit.json").read_text())["ok"] is True
