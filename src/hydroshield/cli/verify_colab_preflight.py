"""Check a downloaded source-only T4 receipt against its prepared archive."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from typing import Annotated, Literal
from zipfile import BadZipFile, Path as ZipPath, ZipFile

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from hydroshield.pipelines.colab_cuda_runtime import (
    CUDA_TEST,
    CUDA_VERSION,
    GPU_CAPABILITY,
    LOCK_FILE,
    PROJECT_ROOT,
    PYTHON_VERSION,
    locked_versions,
    synthetic_resume_ranks,
)


Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
PROJECT = "HydroShield-project.zip"
MANIFEST = "HydroShield/PACKAGE_MANIFEST.json"
LOCK_MEMBER = f"HydroShield/{LOCK_FILE.relative_to(PROJECT_ROOT).as_posix()}"
TEST_MEMBER = f"HydroShield/{CUDA_TEST}"


class PreparedArchive(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    schema_version: int = Field(ge=1, le=1)
    archive: Literal["HydroShield-project.zip"]
    archive_sha256: Digest
    file_count: int = Field(gt=0)
    size_bytes: int = Field(gt=0)


class CudaObservation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    synthetic_resume_passed: bool
    lora_rank: int
    tested_lora_ranks: tuple[int, ...]
    lock_sha256: Digest
    test_sha256: Digest
    python: str
    torch: str
    torchvision: str
    cuda: str
    cudnn: int = Field(gt=0)
    gpu: str
    compute_capability: tuple[int, int]
    vram_gib: float = Field(gt=0, allow_inf_nan=False)


class ArchivePreflight(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    project_sha256: Digest
    project_file_count: int = Field(gt=0)
    preflight: CudaObservation
    mastr_training_started: bool
    recorded_at_utc: AwareDatetime
    observation_source: Literal["Project archive verified and its CUDA preflight exited successfully"]
    evidence_class: Literal["generated_image_resume_only"]


def verify_receipt(prepared_dir: Path, receipt_path: Path) -> dict:
    prepared = PreparedArchive.model_validate_json((prepared_dir / "PROJECT_PACKAGE.json").read_bytes())
    archive_bytes = (prepared_dir / PROJECT).read_bytes()
    archive_sha256 = sha256(archive_bytes).hexdigest()
    if archive_sha256 != prepared.archive_sha256 or len(archive_bytes) != prepared.size_bytes:
        raise ValueError("project ZIP differs from the prepared archive record")

    receipt_bytes = receipt_path.read_bytes()
    raw = json.loads(receipt_bytes)
    if not isinstance(raw, dict) or raw.get("project_sha256") != archive_sha256:
        raise ValueError("T4 receipt belongs to a different project ZIP")
    receipt = ArchivePreflight.model_validate_json(receipt_bytes)
    if receipt.mastr_training_started:
        raise ValueError("mastr_training_started must be false for a generated-image preflight")
    with ZipFile(BytesIO(archive_bytes)) as archive:
        names = archive.namelist()
        if (
            len(names) != len(set(names)) or MANIFEST not in names
            or prepared.file_count != len(names) - 1 or prepared.file_count != receipt.project_file_count
        ):
            raise ValueError("T4 receipt or prepared record has an incorrect project ZIP file count")
        pins = locked_versions(ZipPath(archive, LOCK_MEMBER))
        expected = {
            "synthetic_resume_passed": True,
            "lora_rank": 8,
            "tested_lora_ranks": synthetic_resume_ranks(8),
            "lock_sha256": sha256(archive.read(LOCK_MEMBER)).hexdigest(),
            "test_sha256": sha256(archive.read(TEST_MEMBER)).hexdigest(),
            "python": ".".join(map(str, PYTHON_VERSION)),
            "torch": pins["torch"],
            "torchvision": pins["torchvision"],
            "cuda": CUDA_VERSION,
            "compute_capability": GPU_CAPABILITY,
        }
    mismatches = [key for key, value in expected.items() if getattr(receipt.preflight, key) != value]
    if "T4" not in receipt.preflight.gpu.split():
        mismatches.append("gpu")
    if mismatches:
        raise ValueError(f"T4 preflight differs from the selected archive or runtime fields: {', '.join(mismatches)}")
    return {
        "status": "RECEIPT_MATCHES_PREPARED_ARCHIVE",
        "project_sha256": archive_sha256,
        "t4_receipt_sha256": sha256(receipt_bytes).hexdigest(),
        "evidence_class": receipt.evidence_class,
        "training_permitted": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared-dir", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify_receipt(args.prepared_dir, args.receipt)
    except (BadZipFile, OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
