from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from hydroshield.cli import prepare_colab_upload as handoff
from hydroshield.colab_handoff import verify_colab_input_hashes
from hydroshield.pipelines.colab_cuda_runtime import CUDA_TEST, LOCK_FILE, PROJECT_ROOT, locked_versions
from hydroshield.pipelines.package_colab_project import package_project
from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.reviewed_bundle import package_reviewed_bundle, sha256_file, write_data_archive_receipt
from hydroshield.run_authorization import REQUIRED_DECISIONS
from test_refreeze_mastr_bundle import _fixture


pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="local macOS Colab handoff")
ROOT = Path(__file__).resolve().parents[1]


def test_exact_four_uploads_require_same_refreeze_and_owner_authorization(tmp_path):
    base = _fixture(tmp_path)
    manifest = base["base"] / "manifest.csv"
    manifest.write_text(manifest.read_text().replace(
        "fixture_similarity_guard", "exploratory_similarity_guard_not_capture_independent",
    ))
    reviewed = tmp_path / "refrozen"
    bundle = reviewed / "reviewed-bundle"
    reviewed.mkdir()
    decision = refreeze_reviewed_bundle(
        base_bundle_root=base["base"], review_csv=base["review_csv"], summary_path=base["summary"],
        decision_path=base["decision"], duplicate_review_receipt_path=base["receipt"],
        contract_path=ROOT / "configs/data_contract.yaml", output_root=bundle,
    )
    data_zip = reviewed / handoff.DATA
    archive_receipt = package_reviewed_bundle(bundle_root=bundle, output_path=data_zip)
    write_data_archive_receipt(archive_receipt, reviewed / "DATA_ARCHIVE_RECEIPT.json")

    project = tmp_path / "source"
    (project / "configs").mkdir(parents=True)
    (project / "docs/notebooks").mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname = 'colab-upload-fixture'\n")
    (project / "configs/kaggle_train.yaml").write_bytes((ROOT / "configs/kaggle_train.yaml").read_bytes())
    notebook = project / "docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb"
    notebook.write_text('{"nbformat": 4, "cells": []}')
    fixture_lock = project / LOCK_FILE.relative_to(PROJECT_ROOT)
    fixture_lock.write_bytes(LOCK_FILE.read_bytes())
    resume_test = project / CUDA_TEST
    resume_test.parent.mkdir()
    resume_test.write_text("# generated resume fixture\n")
    prepared = tmp_path / "prepared"
    package = package_project(project_root=project, output_path=prepared / handoff.PROJECT)
    (prepared / handoff.PACKAGE).write_text(json.dumps({
        **package, "schema_version": 1, "archive": handoff.PROJECT,
    }))
    local_path = reviewed / "LOCAL_REFREEZE_HANDOFF.json"
    local = {
        "schema_version": 1, "scope": "LOCAL_REVIEWED_DATA_REFREEZE",
        "project_archive_sha256": package["archive_sha256"], "project_archive_file_count": package["file_count"],
        "decision_sha256": decision.decision_file_sha256, "refreeze_receipt_sha256": decision.receipt_sha256,
        "data_archive": handoff.DATA, "data_archive_sha256": archive_receipt.archive_sha256,
        "data_archive_file_count": archive_receipt.file_count, "training_permitted": False,
    }
    local_path.write_text(json.dumps(local))
    auth = tmp_path / handoff.AUTHORIZATION
    approval = {
        "authorized": True, "dataset": "mastr1325", "dataset_revision": "fixture-v1",
        "dataset_license": "CC-BY-4.0", "checkpoint": "nvidia/segformer-b0-finetuned-ade-512-512",
        "checkpoint_revision": "489d5cd81a0b59fab9b7ea758d3548ebe99677da",
        "evidence_tier": "exploratory_learnability",
        "intended_use": "noncommercial_public_research_segmentation_learnability",
        "approved_by": "Generated fixture identity", "approved_at": "2026-12-11T00:00:00Z",
        "decision_required": dict.fromkeys(REQUIRED_DECISIONS, True),
    }
    output = tmp_path / "colab-ready"
    options = {"prepared": prepared, "reviewed": reviewed, "authorization": auth, "output": output}
    auth.write_text(json.dumps(approval | {"dataset_revision": "different"}))
    with pytest.raises(ValueError, match="authorization does not match"):
        handoff.prepare_upload(**options)
    assert not output.exists()
    auth.write_text(json.dumps(approval))
    local_path.write_text(json.dumps(local | {"project_archive_sha256": "a" * 64}))
    with pytest.raises(ValueError, match="different source ZIP"):
        handoff.prepare_upload(**options)
    assert not output.exists()
    local_path.write_text(json.dumps(local))
    with data_zip.open("ab") as stream:
        stream.write(b"unexpected trailing bytes")
    with pytest.raises(ValueError, match="data ZIP differs"):
        handoff.prepare_upload(**options)
    assert not output.exists()
    with data_zip.open("r+b") as stream:
        stream.truncate(archive_receipt.size_bytes)

    t4_path = tmp_path / "legacy-receipt.json"
    t4_path.write_text(json.dumps({"project_sha256": "1" * 64}))
    with pytest.raises(ValueError, match="different project ZIP"):
        handoff.prepare_upload(**options, t4_receipt=t4_path)
    assert not output.exists()
    assert not list(tmp_path.glob(".colab-handoff-*"))

    receipt = handoff.prepare_upload(**options)
    upload = output / "upload"
    assert {file.name for file in upload.iterdir()} == {
        handoff.PROJECT, handoff.DATA, handoff.AUTHORIZATION, handoff.REGISTRY,
    }
    assert json.loads((output / "LOCAL_COLAB_UPLOAD_HANDOFF.json").read_bytes()) == receipt
    assert (output / notebook.name).read_bytes() == notebook.read_bytes()
    assert receipt["refreeze_receipt_sha256"] == decision.receipt_sha256
    assert receipt["input_registry_sha256"] == sha256_file(upload / handoff.REGISTRY)
    assert (upload / handoff.AUTHORIZATION).read_bytes() == auth.read_bytes()
    assert receipt["source_only_t4_receipt_sha256"] is None
    assert receipt["live_colab_preflight_required"] is True
    assert receipt["training_permitted"] is False
    assert all(item.matches_registered_hash for item in verify_colab_input_hashes(
        registry_path=upload / handoff.REGISTRY,
        project_archive=upload / handoff.PROJECT, data_archive=upload / handoff.DATA,
        authorization_receipt=upload / handoff.AUTHORIZATION,
    ))
    members = {path: sha256_file(path) for path in output.rglob("*") if path.is_file()}
    with pytest.raises(FileExistsError):
        handoff.prepare_upload(**options)
    assert all(sha256_file(path) == digest for path, digest in members.items())

    pins = locked_versions(fixture_lock)
    t4_path.write_text(json.dumps({
        "project_sha256": package["archive_sha256"], "project_file_count": package["file_count"],
        "preflight": {
            "synthetic_resume_passed": True, "lora_rank": 8, "tested_lora_ranks": [0, 8],
            "lock_sha256": sha256_file(fixture_lock), "test_sha256": sha256_file(resume_test),
            "python": "3.12.13", "torch": pins["torch"], "torchvision": pins["torchvision"],
            "cuda": "13.0", "cudnn": 92400, "gpu": "Tesla T4", "compute_capability": [7, 5],
            "vram_gib": 14.56,
        },
        "mastr_training_started": False, "recorded_at_utc": "2026-12-11T00:00:00Z",
        "observation_source": "Project archive verified and its CUDA preflight exited successfully",
        "evidence_class": "generated_image_resume_only",
    }))
    with_preflight = handoff.prepare_upload(
        **(options | {"output": tmp_path / "colab-ready-with-source-preflight"}), t4_receipt=t4_path,
    )
    assert with_preflight["source_only_t4_receipt_sha256"] == sha256_file(t4_path)
    assert with_preflight["live_colab_preflight_required"] is True
    assert with_preflight["training_permitted"] is False


def test_exclusive_publish_preserves_an_empty_racing_destination(tmp_path):
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "candidate").write_text("fixture")
    destination = tmp_path / "already-created"
    destination.mkdir()
    with pytest.raises(FileExistsError):
        handoff.publish(staged, destination)
    assert list(destination.iterdir()) == []
    assert (staged / "candidate").is_file()
