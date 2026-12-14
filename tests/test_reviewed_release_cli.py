from __future__ import annotations

import json
import sys

import pytest

from hydroshield.cli.release import main
from hydroshield.release_bundle import sign_bundle
from test_readiness import _sha256, _write_test_bundle
from run_signed_vision_rehearsal import write_revision


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["hydroshield-release", *(str(arg) for arg in args)])
    main()


def test_prepare_and_sign_exact_owner_reviewed_manifest(tmp_path, monkeypatch, capsys):
    bundle, _, key = _write_test_bundle(tmp_path)
    bundle["status"] = "draft"
    for artifact in bundle["artifacts"]:
        artifact["sha256"] = "AUTO"
    draft = tmp_path / "draft.json"
    draft.write_text(json.dumps(bundle))
    prepared = tmp_path / "prepared.json"
    signed = tmp_path / "approved.json"
    monkeypatch.delenv("HYDROSHIELD_RELEASE_HMAC_KEY", raising=False)
    _run(monkeypatch, "prepare", "--input", draft, "--output", prepared)
    response = json.loads(capsys.readouterr().out)
    assert response["sha256"] == _sha256(prepared)

    payload = json.loads(prepared.read_bytes())
    assert payload["status"] == "draft"
    assert "signature" not in payload
    assert all(item["sha256"] == _sha256(tmp_path / item["path"]) for item in payload["artifacts"])

    monkeypatch.setenv("HYDROSHIELD_RELEASE_HMAC_KEY", key.decode())
    args = ("sign", "--input", prepared, "--output", signed, "--reviewed-sha256")
    with pytest.raises(SystemExit, match="RELEASE_NOT_APPROVED"):
        _run(monkeypatch, *args, response["sha256"])
    assert not signed.exists()

    payload["status"] = "approved"
    prepared.write_text(json.dumps(payload))
    with pytest.raises(SystemExit, match="differs from the reviewed SHA-256"):
        _run(monkeypatch, *args, response["sha256"])
    assert not signed.exists()

    _run(monkeypatch, *args, _sha256(prepared))
    assert json.loads(signed.read_bytes()) == sign_bundle(payload, key)
    original = signed.read_bytes()
    with pytest.raises(SystemExit, match="File exists"):
        _run(monkeypatch, *args, _sha256(prepared))
    assert signed.read_bytes() == original

    capsys.readouterr()
    with pytest.raises(SystemExit) as result:
        _run(monkeypatch, "verify", "--bundle", signed)
    assert result.value.code == 0
    assert json.loads(capsys.readouterr().out)["ready"] is True


def test_artifact_change_cannot_be_silently_rebound(tmp_path, monkeypatch):
    bundle, _, key = _write_test_bundle(tmp_path)
    approved = tmp_path / "approved.unsigned.json"
    approved.write_text(json.dumps(bundle))
    recorded = _sha256(approved)
    policy = next(item for item in bundle["artifacts"] if item["role"] == "policy_snapshot")
    artifact = tmp_path / policy["path"]
    artifact.write_bytes(artifact.read_bytes() + b"\n")
    signed = tmp_path / "signed.json"
    monkeypatch.setenv("HYDROSHIELD_RELEASE_HMAC_KEY", key.decode())
    with pytest.raises(SystemExit, match="ARTIFACT_HASH_MISMATCH:policy_snapshot"):
        _run(monkeypatch, "sign", "--input", approved, "--output", signed, "--reviewed-sha256", recorded)
    assert not signed.exists()
    with pytest.raises(SystemExit, match="release artifact SHA-256 mismatch: policy_snapshot"):
        _run(monkeypatch, "prepare", "--input", approved, "--output", signed)
    assert not signed.exists()


def test_vision_release_needs_capture_index_and_runtime_binding(tmp_path, monkeypatch, capsys):
    release = tmp_path / "signed-vision"
    _, key = write_revision(release, "fixture-candidate")
    current = release / "release_bundle.json"
    bundle = json.loads(current.read_bytes())
    bundle.pop("signature")
    original_artifacts = bundle["artifacts"]
    bundle["artifacts"] = [item for item in original_artifacts if item["role"] != "vision_capture_index"]
    unsigned = release / "candidate.json"
    unsigned.write_text(json.dumps(bundle))
    signed = release / "signed-candidate.json"
    monkeypatch.setenv("HYDROSHIELD_RELEASE_HMAC_KEY", key.decode())
    args = ("sign", "--input", unsigned, "--output", signed)
    fixture_args = (*args, "--allow-synthetic-vision", "--reviewed-sha256")
    with pytest.raises(SystemExit, match="VISION_CAPTURE_INDEX_MISSING"):
        _run(monkeypatch, *fixture_args, _sha256(unsigned))
    assert not signed.exists()

    legacy = release / "legacy.json"
    legacy.write_text(json.dumps(sign_bundle(bundle, key)))
    with pytest.raises(SystemExit) as result:
        _run(monkeypatch, "verify", "--bundle", legacy, "--allow-synthetic-vision")
    assert result.value.code == 1
    assert json.loads(capsys.readouterr().out)["blockers"] == ["VISION_CAPTURE_INDEX_MISSING"]

    bundle["artifacts"] = original_artifacts
    bundle["feature_flags"]["rag"] = False
    unsigned.write_text(json.dumps(bundle))
    with pytest.raises(SystemExit, match="RAG_FEATURE_DISABLED"):
        _run(monkeypatch, *fixture_args, _sha256(unsigned))
    assert not signed.exists()

    bundle["feature_flags"]["rag"] = True
    unsigned.write_text(json.dumps(bundle))
    with pytest.raises(SystemExit):
        _run(monkeypatch, *args, "--reviewed-sha256", _sha256(unsigned))
    assert not signed.exists()
    _run(monkeypatch, *fixture_args, _sha256(unsigned))
    assert json.loads(signed.read_bytes()) == sign_bundle(bundle, key)

    bundle.pop("vision_use")
    unsigned.write_text(json.dumps(bundle))
    target_output = release / "target-without-evidence.json"
    with pytest.raises(SystemExit, match="VISION_TARGET_VALIDATION_MISSING"):
        _run(
            monkeypatch, "sign", "--input", unsigned, "--output", target_output,
            "--reviewed-sha256", _sha256(unsigned), "--allow-synthetic-vision",
        )
    assert not target_output.exists()

    capsys.readouterr()
    with pytest.raises(SystemExit) as blocked:
        _run(monkeypatch, "verify", "--bundle", signed)
    assert blocked.value.code == 1
    assert json.loads(capsys.readouterr().out)["ready"] is False
    with pytest.raises(SystemExit) as accepted:
        _run(monkeypatch, "verify", "--bundle", signed, "--allow-synthetic-vision")
    assert accepted.value.code == 0
    assert json.loads(capsys.readouterr().out)["ready"] is True
