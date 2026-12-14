"""Prepare a local Colab upload from one verified MaSTr1325 refreeze."""

from __future__ import annotations

import argparse
import ctypes
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from typing import Literal
from zipfile import BadZipFile, ZipFile

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.cli.verify_colab_preflight import Digest, MANIFEST, PROJECT, PreparedArchive, verify_receipt
from hydroshield.colab_handoff import archive_entries, build_colab_input_registry, write_colab_input_registry
from hydroshield.pipelines.colab_cuda_runtime import verify_inputs, verify_manifest
from hydroshield.reviewed_bundle import DataArchiveReceipt, sha256_file, verify_reviewed_bundle


DATA = "HydroShield-segmentation-data.zip"
AUTHORIZATION = "RUN_AUTHORIZATION.json"
REGISTRY = "COLAB_INPUTS.json"
PACKAGE = "PROJECT_PACKAGE.json"
DATA_MANIFEST = "exploratory-bundle/BUNDLE_PACKAGE_MANIFEST.json"
TRAINING_PROFILE = "HydroShield/configs/kaggle_train.yaml"
NOTEBOOK = "HydroShield/docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb"
BUNDLE_CONTROLS = (
    "manifest.csv", "POST_REVIEW_REFREEZE.json", "manifest_audit.json",
    "vision_eda/VISION_EDA.json", "review/DUPLICATE_REVIEW_DECISION.json",
    "review/DUPLICATE_REVIEW_RECEIPT.json",
)


class LocalRefreeze(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    schema_version: int = Field(ge=1, le=1)
    scope: Literal["LOCAL_REVIEWED_DATA_REFREEZE"]
    project_archive_sha256: Digest
    project_archive_file_count: int = Field(gt=0)
    decision_sha256: Digest
    refreeze_receipt_sha256: Digest
    data_archive: Literal["HydroShield-segmentation-data.zip"]
    data_archive_sha256: Digest
    data_archive_file_count: int = Field(gt=0)
    training_permitted: bool


def project_members(project_path: Path, profile: Path, notebook: Path, count: int) -> None:
    with ZipFile(project_path) as archive:
        members = archive_entries(archive, MANIFEST, count=count, identity={"project": "HydroShield"})
        for name, target in ((TRAINING_PROFILE, profile), (NOTEBOOK, notebook)):
            data = archive.read(name)
            entry = members[name]
            if len(data) != entry["size_bytes"] or sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"prepared project member differs from its inventory: {name}")
            target.write_bytes(data)


def verify_data_archive(data: Path, receipt_path: Path, refreeze: LocalRefreeze, work: Path) -> str:
    receipt = DataArchiveReceipt.model_validate_json(receipt_path.read_bytes())
    if (
        receipt.archive_sha256 != refreeze.data_archive_sha256
        or receipt.archive_sha256 != sha256_file(data)
        or receipt.size_bytes != data.stat().st_size or receipt.file_count != refreeze.data_archive_file_count
        or receipt.bundle_manifest_path != DATA_MANIFEST
    ):
        raise ValueError("data ZIP differs from the archive receipt or local refreeze")
    with ZipFile(data) as archive:
        members = archive_entries(
            archive, DATA_MANIFEST, count=receipt.file_count,
            identity={"dataset": "mastr1325", "study_class": "PUBLIC_VISION_FEASIBILITY"},
        )
        for name, entry in members.items():
            with archive.open(name) as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            if archive.getinfo(name).file_size != entry["size_bytes"] or digest != entry["sha256"]:
                raise ValueError(f"data ZIP member differs from its inventory: {name}")
        # Materialize only named provenance members, using the ZIP Colab will receive.
        for relative in BUNDLE_CONTROLS:
            path = work / relative
            content = archive.read(f"exploratory-bundle/{relative}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    reviewed = verify_reviewed_bundle(work)
    if (
        reviewed.receipt_sha256 != refreeze.refreeze_receipt_sha256
        or reviewed.decision_file_sha256 != refreeze.decision_sha256
    ):
        raise ValueError("data ZIP and local refreeze bind different review evidence")
    return reviewed.receipt_sha256


def publish(staged: Path, destination: Path) -> None:
    # Match the macOS refreeze helper's exclusive directory publication.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(staged), os.fsencode(destination), 0x4) != 0:
        failure = ctypes.get_errno()
        raise OSError(failure, os.strerror(failure), destination)


def prepare_upload(
    *, prepared: Path, reviewed: Path, authorization: Path, output: Path,
    t4_receipt: Path | None = None,
) -> dict:
    if sys.platform != "darwin":
        raise ValueError("this local upload handoff uses the macOS refreeze workspace")
    destination = output.parent.resolve(strict=True) / output.name
    if os.path.lexists(destination):
        raise FileExistsError(f"output directory already exists: {destination}")
    package_bytes = (prepared / PACKAGE).read_bytes()
    package = PreparedArchive.model_validate_json(package_bytes)
    refreeze = LocalRefreeze.model_validate_json((reviewed / "LOCAL_REFREEZE_HANDOFF.json").read_bytes())
    if (
        refreeze.training_permitted or refreeze.project_archive_sha256 != package.archive_sha256
        or refreeze.project_archive_file_count != package.file_count
    ):
        raise ValueError("reviewed data refreeze was prepared for a different source ZIP or scope")
    with TemporaryDirectory(prefix=".colab-handoff-", dir=destination.parent) as temporary:
        work = Path(temporary)
        project_path = work / PROJECT
        copyfile(prepared / PROJECT, project_path)
        if sha256_file(project_path) != package.archive_sha256 or project_path.stat().st_size != package.size_bytes:
            raise ValueError("project ZIP differs from the prepared archive record")
        t4 = None
        if t4_receipt is not None:
            (work / PACKAGE).write_bytes(package_bytes)
            t4_path = work / "T4_PREFLIGHT.json"
            copyfile(t4_receipt, t4_path)
            t4 = verify_receipt(work, t4_path)

        delivery = work / "delivery"
        upload = delivery / "upload"
        upload.mkdir(parents=True)
        data_path = upload / DATA
        copyfile(reviewed / DATA, data_path)
        controls = work / "verified-data"
        refreeze_sha = verify_data_archive(data_path, reviewed / "DATA_ARCHIVE_RECEIPT.json", refreeze, controls)

        notebook = delivery / Path(NOTEBOOK).name
        profile = work / "kaggle_train.yaml"
        project_members(project_path, profile, notebook, package.file_count)
        archived_project = upload / PROJECT
        project_path.rename(archived_project)
        auth_path = upload / AUTHORIZATION
        copyfile(authorization, auth_path)
        auth_path.chmod(0o600)
        try:
            verify_manifest(controls / "manifest.csv", profile, auth_path, "exploratory_learnability")
        except (KeyError, ValueError, RuntimeError) as error:
            raise ValueError("owner authorization does not match the archived training profile and reviewed data") from error

        registry = build_colab_input_registry(
            project_archive=archived_project, data_archive=data_path, authorization_receipt=auth_path,
        )
        registry_path = write_colab_input_registry(registry, upload / REGISTRY)
        verify_inputs(registry_path, archived_project, data_path, auth_path)
        receipt = {
            "schema_version": 1,
            "scope": "LOCAL_COLAB_UPLOAD_HANDOFF",
            "project_archive_sha256": package.archive_sha256,
            "data_archive_sha256": refreeze.data_archive_sha256,
            "refreeze_receipt_sha256": refreeze_sha,
            "authorization_receipt_sha256": registry.authorization_receipt.sha256,
            "input_registry_sha256": sha256_file(registry_path),
            "notebook_sha256": sha256_file(notebook),
            "source_only_t4_receipt_sha256": t4["t4_receipt_sha256"] if t4 else None,
            "live_colab_preflight_required": True,
            "training_permitted": False,
        }
        (delivery / "LOCAL_COLAB_UPLOAD_HANDOFF.json").write_text(json.dumps(receipt, indent=2) + "\n")
        publish(delivery, destination)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("prepared-dir", "reviewed-dir", "authorization", "output"):
        parser.add_argument(f"--{field}", type=Path, required=True)
    parser.add_argument("--t4-receipt", type=Path, help="Optional source-only receipt for this same ZIP")
    args = parser.parse_args()
    try:
        result = prepare_upload(
            prepared=args.prepared_dir, reviewed=args.reviewed_dir, authorization=args.authorization,
            output=args.output, t4_receipt=args.t4_receipt,
        )
    except (BadZipFile, KeyError, OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({"output_directory": str(args.output), **result}, indent=2))


if __name__ == "__main__":
    main()
