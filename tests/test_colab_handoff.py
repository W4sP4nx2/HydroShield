from __future__ import annotations

import hashlib
import json

import pytest

from pydantic import ValidationError

from hydroshield.colab_handoff import (
    build_colab_input_registry,
    load_colab_input_registry,
    reconcile_colab_inputs,
    verify_colab_input_hashes,
    write_colab_handoff,
    write_colab_input_registry,
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_handoff_detects_only_stale_project_hash_without_mutating_source(
    tmp_path,
) -> None:
    controlled = tmp_path / "controlled"
    colab = controlled / "colab"
    colab.mkdir(parents=True)
    project = tmp_path / "HydroShield-project.zip"
    data = colab / "HydroShield-segmentation-data.zip"
    authorization = colab / "RUN_AUTHORIZATION.json"
    project.write_bytes(b"new-project")
    data.write_bytes(b"data")
    authorization.write_text(
        json.dumps(
            {
                "authorized": True,
                "approved_by": "owner",
                "checkpoint_revision": "a" * 40,
            }
        ),
        encoding="utf-8",
    )
    authorization_hash = hashlib.sha256(authorization.read_bytes()).hexdigest()
    inputs = {
        "schema_version": 1,
        "inputs": [
            {"name": "HydroShield-project.zip", "sha256": _sha(b"old-project")},
            {"name": "HydroShield-segmentation-data.zip", "sha256": _sha(b"data")},
        ],
        "authorization_receipt": {
            "name": "RUN_AUTHORIZATION.json",
            "sha256": authorization_hash,
        },
    }
    inputs_path = colab / "COLAB_INPUTS.json"
    inputs_path.write_text(json.dumps(inputs), encoding="utf-8")
    before = inputs_path.read_bytes()
    receipt = reconcile_colab_inputs(
        project_archive=project, controlled_root=controlled
    )
    assert receipt.authorization_valid is True
    assert receipt.all_current_hashes_match is False
    assert receipt.training_permitted is False
    assert receipt.inputs[0].action == "upload_exact_archive_and_register_new_hash"
    assert all(item.matches_registered_hash for item in receipt.inputs[1:])
    assert "duplicate review" in receipt.next_action
    assert "both required" in receipt.next_action
    assert inputs_path.read_bytes() == before
    output = tmp_path / "handoff.json"
    write_colab_handoff(receipt, output)
    with pytest.raises(FileExistsError):
        write_colab_handoff(receipt, output)


def test_external_registry_binds_exact_three_inputs(tmp_path) -> None:
    project = tmp_path / "HydroShield-project.zip"
    data = tmp_path / "HydroShield-segmentation-data.zip"
    authorization = tmp_path / "RUN_AUTHORIZATION.json"
    project.write_bytes(b"project")
    data.write_bytes(b"data")
    authorization.write_bytes(b"authorization")
    registry = build_colab_input_registry(
        project_archive=project,
        data_archive=data,
        authorization_receipt=authorization,
    )
    registry_path = tmp_path / "COLAB_INPUTS.json"
    write_colab_input_registry(registry, registry_path)
    assert load_colab_input_registry(registry_path) == registry
    checks = verify_colab_input_hashes(
        registry_path=registry_path,
        project_archive=project,
        data_archive=data,
        authorization_receipt=authorization,
    )
    assert len(checks) == 3
    assert all(item.matches_registered_hash for item in checks)
    with pytest.raises(FileExistsError):
        write_colab_input_registry(registry, registry_path)


def test_external_registry_rejects_missing_or_duplicate_input_names(tmp_path) -> None:
    base = {
        "schema_version": 1,
        "authorization_receipt": {
            "name": "RUN_AUTHORIZATION.json",
            "sha256": "a" * 64,
        },
    }
    missing = tmp_path / "missing.json"
    missing.write_text(
        json.dumps(
            {
                **base,
                "inputs": [{"name": "HydroShield-project.zip", "sha256": "b" * 64}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="exactly one project"):
        load_colab_input_registry(missing)

    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text(
        json.dumps(
            {
                **base,
                "inputs": [
                    {"name": "HydroShield-project.zip", "sha256": "b" * 64},
                    {"name": "HydroShield-project.zip", "sha256": "c" * 64},
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="exactly one project"):
        load_colab_input_registry(duplicate)


def test_external_registry_detects_tampered_file(tmp_path) -> None:
    project = tmp_path / "HydroShield-project.zip"
    data = tmp_path / "HydroShield-segmentation-data.zip"
    authorization = tmp_path / "RUN_AUTHORIZATION.json"
    project.write_bytes(b"project")
    data.write_bytes(b"data")
    authorization.write_bytes(b"authorization")
    registry_path = tmp_path / "COLAB_INPUTS.json"
    write_colab_input_registry(
        build_colab_input_registry(
            project_archive=project,
            data_archive=data,
            authorization_receipt=authorization,
        ),
        registry_path,
    )
    project.write_bytes(b"tampered")
    checks = verify_colab_input_hashes(
        registry_path=registry_path,
        project_archive=project,
        data_archive=data,
        authorization_receipt=authorization,
    )
    assert checks[0].matches_registered_hash is False
    assert checks[0].action == "stop_reconcile_controlled_input"
    assert all(item.matches_registered_hash for item in checks[1:])
