import json
import os
from pathlib import Path
from subprocess import CalledProcessError
import sys
from types import SimpleNamespace

import pytest

from hydroshield import device
from hydroshield.colab_handoff import build_colab_input_registry, write_colab_input_registry
from hydroshield.pipelines import vision_graph_execution as execution
from hydroshield.pipelines import vision_lifecycle_graph as lifecycle
from hydroshield.pipelines.package_colab_project import package_project
from hydroshield.pipelines.refreeze_mastr_bundle import refreeze_reviewed_bundle
from hydroshield.reviewed_bundle import package_reviewed_bundle
from hydroshield.run_authorization import REQUIRED_DECISIONS
from test_refreeze_mastr_bundle import _fixture


ROOT = Path(__file__).resolve().parents[1]


def _job(tmp_path: Path) -> lifecycle.VisionJob:
    return lifecycle.VisionJob(
        bundle=tmp_path / "bundle",
        contract=tmp_path / "data.yaml",
        config=tmp_path / "train.yaml",
        authorization=tmp_path / "authorization.json",
        output=tmp_path / "run",
    )


def test_graph_stops_on_missing_review(tmp_path):
    pytest.importorskip("langgraph")
    from langgraph.checkpoint.memory import InMemorySaver

    job = _job(tmp_path)
    graph = lifecycle.build_vision_pipeline(job, checkpointer=InMemorySaver())
    state = graph.invoke({}, config={"configurable": {"thread_id": "missing-review"}})
    assert state["status"] == "HOLD"
    assert "POST_REVIEW_REFREEZE.json" in state["reason"]
    assert state["release_permitted"] is False
    assert not job.output.exists()


@pytest.mark.parametrize("approval_matches,parity_passes", [(False, True), (True, False), (True, True)])
def test_graph_requires_matching_approval_and_export_parity(
    tmp_path, monkeypatch, approval_matches, parity_passes,
):
    pytest.importorskip("langgraph")
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    job = _job(tmp_path)
    digest = "c" * 64
    calls = []
    monkeypatch.setattr(lifecycle, "verify_reviewed_bundle", lambda _bundle: None)
    monkeypatch.setattr(lifecycle, "_plan", lambda _job: SimpleNamespace(digest=digest))
    monkeypatch.setattr(lifecycle.DataContract, "from_yaml", lambda _path: None)
    monkeypatch.setattr(lifecycle, "audit_manifest", lambda *_args, **_kwargs: SimpleNamespace(ok=True))
    monkeypatch.setattr(lifecycle, "_train", lambda _job, approved: calls.append(("train", approved)))

    def evaluate(_job):
        calls.append("evaluate")
        return job.output / "locked_test_report.json"

    def export(_job):
        calls.append("export")
        if not parity_passes:
            raise ValueError("Export parity failed")
        return job.output / "train" / "onnx_verification" / "report.json"

    monkeypatch.setattr(lifecycle, "_evaluate", evaluate)
    monkeypatch.setattr(lifecycle, "_check_export", export)
    graph = lifecycle.build_vision_pipeline(job, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "test-run"}}
    paused = graph.invoke({}, config=config)
    assert paused["__interrupt__"][0].value["plan_sha256"] == digest
    assert calls == []
    result = graph.invoke(Command(resume=digest if approval_matches else "wrong"), config=config)
    assert result["release_permitted"] is False
    assert result["status"] == (
        "RESEARCH_CANDIDATE" if approval_matches and parity_passes else "HOLD"
    )
    assert ("onnx_candidate" in result) == (approval_matches and parity_passes)
    expected_calls = [("train", digest), "export"] if approval_matches else []
    if approval_matches and parity_passes:
        expected_calls.append("evaluate")
    assert calls == expected_calls


def test_failed_gpu_training_holds_before_export_and_test(tmp_path, monkeypatch):
    pytest.importorskip("langgraph")
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    digest = "c" * 64
    monkeypatch.setattr(lifecycle, "verify_reviewed_bundle", lambda _bundle: None)
    monkeypatch.setattr(lifecycle, "_plan", lambda _job: SimpleNamespace(digest=digest))
    monkeypatch.setattr(lifecycle.DataContract, "from_yaml", lambda _path: None)
    monkeypatch.setattr(lifecycle, "audit_manifest", lambda *_args, **_kwargs: SimpleNamespace(ok=True))

    def train(_job, _approved):
        raise RuntimeError("CUDA was requested but is not available")

    monkeypatch.setattr(lifecycle, "_train", train)
    monkeypatch.setattr(lifecycle, "_check_export", lambda _job: pytest.fail("Export ran after failed training"))
    monkeypatch.setattr(lifecycle, "_evaluate", lambda _job: pytest.fail("Test ran after failed training"))

    graph = lifecycle.build_vision_pipeline(_job(tmp_path), checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "failed-training"}}
    paused = graph.invoke({}, config=config)
    assert paused["status"] == "AWAITING_APPROVAL"
    result = graph.invoke(Command(resume=digest), config=config)
    assert result["status"] == "HOLD"
    assert result["reason"] == "CUDA was requested but is not available"
    assert result["stages"] == ["data", "validate"]
    assert result["release_permitted"] is False


@pytest.mark.parametrize("preflight_passes", [False, True])
def test_graph_stages_verified_inputs_before_training(tmp_path, monkeypatch, preflight_passes):
    pytest.importorskip("langgraph")
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    original = _fixture(tmp_path)
    manifest = original["base"] / "manifest.csv"
    manifest.write_text(manifest.read_text().replace(
        "fixture_similarity_guard", "exploratory_similarity_guard_not_capture_independent",
    ))
    source = tmp_path / "source"
    (source / "configs").mkdir(parents=True)
    (source / "pyproject.toml").write_text("[project]\nname = 'graph-execution-fixture'\n")
    for name in ("data_contract.yaml", "kaggle_train.yaml"):
        (source / "configs" / name).write_bytes((ROOT / "configs" / name).read_bytes())
    marker = source / "src/hydroshield/marker.py"
    marker.parent.mkdir(parents=True)
    marker.write_text("# registered source\n")
    job = lifecycle.VisionJob(
        bundle=tmp_path / "reviewed",
        contract=source / "configs/data_contract.yaml",
        config=source / "configs/kaggle_train.yaml",
        authorization=tmp_path / "RUN_AUTHORIZATION.json",
        registry=tmp_path / "COLAB_INPUTS.json",
        project_archive=tmp_path / "HydroShield-project.zip",
        data_archive=tmp_path / "HydroShield-segmentation-data.zip",
        output=tmp_path / "run",
    )
    refreeze_reviewed_bundle(
        base_bundle_root=original["base"], review_csv=original["review_csv"], summary_path=original["summary"],
        decision_path=original["decision"], duplicate_review_receipt_path=original["receipt"],
        contract_path=job.contract, output_root=job.bundle,
    )
    package_project(project_root=source, output_path=job.project_archive)
    package_reviewed_bundle(bundle_root=job.bundle, output_path=job.data_archive)
    approval = {
        "authorized": True, "dataset": "mastr1325", "dataset_revision": "fixture-v1",
        "dataset_license": "CC-BY-4.0", "checkpoint": "nvidia/segformer-b0-finetuned-ade-512-512",
        "checkpoint_revision": "489d5cd81a0b59fab9b7ea758d3548ebe99677da",
        "evidence_tier": "exploratory_learnability",
        "intended_use": "noncommercial_public_research_segmentation_learnability",
        "approved_by": "Generated fixture identity", "approved_at": "2026-12-11T00:00:00Z",
        "decision_required": dict.fromkeys(REQUIRED_DECISIONS, True),
    }

    def register_authorization(payload):
        job.authorization.write_text(json.dumps(payload))
        registry = build_colab_input_registry(
            project_archive=job.project_archive, data_archive=job.data_archive, authorization_receipt=job.authorization,
        )
        write_colab_input_registry(registry, job.registry)

    register_authorization(approval | {"dataset_revision": "different"})
    with pytest.raises(ValueError, match="dataset_revision"):
        lifecycle._plan(job)
    job.registry.unlink()
    register_authorization(approval)
    marker.write_text("# updated live checkout\n")

    commands = []
    staged = execution.VisionExecution(job.output)

    def run(command, *, check, cwd, env):
        assert command[:2] == [sys.executable, "-m"]
        assert check is True
        assert cwd == staged.project
        assert env["PYTHONPATH"].split(os.pathsep) == [str(cwd / "src"), str(cwd)]
        assert (cwd / "src/hydroshield/marker.py").read_text() == "# registered source\n"
        assert staged.manifest.read_bytes() == job.manifest.read_bytes()
        assert staged.authorization.read_bytes() == job.authorization.read_bytes()
        module, *arguments = command[2:]
        commands.append((module.rsplit(".", 1)[1], arguments[0]))
        if arguments[0] == "preflight":
            assert arguments[1:] == [str(job.output / "CUDA_RESUME_PREFLIGHT.json")]
            if not preflight_passes:
                raise CalledProcessError(1, command)
        else:
            assert arguments[arguments.index("--manifest") + 1] == str(staged.manifest)
            if "--authorization" in arguments:
                assert arguments[arguments.index("--authorization") + 1] == str(staged.authorization)

    monkeypatch.setattr(device, "choose_device", lambda _device: "cuda")
    monkeypatch.setattr(execution.subprocess, "run", run)
    graph = lifecycle.build_vision_pipeline(job, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "registered-source"}}
    paused = graph.invoke({}, config=config)
    assert paused["status"] == "AWAITING_APPROVAL"
    assert not job.output.exists()
    result = graph.invoke(Command(resume=paused["plan_sha256"]), config=config)
    assert result["release_permitted"] is False
    assert commands[0] == ("colab_cuda_runtime", "preflight")
    if preflight_passes:
        assert result["status"] == "RESEARCH_CANDIDATE"
        assert commands[1:] == [
            ("train_segformer_mvp", "smoke"),
            ("train_segformer_mvp", "overfit"),
            ("train_segformer_mvp", "train"),
            ("verify_segformer_export", "--run-dir"),
            ("evaluate_segformer_candidate", "--run-dir"),
        ]
    else:
        assert result["status"] == "HOLD"
        assert result["stages"] == ["data", "validate"]
        assert len(commands) == 1


def test_satellite_branch_keeps_gpm_pixel_gap(tmp_path, monkeypatch):
    pytest.importorskip("langgraph")
    from hydroshield.pipelines import prepare_satellite_context

    receipt = tmp_path / "satellite" / "receipt.json"

    def prepare(_config, output, *, imerg_evidence=None):
        assert imerg_evidence is None
        receipt.write_text('{"status":"REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY"}')
        return {"receipt_path": str(receipt)}

    monkeypatch.setattr(prepare_satellite_context, "prepare", prepare)
    result = lifecycle.build_satellite_pipeline(
        tmp_path / "aoi.yaml", receipt.parent
    ).invoke({})
    assert result["rainfall_pixel_coverage"] is False
    assert result["receipt_path"] == str(receipt)
