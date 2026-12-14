"""Build a human-review pack for MaSTr1325 perceptual-hash collisions.

The pack is evidence for a reviewer. It never assigns capture groups, deletes
samples, or converts a structural audit into a training-ready manifest.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

MASK_COLORS = {
    0: (255, 145, 0),
    1: (0, 180, 210),
    2: (80, 120, 255),
    4: (220, 40, 180),
}
REVIEW_COLUMNS = (
    "group_id",
    "sample_id",
    "file_path",
    "mask_path",
    "dhash64",
    "review_status",
    "reviewer",
    "reviewed_at_utc",
    "notes",
)


def _overlay(image_path: Path, mask_path: Path, size: tuple[int, int]) -> Image.Image:
    with Image.open(image_path) as image_handle:
        image = image_handle.convert("RGB").resize(size, Image.Resampling.BILINEAR)
    with Image.open(mask_path) as mask_handle:
        mask = np.asarray(
            mask_handle.convert("L").resize(size, Image.Resampling.NEAREST)
        )
    color = np.zeros((*mask.shape, 3), dtype=np.uint8)
    for value, rgb in MASK_COLORS.items():
        color[mask == value] = rgb
    blended = np.asarray(image, dtype=np.float32) * 0.65 + color * 0.35
    return Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), "RGB")


def _tile(
    *,
    sample_id: str,
    image_path: Path,
    mask_path: Path,
    image_size: tuple[int, int] = (256, 192),
) -> Image.Image:
    label_height = 28
    width, height = image_size
    with Image.open(image_path) as image_handle:
        image = image_handle.convert("RGB").resize(
            image_size, Image.Resampling.BILINEAR
        )
    overlay = _overlay(image_path, mask_path, image_size)
    tile = Image.new("RGB", (width * 2, height + label_height), "white")
    tile.paste(image, (0, label_height))
    tile.paste(overlay, (width, label_height))
    draw = ImageDraw.Draw(tile)
    draw.text((8, 7), f"{sample_id} | RGB", fill="black", font=ImageFont.load_default())
    draw.text(
        (width + 8, 7),
        "mask overlay",
        fill="black",
        font=ImageFont.load_default(),
    )
    return tile


def _write_contact_sheet(
    *,
    rows: pd.DataFrame,
    bundle_root: Path,
    output_path: Path,
    columns: int = 2,
) -> None:
    tiles = [
        _tile(
            sample_id=str(row.sample_id),
            image_path=bundle_root / str(row.file_path),
            mask_path=bundle_root / str(row.mask_path),
        )
        for row in rows.itertuples(index=False)
    ]
    tile_width, tile_height = tiles[0].size
    row_count = math.ceil(len(tiles) / columns)
    sheet = Image.new("RGB", (tile_width * columns, tile_height * row_count), "white")
    for index, tile in enumerate(tiles):
        sheet.paste(tile, ((index % columns) * tile_width, (index // columns) * tile_height))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, optimize=True)


def build_review_pack(
    *,
    bundle_root: Path,
    audit_root: Path,
    output_root: Path,
) -> dict[str, Any]:
    readiness = json.loads((audit_root / "DATA_READINESS.json").read_text())
    inventory = pd.read_csv(
        audit_root / "sample_inventory.csv", dtype=str, keep_default_na=False
    )
    groups = readiness.get("identical_dhash_image_groups", [])
    inventory_by_id = inventory.set_index("sample_id", drop=False)
    review_rows: list[dict[str, str]] = []
    sheets: list[str] = []

    for group_index, sample_ids in enumerate(groups, start=1):
        group_id = f"dhash-{group_index:03d}"
        missing = sorted(set(sample_ids) - set(inventory_by_id.index))
        if missing:
            raise ValueError(f"audit group references missing samples: {missing}")
        group_rows = inventory_by_id.loc[sample_ids].reset_index(drop=True)
        if group_rows["dhash64"].nunique() != 1:
            raise ValueError(f"{group_id} does not share one dHash")
        for row in group_rows.itertuples(index=False):
            review_rows.append(
                {
                    "group_id": group_id,
                    "sample_id": str(row.sample_id),
                    "file_path": str(row.file_path),
                    "mask_path": str(row.mask_path),
                    "dhash64": str(row.dhash64),
                    "review_status": "pending",
                    "reviewer": "",
                    "reviewed_at_utc": "",
                    "notes": "",
                }
            )
        sheet_name = f"contact_sheets/{group_id}.png"
        _write_contact_sheet(
            rows=group_rows,
            bundle_root=bundle_root,
            output_path=output_root / sheet_name,
        )
        sheets.append(sheet_name)

    output_root.mkdir(parents=True, exist_ok=True)
    review_path = output_root / "DUPLICATE_REVIEW.csv"
    pd.DataFrame(review_rows, columns=REVIEW_COLUMNS).to_csv(review_path, index=False)
    summary = {
        "dataset": readiness.get("dataset"),
        "review_status": "pending" if groups else "not_required",
        "group_count": len(groups),
        "sample_count": len(review_rows),
        "instructions": (
            "Review every contact sheet. Mark each row confirmed_distinct, "
            "near_duplicate, or exact_duplicate. Do not infer capture groups from this pack."
        ),
        "review_csv": review_path.name,
        "contact_sheets": sheets,
    }
    (output_root / "DUPLICATE_REVIEW_SUMMARY.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--audit-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    summary = build_review_pack(
        bundle_root=args.bundle_root,
        audit_root=args.audit_root,
        output_root=args.output_root,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
