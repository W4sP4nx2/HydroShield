import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hydroshield.run_authorization import (
    REQUIRED_DECISIONS,
    issue_run_authorization,
    validate_run_authorization,
)


CHECKPOINT = "nvidia/segformer-b0-finetuned-ade-512-512"
REVISION = "489d5cd81a0b59fab9b7ea758d3548ebe99677da"
DATASET_REVISION = "archive-pair-sha256:images:masks"


def _receipt() -> dict[str, object]:
    return {
        "authorized": True,
        "dataset": "mastr1325",
        "dataset_revision": DATASET_REVISION,
        "dataset_license": "CC-BY-4.0",
        "checkpoint": CHECKPOINT,
        "checkpoint_revision": REVISION,
        "evidence_tier": "exploratory_learnability",
        "intended_use": "noncommercial_public_research_segmentation_learnability",
        "approved_by": "Project owner",
        "approved_at": "2026-11-27T09:30:00+07:00",
        "decision_required": {name: True for name in REQUIRED_DECISIONS},
    }


def _write(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def _validate(path: Path) -> dict[str, object]:
    return validate_run_authorization(
        path,
        checkpoint=CHECKPOINT,
        checkpoint_revision=REVISION,
        evidence_tier="exploratory_learnability",
        dataset="mastr1325",
        dataset_revision=DATASET_REVISION,
        dataset_license="CC-BY-4.0",
    )


def test_authorization_requires_every_explicit_decision(tmp_path: Path) -> None:
    path = tmp_path / "RUN_AUTHORIZATION.json"
    payload = _receipt()
    decisions = payload["decision_required"]
    assert isinstance(decisions, dict)
    decisions[REQUIRED_DECISIONS[0]] = False
    _write(path, payload)

    with pytest.raises(ValueError, match="not accepted"):
        _validate(path)


def test_authorization_requires_identity_and_offset_timestamp(tmp_path: Path) -> None:
    path = tmp_path / "RUN_AUTHORIZATION.json"
    payload = _receipt()
    payload["approved_by"] = ""
    _write(path, payload)
    with pytest.raises(ValueError, match="approved_by"):
        _validate(path)

    payload["approved_by"] = "Project owner"
    payload["approved_at"] = "2026-11-27T09:30:00"
    _write(path, payload)
    with pytest.raises(ValueError, match="UTC offset"):
        _validate(path)


def test_authorization_is_bound_to_data_model_and_evidence_tier(
    tmp_path: Path,
) -> None:
    path = tmp_path / "RUN_AUTHORIZATION.json"
    payload = _receipt()
    payload["checkpoint_revision"] = "different"
    _write(path, payload)

    with pytest.raises(ValueError, match="does not match this run"):
        _validate(path)


def test_authorization_returns_receipt_digest(tmp_path: Path) -> None:
    path = tmp_path / "RUN_AUTHORIZATION.json"
    _write(path, _receipt())

    validated = _validate(path)

    assert len(str(validated["receipt_sha256"])) == 64


def test_repository_authorization_template_is_fail_closed() -> None:
    template_path = Path(__file__).parents[1] / "configs/run_authorization.example.json"
    template = json.loads(template_path.read_text(encoding="utf-8"))

    assert template["authorized"] is False
    assert set(template["decision_required"]) == set(REQUIRED_DECISIONS)
    assert all(value is False for value in template["decision_required"].values())


def _request() -> dict[str, object]:
    payload = _receipt()
    payload["authorized"] = False
    payload["approved_by"] = ""
    payload["approved_at"] = ""
    payload["decision_required"] = {
        name: False for name in REQUIRED_DECISIONS
    }
    return payload


def test_issue_authorization_requires_identity_time_and_immutable_output(
    tmp_path: Path,
) -> None:
    request_path = tmp_path / "RUN_AUTHORIZATION.request.json"
    output_path = tmp_path / "RUN_AUTHORIZATION.json"
    _write(request_path, _request())

    with pytest.raises(ValueError, match="approved_by"):
        issue_run_authorization(
            request_path,
            output_path,
            approved_by="",
            approved_at="2026-11-27T12:30:00+07:00",
        )
    with pytest.raises(ValueError, match="UTC offset"):
        issue_run_authorization(
            request_path,
            output_path,
            approved_by="Project owner",
            approved_at="2026-11-27T12:30:00",
        )

    receipt = issue_run_authorization(
        request_path,
        output_path,
        approved_by="Project owner",
        approved_at="2026-11-27T12:30:00+07:00",
    )
    assert receipt["authorized"] is True
    assert receipt["request_sha256"]
    assert all(receipt["decision_required"].values())

    with pytest.raises(FileExistsError, match="already exists"):
        issue_run_authorization(
            request_path,
            output_path,
            approved_by="Project owner",
            approved_at="2026-11-27T12:30:00+07:00",
        )


def test_authorization_cli_requires_every_acceptance_flag(tmp_path: Path) -> None:
    request_path = tmp_path / "RUN_AUTHORIZATION.request.json"
    output_path = tmp_path / "RUN_AUTHORIZATION.json"
    _write(request_path, _request())
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "hydroshield.run_authorization",
            "--request",
            str(request_path),
            "--output",
            str(output_path),
            "--approved-by",
            "Project owner",
            "--approved-at",
            "2026-11-27T12:30:00+07:00",
        ],
        capture_output=True,
        text=True,
        check=False,
        env={
            **os.environ,
            "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
        },
    )
    assert result.returncode != 0
    assert "required" in result.stderr
    assert not output_path.exists()
