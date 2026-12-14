import json
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

from hydroshield.pipelines.build_mastr_duplicate_review import build_review_pack


def test_review_pack_preserves_pending_human_decision(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    audit = tmp_path / "audit"
    images = bundle / "images"
    masks = bundle / "masks"
    images.mkdir(parents=True)
    masks.mkdir(parents=True)
    audit.mkdir()

    inventory_rows = []
    for sample_id in ("0001", "0002"):
        image = np.zeros((384, 512, 3), dtype=np.uint8)
        image[:, :, 0] = int(sample_id)
        mask = np.ones((384, 512), dtype=np.uint8)
        Image.fromarray(image, "RGB").save(images / f"{sample_id}.jpg")
        Image.fromarray(mask, "L").save(masks / f"{sample_id}m.png")
        inventory_rows.append(
            {
                "sample_id": sample_id,
                "file_path": f"images/{sample_id}.jpg",
                "mask_path": f"masks/{sample_id}m.png",
                "dhash64": "0000000000000000",
            }
        )
    pd.DataFrame(inventory_rows).to_csv(audit / "sample_inventory.csv", index=False)
    (audit / "DATA_READINESS.json").write_text(
        json.dumps(
            {
                "dataset": "mastr1325",
                "identical_dhash_image_groups": [["0001", "0002"]],
            }
        )
    )

    summary = build_review_pack(
        bundle_root=bundle,
        audit_root=audit,
        output_root=tmp_path / "review",
    )

    assert summary["group_count"] == 1
    assert summary["sample_count"] == 2
    assert summary["review_status"] == "pending"
    review = pd.read_csv(
        tmp_path / "review" / "DUPLICATE_REVIEW.csv",
        dtype=str,
        keep_default_na=False,
    )
    assert set(review["review_status"]) == {"pending"}
    assert set(review["reviewer"]) == {""}
    assert (tmp_path / "review/contact_sheets/dhash-001.png").is_file()
