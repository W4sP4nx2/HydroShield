from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

import pandas as pd
import yaml


DEFAULT_REQUIRED_COLUMNS = (
    "sample_id",
    "manifest_version",
    "modality",
    "dataset",
    "source_revision",
    "license_id",
    "authorization_status",
    "site_id",
    "group_id",
    "condition_tags",
    "file_path",
    "content_sha256",
    "label_provenance",
    "quality_status",
    "split",
    "split_rationale",
)
IMAGE_REQUIRED_COLUMNS = ("camera_id", "sequence_id", "mask_path", "mask_sha256")
ALLOWED_MODALITIES = frozenset({"image", "tabular"})
ALLOWED_SPLITS = frozenset({"train", "calibration", "test", "excluded"})
ALLOWED_AUTHORIZATION_STATUSES = frozenset(
    {"public_data", "synthetic_fixture", "permissioned_target"}
)
ALLOWED_QUALITY_STATUSES = frozenset({"accepted", "quarantined"})
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class MaskMapping:
    water_values: tuple[int, ...]
    background_values: tuple[int, ...]
    ignore_values: tuple[int, ...] = ()
    output_ignore_value: int = 255

    def __post_init__(self) -> None:
        groups = [
            set(self.water_values),
            set(self.background_values),
            set(self.ignore_values),
        ]
        if not groups[0] or not groups[1]:
            raise ValueError("mask mapping requires water and background values")
        if any(groups[left] & groups[right] for left, right in ((0, 1), (0, 2), (1, 2))):
            raise ValueError("mask mapping value groups must not overlap")
        if self.output_ignore_value in {0, 1}:
            raise ValueError("output ignore value must differ from binary labels 0 and 1")

    @property
    def source_values(self) -> frozenset[int]:
        return frozenset(
            (*self.water_values, *self.background_values, *self.ignore_values)
        )


@dataclass(frozen=True)
class DataContract:
    version: int
    required_columns: tuple[str, ...] = DEFAULT_REQUIRED_COLUMNS
    allowed_modalities: frozenset[str] = ALLOWED_MODALITIES
    allowed_splits: frozenset[str] = ALLOWED_SPLITS
    mask_mappings: Mapping[str, MaskMapping] = field(default_factory=dict)
    duplicate_hamming_distance: int = 0

    def __post_init__(self) -> None:
        structural = {
            "sample_id",
            "manifest_version",
            "modality",
            "dataset",
            "source_revision",
            "license_id",
            "authorization_status",
            "site_id",
            "group_id",
            "file_path",
            "content_sha256",
            "label_provenance",
            "quality_status",
            "split",
            "split_rationale",
        }
        missing = structural - set(self.required_columns)
        if missing:
            raise ValueError(
                f"data contract omits structural columns: {sorted(missing)}"
            )
        if not self.allowed_modalities or not self.allowed_splits:
            raise ValueError("allowed modalities and splits must not be empty")
        if self.duplicate_hamming_distance < 0:
            raise ValueError("duplicate hamming distance must be non-negative")

    @classmethod
    def from_yaml(cls, path: Path) -> "DataContract":
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        manifest = payload.get("manifest", {})
        mappings: dict[str, MaskMapping] = {}
        for name, values in payload.get("mask_mappings", {}).items():
            mappings[str(name)] = MaskMapping(
                water_values=tuple(int(value) for value in values["water_values"]),
                background_values=tuple(
                    int(value) for value in values["background_values"]
                ),
                ignore_values=tuple(
                    int(value) for value in values.get("ignore_values", [])
                ),
                output_ignore_value=int(values.get("output_ignore_value", 255)),
            )
        return cls(
            version=int(payload.get("version", 1)),
            required_columns=tuple(
                manifest.get("required_columns", DEFAULT_REQUIRED_COLUMNS)
            ),
            allowed_modalities=frozenset(
                str(value) for value in manifest.get("allowed_modalities", ALLOWED_MODALITIES)
            ),
            allowed_splits=frozenset(
                str(value) for value in manifest.get("allowed_splits", ALLOWED_SPLITS)
            ),
            mask_mappings=mappings,
            duplicate_hamming_distance=int(
                payload.get("duplicate_detection", {}).get("max_dhash_distance", 0)
            ),
        )


@dataclass(frozen=True)
class ContractIssue:
    severity: str
    code: str
    message: str
    rows: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "rows": list(self.rows),
        }


@dataclass
class ContractReport:
    issues: list[ContractIssue] = field(default_factory=list)
    checked_rows: int = 0

    @property
    def errors(self) -> list[ContractIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def warnings(self) -> list[ContractIssue]:
        return [issue for issue in self.issues if issue.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(
        self,
        severity: str,
        code: str,
        message: str,
        rows: Iterable[int] = (),
    ) -> None:
        self.issues.append(
            ContractIssue(severity, code, message, tuple(int(row) for row in rows))
        )

    def extend(self, issues: Iterable[ContractIssue]) -> None:
        self.issues.extend(issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checked_rows": self.checked_rows,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [issue.to_dict() for issue in self.issues],
        }


def _blank_rows(frame: pd.DataFrame, column: str) -> list[int]:
    values = frame[column]
    missing = values.isna() | values.astype(str).str.strip().eq("")
    return frame.index[missing].astype(int).tolist()


def _check_target_capture_splits(frame: pd.DataFrame, report: ContractReport) -> None:
    target = frame.loc[
        frame["modality"].eq("image")
        & frame["authorization_status"].eq("permissioned_target")
        & frame["split"].isin(("train", "calibration", "test"))
    ]
    if target.empty:
        return
    dependencies = (
        (("site_id", "camera_id", "sequence_id"), "target_capture_split_leakage"),
        (("site_id", "event_id"), "target_event_split_leakage"),
    )
    for columns, code in dependencies:
        if not set(columns) <= set(target.columns):
            continue
        keys = (
            target[list(columns)]
            .fillna("")
            .astype(str)
            .apply(lambda column: column.str.strip())
        )
        known = keys.assign(split=target["split"]).loc[keys.ne("").all(axis=1)]
        split_counts = known.groupby(list(columns))["split"].transform("nunique")
        leaking = split_counts.index[split_counts.gt(1)]
        if len(leaking):
            report.add(
                "error",
                code,
                f"permissioned target rows sharing {', '.join(columns)} occur in multiple model splits",
                leaking,
            )


def validate_manifest_frame(
    frame: pd.DataFrame,
    contract: DataContract,
) -> ContractReport:
    """Validate the manifest schema without touching dataset files."""
    report = ContractReport(checked_rows=len(frame))
    if frame.empty:
        report.add("error", "empty_manifest", "manifest contains no rows")
        return report

    missing_columns = sorted(set(contract.required_columns) - set(frame.columns))
    if missing_columns:
        report.add(
            "error",
            "missing_columns",
            f"manifest is missing required columns: {missing_columns}",
        )
        return report

    for column in contract.required_columns:
        blank = _blank_rows(frame, column)
        if not blank:
            continue
        if column == "condition_tags":
            report.add(
                "warning",
                "missing_condition_tags",
                "condition tags are unavailable; subgroup reporting will omit these rows",
                blank,
            )
        else:
            report.add(
                "error",
                f"missing_{column}",
                f"required column {column!r} contains blank values",
                blank,
            )

    modalities = set(frame["modality"].dropna().astype(str))
    unknown_modalities = sorted(modalities - contract.allowed_modalities)
    if unknown_modalities:
        report.add(
            "error",
            "unknown_modality",
            f"unsupported modality values: {unknown_modalities}",
        )

    splits = set(frame["split"].dropna().astype(str))
    unknown_splits = sorted(splits - contract.allowed_splits)
    if unknown_splits:
        report.add(
            "error",
            "unknown_split",
            f"unsupported split values: {unknown_splits}",
        )

    authorization_statuses = set(
        frame["authorization_status"].dropna().astype(str)
    )
    unknown_authorization = sorted(
        authorization_statuses - ALLOWED_AUTHORIZATION_STATUSES
    )
    if unknown_authorization:
        report.add(
            "error",
            "unknown_authorization_status",
            f"unsupported authorization_status values: {unknown_authorization}",
        )

    quality_statuses = set(frame["quality_status"].dropna().astype(str))
    unknown_quality = sorted(quality_statuses - ALLOWED_QUALITY_STATUSES)
    if unknown_quality:
        report.add(
            "error",
            "unknown_quality_status",
            f"unsupported quality_status values: {unknown_quality}",
        )

    invalid_content_hash = frame.index[
        ~frame["content_sha256"].astype(str).str.fullmatch(SHA256_PATTERN)
    ].tolist()
    if invalid_content_hash:
        report.add(
            "error",
            "invalid_content_sha256",
            "content_sha256 must be a lowercase SHA-256 digest",
            invalid_content_hash,
        )

    quarantined = frame["quality_status"].astype(str).eq("quarantined")
    invalid_quarantine_split = frame.index[
        quarantined & frame["split"].astype(str).ne("excluded")
    ].tolist()
    if invalid_quarantine_split:
        report.add(
            "error",
            "quarantined_row_in_model_split",
            "quarantined rows must use the excluded split",
            invalid_quarantine_split,
        )

    duplicate_ids = frame[frame["sample_id"].duplicated(keep=False)].index.tolist()
    if duplicate_ids:
        report.add(
            "error",
            "duplicate_sample_id",
            "sample_id values must be unique",
            duplicate_ids,
        )

    image_rows = frame["modality"].astype(str).eq("image")
    duplicate_paths = frame[
        image_rows & frame.loc[image_rows, "file_path"].duplicated(keep=False)
    ].index.tolist()
    if duplicate_paths:
        report.add(
            "error",
            "duplicate_file_path",
            "the same primary file is listed more than once",
            duplicate_paths,
        )

    tabular_rows = frame["modality"].astype(str).eq("tabular")
    if tabular_rows.any() and "record_locator" in frame.columns:
        keys = frame.loc[tabular_rows, ["file_path", "record_locator"]].astype(str)
        duplicate_records = keys[keys.duplicated(keep=False)].index.tolist()
        if duplicate_records:
            report.add(
                "error",
                "duplicate_tabular_record",
                "tabular file_path and record_locator pairs must be unique",
                duplicate_records,
            )
    elif frame.loc[tabular_rows, "file_path"].duplicated(keep=False).any():
        duplicate_files = frame.loc[tabular_rows].index[
            frame.loc[tabular_rows, "file_path"].duplicated(keep=False)
        ].tolist()
        report.add(
            "error",
            "missing_record_locator",
            "repeated tabular files require a unique record_locator column",
            duplicate_files,
        )

    group_split_counts = frame.groupby("group_id", dropna=False)["split"].nunique()
    leaking_groups = group_split_counts[group_split_counts > 1].index.astype(str).tolist()
    if leaking_groups:
        report.add(
            "error",
            "group_split_leakage",
            f"groups occur in multiple splits: {leaking_groups[:20]}",
        )

    if "image" in modalities:
        for column in IMAGE_REQUIRED_COLUMNS:
            if column not in frame.columns:
                report.add(
                    "error",
                    "missing_image_column",
                    f"image rows require column {column!r}",
                )
                continue
            missing = frame.index[image_rows & (
                frame[column].isna() | frame[column].astype(str).str.strip().eq("")
            )].tolist()
            if missing:
                report.add(
                    "error",
                    f"missing_image_{column}",
                    f"image rows require non-empty {column!r}",
                    missing,
                )
        if "mask_sha256" in frame.columns:
            invalid_mask_hash = frame.index[
                image_rows
                & ~frame["mask_sha256"].astype(str).str.fullmatch(SHA256_PATTERN)
            ].tolist()
            if invalid_mask_hash:
                report.add(
                    "error",
                    "invalid_mask_sha256",
                    "image mask_sha256 must be a lowercase SHA-256 digest",
                    invalid_mask_hash,
                )

        _check_target_capture_splits(frame, report)

    if "calibration_scale" in frame.columns:
        nonblank = frame["calibration_scale"].notna() & frame[
            "calibration_scale"
        ].astype(str).str.strip().ne("")
        numeric = pd.to_numeric(frame.loc[nonblank, "calibration_scale"], errors="coerce")
        invalid = numeric.index[numeric.isna() | (numeric <= 0)].tolist()
        if invalid:
            report.add(
                "error",
                "invalid_calibration_scale",
                "calibration_scale must be positive where supplied",
                invalid,
            )

    return report


def resolve_dataset_path(value: object, manifest_path: Path) -> Path:
    path = Path(str(value))
    return path if path.is_absolute() else manifest_path.parent / path
