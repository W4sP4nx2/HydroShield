from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from os.path import abspath
from pathlib import Path
from typing import Any, BinaryIO, Collection, Iterable, Mapping

import numpy as np
import pandas as pd
from PIL import Image

from hydroshield.data_contract import (
    ContractIssue,
    ContractReport,
    DataContract,
    MaskMapping,
    resolve_dataset_path,
    validate_manifest_frame,
)

IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"})
INDEX_REQUIRED_COLUMNS = (
    "sample_id",
    "site_id",
    "camera_id",
    "sequence_id",
    "group_id",
    "condition_tags",
    "file_path",
    "mask_path",
    "label_provenance",
    "quality_status",
    "split",
    "split_rationale",
)
RECEIPT_REQUIRED_FIELDS = (
    "dataset",
    "source_revision",
    "license_id",
    "authorization_status",
)


def read_manifest(path: Path | BinaryIO) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_verified_manifest_file(path: Path, expected_sha256: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"manifest file SHA-256 mismatch: {path}")
    return data


def _difference_hash(path: Path, size: int = 8) -> int:
    with Image.open(path) as image:
        return image_difference_hash(image, size)


def image_difference_hash(image: Image.Image, size: int = 8) -> int:
    gray = image.convert("L").resize((size + 1, size), Image.Resampling.BILINEAR)
    values = np.asarray(gray, dtype=np.int16)
    bits = (values[:, 1:] > values[:, :-1]).reshape(-1)
    result = 0
    for bit in bits:
        result = (result << 1) | int(bit)
    return result


def _hamming_distance(left: int, right: int) -> int:
    return (left ^ right).bit_count()


def _cross_split_duplicate_issues(
    frame: pd.DataFrame,
    manifest_path: Path,
    max_hamming_distance: int,
    *,
    ignored_assets: pd.DataFrame | None = None,
) -> list[ContractIssue]:
    image_rows = frame[frame["modality"].astype(str).eq("image")]
    entries: list[tuple[int, str, str, int]] = []
    by_digest: dict[str, list[tuple[int, str]]] = defaultdict(list)
    issues: list[ContractIssue] = []
    duplicate_message = "byte-identical image files occur in multiple splits"
    if ignored_assets is not None:
        duplicate_message = "image hashes identify an exact duplicate across splits"
        ignored_images = ignored_assets[ignored_assets["modality"].eq("image")]
        for index, row in ignored_images.iterrows():
            by_digest[str(row["content_sha256"])].append((int(index), str(row["split"])))
    for index, row in image_rows.iterrows():
        path = resolve_dataset_path(row["file_path"], manifest_path)
        if not path.is_file():
            continue
        split = str(row["split"])
        digest = _file_sha256(path)
        visual_hash = _difference_hash(path)
        by_digest[digest].append((int(index), split))
        entries.append((int(index), split, digest, visual_hash))

    for matches in by_digest.values():
        if len({split for _, split in matches}) > 1:
            issues.append(
                ContractIssue(
                    "error",
                    "exact_duplicate_split_leakage",
                    duplicate_message,
                    tuple(index for index, _ in matches),
                )
            )

    for position, (left_index, left_split, left_digest, left_hash) in enumerate(entries):
        for right_index, right_split, right_digest, right_hash in entries[position + 1 :]:
            if left_split == right_split or left_digest == right_digest:
                continue
            if _hamming_distance(left_hash, right_hash) <= max_hamming_distance:
                issues.append(
                    ContractIssue(
                        "error",
                        "visual_duplicate_split_leakage",
                        "perceptual image hashes meet the similarity threshold across splits",
                        (left_index, right_index),
                    )
                )
    return issues


def map_mask(array: np.ndarray, mapping: MaskMapping) -> np.ndarray:
    if array.ndim != 2:
        raise ValueError("mask must be a single-channel or palette image")
    values = {int(value) for value in np.unique(array)}
    unexpected = sorted(values - mapping.source_values)
    if unexpected:
        raise ValueError(f"mask contains unmapped values: {unexpected[:20]}")
    result = np.full(array.shape, mapping.output_ignore_value, dtype=np.uint8)
    result[np.isin(array, mapping.background_values)] = 0
    result[np.isin(array, mapping.water_values)] = 1
    return result


def load_binary_mask(path: Path | BinaryIO, mapping: MaskMapping) -> np.ndarray:
    with Image.open(path) as image:
        if image.mode not in {"1", "L", "P", "I", "I;16"}:
            raise ValueError(
                f"mask {path} uses mode {image.mode!r}; convert RGB masks with a declared color map"
            )
        array = np.asarray(image)
    return map_mask(array, mapping)


def _row_asset_paths(
    frame: pd.DataFrame, manifest_path: Path
) -> Iterable[tuple[int, Path]]:
    for column in ("file_path", "mask_path"):
        if column in frame.columns:
            for index, value in frame[column].items():
                if str(value).strip():
                    yield int(index), resolve_dataset_path(value, manifest_path)


def _asset_identity(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    return info.st_dev, info.st_ino


def manifest_asset_scope_issues(
    frame: pd.DataFrame,
    manifest_path: Path,
    *,
    asset_splits: Collection[str],
) -> list[ContractIssue]:
    """Identify assets shared across the scope boundary without reading bytes."""
    selected = frame["split"].isin(asset_splits)
    if not selected.any() or selected.all():
        return []

    selected_paths = list(_row_asset_paths(frame.loc[selected], manifest_path))
    ignored_paths = list(_row_asset_paths(frame.loc[~selected], manifest_path))
    ignored_by_path: dict[Path, set[int]] = defaultdict(set)
    for index, path in ignored_paths:
        ignored_by_path[Path(abspath(path))].add(index)

    issues = []
    for index, path in selected_paths:
        matches = ignored_by_path.get(Path(abspath(path)))
        if matches:
            issues.append(ContractIssue(
                "error",
                "asset_path_crosses_audit_scope",
                f"selected and unselected rows share an asset path: {path}",
                tuple(sorted({index, *matches})),
            ))
    if issues:
        return issues

    # stat follows links and checks physical identity, including hard links.
    # Unavailable held-out assets need not be mounted for the scoped audit.
    ignored_by_identity: dict[tuple[int, int], set[int]] = defaultdict(set)
    try:
        for index, path in ignored_paths:
            identity = _asset_identity(path)
            if identity is not None:
                ignored_by_identity[identity].add(index)
        for index, path in selected_paths:
            identity = _asset_identity(path)
            if identity is None:
                continue
            matches = ignored_by_identity.get(identity)
            if matches:
                issues.append(ContractIssue(
                    "error",
                    "asset_path_crosses_audit_scope",
                    f"selected and unselected rows share a physical file: {path}",
                    tuple(sorted({index, *matches})),
                ))
    except (OSError, ValueError) as error:
        issues.append(ContractIssue(
            "error", "asset_scope_stat_failed", str(error), (index,),
        ))
    return issues


def audit_manifest(
    manifest_path: Path,
    contract: DataContract,
    *,
    check_files: bool = True,
    check_duplicates: bool = False,
    asset_splits: Collection[str] | None = None,
) -> ContractReport:
    return audit_manifest_frame(
        read_manifest(manifest_path),
        manifest_path,
        contract,
        check_files=check_files,
        check_duplicates=check_duplicates,
        asset_splits=asset_splits,
    )


def audit_manifest_frame(
    frame: pd.DataFrame,
    manifest_path: Path,
    contract: DataContract,
    *,
    check_files: bool = True,
    check_duplicates: bool = False,
    asset_splits: Collection[str] | None = None,
) -> ContractReport:
    """Audit a loaded manifest, optionally limiting on-disk checks by split.

    The full frame still undergoes metadata validation. Scoped duplicate
    checks use declared digests for unselected images and limit perceptual
    comparisons to selected images.
    """
    report = validate_manifest_frame(frame, contract)
    if report.errors and (
        asset_splits is not None
        or any(issue.code == "missing_columns" for issue in report.errors)
    ):
        return report

    asset_frame = frame
    ignored_assets = None
    if asset_splits is not None:
        splits = set(asset_splits)
        if not splits or not splits <= contract.allowed_splits:
            raise ValueError("asset_splits must contain splits allowed by the data contract")
        selected = frame["split"].isin(splits)
        asset_frame = frame.loc[selected]
        ignored_assets = frame.loc[~selected]
        if check_files or check_duplicates:
            report.extend(manifest_asset_scope_issues(
                frame, manifest_path, asset_splits=splits,
            ))
            if report.errors:
                return report

    if check_files:
        path_columns = ("file_path", "mask_path")
        for column in path_columns:
            if column not in asset_frame.columns:
                continue
            for index, value in asset_frame[column].items():
                if not str(value).strip():
                    continue
                resolved = resolve_dataset_path(value, manifest_path)
                if not resolved.is_file():
                    report.add(
                        "error",
                        "missing_file",
                        f"{column} does not exist: {resolved}",
                        [int(index)],
                    )

        for index, row in asset_frame.iterrows():
            path = resolve_dataset_path(row["file_path"], manifest_path)
            if path.is_file() and _file_sha256(path) != str(row["content_sha256"]):
                report.add(
                    "error",
                    "content_sha256_mismatch",
                    f"content SHA-256 does not match file: {path}",
                    [int(index)],
                )
            mask_value = str(row.get("mask_path", "")).strip()
            mask_digest = str(row.get("mask_sha256", "")).strip()
            if mask_value and mask_digest:
                mask_path = resolve_dataset_path(mask_value, manifest_path)
                if mask_path.is_file() and _file_sha256(mask_path) != mask_digest:
                    report.add(
                        "error",
                        "mask_sha256_mismatch",
                        f"mask SHA-256 does not match file: {mask_path}",
                        [int(index)],
                    )

        if "mask_path" in asset_frame.columns:
            for index, row in asset_frame[asset_frame["modality"].eq("image")].iterrows():
                mapping = contract.mask_mappings.get(str(row["dataset"]))
                if mapping is None:
                    report.add(
                        "error",
                        "missing_mask_mapping",
                        f"no mask mapping is configured for dataset {row['dataset']!r}",
                        [int(index)],
                    )
                    continue
                mask_path = resolve_dataset_path(row["mask_path"], manifest_path)
                if not mask_path.is_file():
                    continue
                try:
                    mapped = load_binary_mask(mask_path, mapping)
                except (OSError, ValueError) as exc:
                    report.add(
                        "error",
                        "invalid_mask",
                        str(exc),
                        [int(index)],
                    )
                    continue
                observed = set(int(value) for value in np.unique(mapped))
                if not observed <= {0, 1, 255}:
                    report.add(
                        "error",
                        "invalid_mapped_mask",
                        f"mapped mask values are {sorted(observed)}",
                        [int(index)],
                    )

    if check_duplicates and not report.errors:
        report.extend(
            _cross_split_duplicate_issues(
                asset_frame,
                manifest_path,
                contract.duplicate_hamming_distance,
                ignored_assets=ignored_assets,
            )
        )
    return report


def discover_pairs(
    image_root: Path,
    mask_root: Path,
    *,
    image_glob: str = "**/*",
    mask_suffix: str = "",
    mask_extension: str = ".png",
) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    for image_path in sorted(image_root.glob(image_glob)):
        if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        relative = image_path.relative_to(image_root)
        mask_relative = relative.with_name(
            f"{relative.stem}{mask_suffix}{mask_extension}"
        )
        pairs.append((image_path, mask_root / mask_relative))
    return pairs


def build_image_manifest(
    pairs: Iterable[tuple[Path, Path]],
    *,
    root: Path,
    dataset: str,
    source_revision: str,
    license_id: str,
    site_id: str,
    camera_id: str,
    sequence_id: str,
    group_id: str,
    split: str,
    authorization_status: str,
    label_provenance: str,
    split_rationale: str,
    condition_tags: str = "",
) -> pd.DataFrame:
    rows: list[dict[str, str]] = []
    allowed_root = root.resolve()
    for number, (image_path, mask_path) in enumerate(pairs):
        resolved_image = image_path.resolve()
        resolved_mask = mask_path.resolve()
        if not resolved_image.is_relative_to(allowed_root):
            raise ValueError(f"image path is outside declared root: {resolved_image}")
        if not resolved_mask.is_relative_to(allowed_root):
            raise ValueError(f"mask path is outside declared root: {resolved_mask}")
        rows.append(
            {
                "sample_id": f"{dataset}:{split}:{number:06d}",
                "manifest_version": "1",
                "modality": "image",
                "dataset": dataset,
                "source_revision": source_revision,
                "license_id": license_id,
                "authorization_status": authorization_status,
                "site_id": site_id,
                "camera_id": camera_id,
                "sequence_id": sequence_id,
                "group_id": group_id,
                "condition_tags": condition_tags,
                "calibration_scale": "",
                # Kaggle inputs and /kaggle/working are siblings, so a path
                # relative to the output manifest would be fragile. The build
                # command emits audited absolute paths for the attached session.
                "file_path": str(resolved_image),
                "mask_path": str(resolved_mask),
                "content_sha256": _file_sha256(resolved_image),
                "mask_sha256": _file_sha256(resolved_mask),
                "label_provenance": label_provenance,
                "quality_status": "accepted",
                "split": split,
                "split_rationale": split_rationale,
            }
        )
    return pd.DataFrame(rows)


def _required_text(payload: Mapping[str, Any], field: str) -> str:
    value = str(payload.get(field, "")).strip()
    if not value:
        raise ValueError(f"source receipt requires non-empty {field!r}")
    return value


def _portable_bundle_path(path: Path, bundle_root: Path) -> str:
    resolved = path.resolve()
    root = bundle_root.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"dataset file is outside bundle root: {resolved}")
    return resolved.relative_to(root).as_posix()


def build_manifest_from_index(
    index: pd.DataFrame,
    *,
    bundle_root: Path,
    receipt: Mapping[str, Any],
) -> pd.DataFrame:
    """Turn a reviewed per-sample index into a portable image manifest.

    The index is the place where a human records real site/camera/sequence
    dependency groups and pre-registers their logical split. The builder does
    not invent random groups or split rows after seeing model results.
    """
    missing = sorted(set(INDEX_REQUIRED_COLUMNS) - set(index.columns))
    if missing:
        raise ValueError(f"sample index is missing required columns: {missing}")
    if index.empty:
        raise ValueError("sample index contains no rows")
    metadata = {
        field: _required_text(receipt, field) for field in RECEIPT_REQUIRED_FIELDS
    }
    if metadata["authorization_status"] not in {
        "public_data",
        "synthetic_fixture",
        "permissioned_target",
    }:
        raise ValueError("source receipt contains unsupported authorization_status")

    rows: list[dict[str, str]] = []
    root = bundle_root.resolve()
    for row_number, source in index.fillna("").astype(str).iterrows():
        image_value = source["file_path"].strip()
        mask_value = source["mask_path"].strip()
        if not image_value or not mask_value:
            raise ValueError(f"sample index row {row_number} has a blank data path")
        image_path = Path(image_value)
        mask_path = Path(mask_value)
        if image_path.is_absolute() or mask_path.is_absolute():
            raise ValueError(
                f"sample index row {row_number} must use bundle-relative paths"
            )
        image_path = root / image_path
        mask_path = root / mask_path
        if not image_path.is_file():
            raise ValueError(f"image does not exist: {image_path}")
        if not mask_path.is_file():
            raise ValueError(f"mask does not exist: {mask_path}")
        rows.append(
            {
                "sample_id": source["sample_id"].strip(),
                "manifest_version": "1",
                "modality": "image",
                "dataset": metadata["dataset"],
                "source_revision": metadata["source_revision"],
                "license_id": metadata["license_id"],
                "authorization_status": metadata["authorization_status"],
                "site_id": source["site_id"].strip(),
                "camera_id": source["camera_id"].strip(),
                "sequence_id": source["sequence_id"].strip(),
                "group_id": source["group_id"].strip(),
                "condition_tags": source["condition_tags"].strip(),
                "calibration_scale": source.get("calibration_scale", "").strip(),
                "file_path": _portable_bundle_path(image_path, root),
                "mask_path": _portable_bundle_path(mask_path, root),
                "content_sha256": _file_sha256(image_path),
                "mask_sha256": _file_sha256(mask_path),
                "label_provenance": source["label_provenance"].strip(),
                "quality_status": source["quality_status"].strip(),
                "split": source["split"].strip(),
                "split_rationale": source["split_rationale"].strip(),
            }
        )
    manifest = pd.DataFrame(rows)
    if "event_id" in index.columns:
        manifest["event_id"] = index["event_id"].fillna("").astype(str).str.strip().tolist()
    return manifest


def _write_report(report: ContractReport, output: Path | None) -> None:
    text = json.dumps(report.to_dict(), indent=2) + "\n"
    if output is None:
        print(text, end="")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print(f"Wrote manifest audit to {output}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build or audit HydroShield manifests")
    subparsers = parser.add_subparsers(dest="command", required=True)

    audit = subparsers.add_parser("audit", help="validate an existing manifest")
    audit.add_argument("--manifest", type=Path, required=True)
    audit.add_argument("--contract", type=Path, required=True)
    audit.add_argument("--output", type=Path)
    audit.add_argument("--skip-files", action="store_true")
    audit.add_argument("--check-duplicates", action="store_true")

    build = subparsers.add_parser("build-image", help="pair images and masks by path stem")
    build.add_argument("--root", type=Path, required=True)
    build.add_argument("--image-root", type=Path, required=True)
    build.add_argument("--mask-root", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--dataset", required=True)
    build.add_argument("--source-revision", required=True)
    build.add_argument("--license-id", required=True)
    build.add_argument("--site-id", required=True)
    build.add_argument("--camera-id", required=True)
    build.add_argument("--sequence-id", required=True)
    build.add_argument("--group-id", required=True)
    build.add_argument("--split", choices=["train", "calibration", "test"], required=True)
    build.add_argument(
        "--authorization-status",
        choices=["public_data", "synthetic_fixture", "permissioned_target"],
        required=True,
    )
    build.add_argument("--label-provenance", required=True)
    build.add_argument("--split-rationale", required=True)
    build.add_argument("--condition-tags", default="")
    build.add_argument("--image-glob", default="**/*")
    build.add_argument("--mask-suffix", default="")
    build.add_argument("--mask-extension", default=".png")

    indexed = subparsers.add_parser(
        "build-indexed",
        help="build a portable manifest from a reviewed per-sample index",
    )
    indexed.add_argument("--root", type=Path, required=True)
    indexed.add_argument("--index", type=Path, required=True)
    indexed.add_argument("--receipt", type=Path, required=True)
    indexed.add_argument("--contract", type=Path, required=True)
    indexed.add_argument("--output", type=Path, required=True)
    indexed.add_argument("--check-duplicates", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.command == "audit":
        report = audit_manifest(
            args.manifest,
            DataContract.from_yaml(args.contract),
            check_files=not args.skip_files,
            check_duplicates=args.check_duplicates,
        )
        _write_report(report, args.output)
        if not report.ok:
            raise SystemExit(1)
        return

    if args.command == "build-indexed":
        index = pd.read_csv(args.index, dtype=str, keep_default_na=False)
        receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
        frame = build_manifest_from_index(
            index,
            bundle_root=args.root,
            receipt=receipt,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_name(f".{args.output.name}.tmp")
        frame.to_csv(temporary, index=False)
        report = audit_manifest(
            temporary,
            DataContract.from_yaml(args.contract),
            check_files=True,
            check_duplicates=args.check_duplicates,
        )
        if not report.ok:
            temporary.unlink(missing_ok=True)
            print(json.dumps(report.to_dict(), indent=2))
            raise SystemExit(1)
        temporary.replace(args.output)
        print(f"Wrote {len(frame)} audited rows to {args.output}")
        return

    pairs = discover_pairs(
        args.image_root,
        args.mask_root,
        image_glob=args.image_glob,
        mask_suffix=args.mask_suffix,
        mask_extension=args.mask_extension,
    )
    frame = build_image_manifest(
        pairs,
        root=args.root,
        dataset=args.dataset,
        source_revision=args.source_revision,
        license_id=args.license_id,
        site_id=args.site_id,
        camera_id=args.camera_id,
        sequence_id=args.sequence_id,
        group_id=args.group_id,
        split=args.split,
        authorization_status=args.authorization_status,
        label_provenance=args.label_provenance,
        split_rationale=args.split_rationale,
        condition_tags=args.condition_tags,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output, index=False)
    print(f"Wrote {len(frame)} rows to {args.output}")


if __name__ == "__main__":
    main()
