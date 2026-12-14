"""Verify a MaSTr1325 manifest and census exact image overlap across roles."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
from PIL import Image, __version__ as pillow_version

from hydroshield.data_contract import resolve_dataset_path
from hydroshield.evaluation.camera_fingerprints import native_rgb_sha256, serving_rgb_sha256
from hydroshield.manifest import read_manifest, read_verified_manifest_file


SPLITS = frozenset({"train", "calibration", "test"})
REQUIRED_COLUMNS = frozenset({
    "sample_id", "dataset", "modality", "split", "file_path", "mask_path",
    "content_sha256", "mask_sha256",
})


def _verified_member(manifest: Path, relative: str, digest: str) -> bytes:
    path = resolve_dataset_path(relative, manifest).resolve()
    if not path.is_relative_to(manifest.parent):
        raise ValueError("manifest member escapes the MaSTr bundle")
    return read_verified_manifest_file(path, digest)


def audit_mastr_fingerprints(manifest: Path, expected_manifest_sha256: str) -> dict:
    manifest = manifest.resolve()
    rows = read_manifest(BytesIO(read_verified_manifest_file(manifest, expected_manifest_sha256)))
    if (
        rows.empty or not REQUIRED_COLUMNS <= set(rows.columns)
        or rows["sample_id"].eq("").any() or rows["sample_id"].duplicated().any()
        or not rows["dataset"].eq("mastr1325").all() or not rows["modality"].eq("image").all()
        or set(rows["split"]) != SPLITS
    ):
        raise ValueError("expected unique MaSTr1325 image rows in train, calibration and test")
    kinds = ("file_sha256", "native_rgb_sha256", "serving_rgb_sha256")
    by_digest = {name: defaultdict(list) for name in kinds}
    decoder_differences = 0
    for row in rows.sort_values("sample_id").itertuples(index=False):
        image_bytes = _verified_member(manifest, row.file_path, row.content_sha256)
        _verified_member(manifest, row.mask_path, row.mask_sha256)
        with Image.open(BytesIO(image_bytes)) as image:
            native = native_rgb_sha256(image.convert("RGB"))
        serving = serving_rgb_sha256(image_bytes)
        decoder_differences += native != serving
        identity = {"sample_id": row.sample_id, "split": row.split}
        for name, digest in zip(kinds, (row.content_sha256, native, serving), strict=True):
            by_digest[name][digest].append(identity)

    overlaps = {}
    for name, members in by_digest.items():
        repeats = [group for group in members.values() if len(group) > 1]
        cross_role = [group for group in repeats if len({row["split"] for row in group}) > 1]
        overlaps[name] = {
            "unique_count": len(members),
            "repeat_group_count": len(repeats),
            "cross_role_group_count": len(cross_role),
            "cross_role_samples": cross_role,
        }
    return {
        "schema_version": 1,
        "evidence_class": "mastr1325_manifest_content_census",
        "manifest_sha256": expected_manifest_sha256,
        "verified_image_and_mask_pairs": len(rows),
        "split_counts": dict(sorted(Counter(rows["split"]).items())),
        "fingerprints": overlaps,
        "native_and_serving_rgb_differ": decoder_differences,
        "decoder_versions": {"pillow": pillow_version, "opencv": cv2.__version__},
        "training_permitted": False,
        "claim_scope": (
            "Exact RGB and file identity within the named manifest. "
            "Duplicate review and other field and near-duplicate checks are separate."
        ),
    }


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--expected-manifest-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if os.path.lexists(args.output):
            raise FileExistsError(f"receipt already exists: {args.output}")
        result = audit_mastr_fingerprints(args.manifest, args.expected_manifest_sha256)
        with NamedTemporaryFile(dir=args.output.parent, mode="w", encoding="utf-8") as staging:
            json.dump(result, staging, indent=2)
            staging.write("\n")
            staging.flush()
            os.link(staging.name, args.output)
    except (OSError, ValueError) as error:
        parser.exit(2, f"MaSTr fingerprint audit stopped. {error}\n")
    print(f"Saved exact fingerprint census to {args.output}")


if __name__ == "__main__":
    main()
