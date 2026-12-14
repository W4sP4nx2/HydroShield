"""Read-only reconciliation of local Colab inputs with controlled receipts."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Literal
from zipfile import ZipFile

from pydantic import BaseModel, ConfigDict, Field, model_validator


_PROJECT_NAME = "HydroShield-project.zip"
_DATA_NAME = "HydroShield-segmentation-data.zip"
_AUTHORIZATION_NAME = "RUN_AUTHORIZATION.json"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"


class RegisteredColabInput(BaseModel):
    """One immutable input named by the external Colab registry."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    name: Literal["HydroShield-project.zip", "HydroShield-segmentation-data.zip"]
    sha256: str = Field(pattern=_SHA256_PATTERN)


class RegisteredAuthorizationReceipt(BaseModel):
    """Hash binding for the separately approved authorization receipt."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    name: Literal["RUN_AUTHORIZATION.json"]
    sha256: str = Field(pattern=_SHA256_PATTERN)


class ColabInputRegistry(BaseModel):
    """External control file that binds the three executable Colab inputs."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    schema_version: Literal[1]
    inputs: tuple[RegisteredColabInput, ...]
    authorization_receipt: RegisteredAuthorizationReceipt

    @model_validator(mode="after")
    def require_exact_input_names(self) -> "ColabInputRegistry":
        names = [item.name for item in self.inputs]
        expected = {_PROJECT_NAME, _DATA_NAME}
        if len(names) != len(expected) or set(names) != expected:
            raise ValueError(
                "COLAB_INPUTS.json must contain exactly one project archive "
                "and one segmentation-data archive"
            )
        return self


class ColabInputCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    path: str
    actual_sha256: str
    registered_sha256: str
    matches_registered_hash: bool
    action: str


class ColabHandoffReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    study_class: Literal["PUBLIC_VISION_FEASIBILITY"] = "PUBLIC_VISION_FEASIBILITY"
    generated_at_utc: datetime
    controlled_workspace_mutated: Literal[False] = False
    authorization_valid: bool
    all_current_hashes_match: bool
    training_permitted: Literal[False] = False
    inputs: tuple[ColabInputCheck, ...]
    next_action: str
    claim_ceiling: str


def archive_entries(archive: ZipFile, manifest_name: str, *, count: int, identity: dict) -> dict:
    names = archive.namelist()
    if manifest_name not in names or len(names) != len(set(names)):
        raise ValueError("archive has a missing manifest or duplicate members")
    manifest = json.loads(archive.read(manifest_name))
    files = manifest["files"]
    entries = {item["path"]: item for item in files}
    if (
        manifest.get("schema_version") != 1 or manifest.get("file_count") != count
        or len(files) != count or len(entries) != count or manifest_name in entries
        or set(names) != set(entries) | {manifest_name}
        or any(manifest.get(key) != value for key, value in identity.items())
    ):
        raise ValueError("archive members differ from the prepared inventory")
    root = PurePosixPath(manifest_name).parts[0]
    for name in entries:
        path = PurePosixPath(name)
        if len(path.parts) < 2 or path.parts[0] != root or ".." in path.parts or "\\" in name or path.as_posix() != name:
            raise ValueError("archive contains an invalid member path")
    return entries


def reconcile_colab_inputs(
    *, project_archive: Path, controlled_root: Path
) -> ColabHandoffReceipt:
    colab_root = controlled_root / "colab"
    registry_path = colab_root / "COLAB_INPUTS.json"
    authorization = _load(colab_root / "RUN_AUTHORIZATION.json")
    checks = verify_colab_input_hashes(
        registry_path=registry_path,
        project_archive=project_archive,
        data_archive=colab_root / _DATA_NAME,
        authorization_receipt=colab_root / _AUTHORIZATION_NAME,
    )
    checks = tuple(
        item.model_copy(
            update={
                "action": (
                    "upload_exact_archive_and_register_new_hash"
                    if not item.matches_registered_hash and item.name == _PROJECT_NAME
                    else item.action
                )
            }
        )
        for item in checks
    )
    authorization_valid = bool(
        authorization.get("authorized") is True
        and authorization.get("approved_by")
        and authorization.get("checkpoint_revision")
    )
    all_match = all(item.matches_registered_hash for item in checks)
    return ColabHandoffReceipt(
        generated_at_utc=datetime.now(timezone.utc),
        authorization_valid=authorization_valid,
        all_current_hashes_match=all_match,
        inputs=checks,
        next_action=(
            "Complete and record the controlled duplicate review, upload the "
            "exact current project archive and an external COLAB_INPUTS.json "
            "that registers its SHA-256, then verify all three bound files in "
            "one Colab runtime. Duplicate-review acceptance and a passing "
            "runtime verification are both required before the ten-image "
            "overfit gate."
        ),
        claim_ceiling=(
            "Input reconciliation only; no gradient, model-quality, product, "
            "operator-outcome or climate-impact result."
        ),
    )


def load_colab_input_registry(path: Path) -> ColabInputRegistry:
    """Parse the external registry with a closed, typed hash-binding schema."""

    return ColabInputRegistry.model_validate(_load(path))


def build_colab_input_registry(
    *,
    project_archive: Path,
    data_archive: Path,
    authorization_receipt: Path,
) -> ColabInputRegistry:
    """Build a minimal external registry after the project archive is frozen."""

    return ColabInputRegistry(
        schema_version=1,
        inputs=(
            RegisteredColabInput(name=_PROJECT_NAME, sha256=_sha256(project_archive)),
            RegisteredColabInput(name=_DATA_NAME, sha256=_sha256(data_archive)),
        ),
        authorization_receipt=RegisteredAuthorizationReceipt(
            name=_AUTHORIZATION_NAME,
            sha256=_sha256(authorization_receipt),
        ),
    )


def write_colab_input_registry(registry: ColabInputRegistry, output: Path) -> Path:
    """Write a candidate registry without overwriting a prior control file."""

    if output.exists():
        raise FileExistsError(f"Colab input registry already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(registry.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def verify_colab_input_hashes(
    *,
    registry_path: Path,
    project_archive: Path,
    data_archive: Path,
    authorization_receipt: Path,
) -> tuple[ColabInputCheck, ...]:
    """Return typed comparisons for the three files; never authorize training."""

    registry = load_colab_input_registry(registry_path)
    expected = {item.name: item.sha256 for item in registry.inputs}
    expected[_AUTHORIZATION_NAME] = registry.authorization_receipt.sha256
    paths = {
        _PROJECT_NAME: project_archive,
        _DATA_NAME: data_archive,
        _AUTHORIZATION_NAME: authorization_receipt,
    }
    checks: list[ColabInputCheck] = []
    for name in (_PROJECT_NAME, _DATA_NAME, _AUTHORIZATION_NAME):
        actual = _sha256(paths[name])
        matches = actual == expected[name]
        checks.append(
            ColabInputCheck(
                name=name,
                path=str(paths[name]),
                actual_sha256=actual,
                registered_sha256=expected[name],
                matches_registered_hash=matches,
                action=(
                    "none_hash_matches_registered_receipt"
                    if matches
                    else "stop_reconcile_controlled_input"
                ),
            )
        )
    return tuple(checks)


def write_colab_handoff(receipt: ColabHandoffReceipt, output: Path) -> Path:
    if output.exists():
        raise FileExistsError(f"Colab handoff receipt already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(receipt.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def _load(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
