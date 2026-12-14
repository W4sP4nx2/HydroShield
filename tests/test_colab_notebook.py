from __future__ import annotations

from hashlib import sha256
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from hydroshield.colab_handoff import build_colab_input_registry
from hydroshield.pipelines import colab_cuda_runtime
from hydroshield.pipelines.colab_cuda_runtime import bind_training_config, verify_run_inputs
from hydroshield.pipelines.train_segformer_mvp import TrainSettings
from hydroshield.run_authorization import REQUIRED_FIELDS


@pytest.mark.parametrize("pip_available", [True, False])
def test_colab_provision_bootstraps_missing_venv_pip(tmp_path, monkeypatch, pip_available):
    from types import SimpleNamespace
    from hydroshield.pipelines import colab_cuda_runtime as runtime

    python = tmp_path / "bin/python"
    python.parent.mkdir()
    python.touch()
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(
            returncode=0 if pip_available or command[-1] != "--version" else 1
        )

    monkeypatch.setattr(runtime, "_require_colab_profile", lambda: None)
    monkeypatch.setattr(runtime.subprocess, "run", run)
    runtime.provision(tmp_path)
    bootstrap = [runtime.sys.executable, "-m", "pip", "--python", str(python), "install", "pip"]
    assert (bootstrap in calls) is not pip_available
    assert any("--require-hashes" in command for command in calls)
    assert calls[-1][-1] == "check"


def test_colab_tpu_notebook_is_valid_and_cells_compile() -> None:
    path = Path("docs/notebooks/archive/hydroshield_colab_tpu.ipynb")
    notebook = json.loads(path.read_text(encoding="utf-8"))
    assert notebook["nbformat"] == 4
    assert notebook["metadata"]["accelerator"] == "TPU"
    source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
    assert "water_potability.csv" in source
    assert "torch_xla" not in source
    assert "torch_tpu" in source
    assert "hydroshield.pipelines.train_segformer_tpu" in source
    assert "preprocess_check" in source
    for index, cell in enumerate(notebook["cells"]):
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), f"cell-{index}", "exec")


def _load_and_compile_notebook(path: Path) -> tuple[dict, str]:
    notebook = json.loads(path.read_text(encoding="utf-8"))
    assert notebook["nbformat"] == 4
    source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])
    for index, cell in enumerate(notebook["cells"]):
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), f"{path.name}-cell-{index}", "exec")
    return notebook, source


@pytest.fixture
def colab_inputs(tmp_path):
    root = tmp_path / "input"
    root.mkdir()
    paths = (
        root / "COLAB_INPUTS.json",
        root / "HydroShield-project.zip",
        root / "HydroShield-segmentation-data.zip",
        root / "RUN_AUTHORIZATION.json",
    )
    registry, project, data, authorization = paths
    with ZipFile(project, "w") as archive:
        archive.writestr("checkout/pyproject.toml", "[project]\nname = 'fixture'\n")
        archive.writestr("checkout/src/hydroshield/old_revision.py", "# old module")
        archive.writestr("checkout/docs/notebooks/requirements-colab-cu130.lock.txt", "# fixture")
    with ZipFile(data, "w") as archive:
        archive.writestr("manifest.csv", "sample_id\nfixture\n")
    authorization.write_text(json.dumps(
        {**dict.fromkeys(REQUIRED_FIELDS, "fixture"), "authorized": True}
    ))

    def register():
        payload = build_colab_input_registry(
            project_archive=project, data_archive=data, authorization_receipt=authorization,
        )
        registry.write_text(payload.model_dump_json())
        return {item.name: sha256(item.read_bytes()).hexdigest() for item in paths[1:]}

    return paths, register


def test_colab_reattachment_uses_one_verified_snapshot(colab_inputs, tmp_path, monkeypatch):
    paths, register = colab_inputs
    register()
    notebook, _ = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb")
    )
    namespace = {}
    exec("".join(notebook["cells"][1]["source"]), namespace)
    calls = []
    monkeypatch.setenv("PYTHONPATH", "")
    namespace.update(
        INPUT_MODE="browser_upload", OUTPUT_MODE="local", PERSIST_BROWSER_INPUTS_TO_DRIVE=False,
        LOCAL_INPUT=paths[0].parent, LOCAL_ROOT=tmp_path / "local",
        subprocess=SimpleNamespace(run=lambda *args, **kwargs: calls.append(args[0])),
    )
    attach = "".join(notebook["cells"][3]["source"])
    exec(attach, namespace)
    old_root = namespace["REPO_ROOT"]
    old_sha256 = namespace["input_hashes"][paths[1].name]
    assert (old_root / "src/hydroshield/old_revision.py").is_file()

    with ZipFile(paths[1], "w") as archive:
        archive.writestr("checkout/pyproject.toml", "[project]\nname = 'fixture-updated'\n")
        archive.writestr("checkout/src/hydroshield/new_revision.py", "# new module")
        archive.writestr("checkout/docs/notebooks/requirements-colab-cu130.lock.txt", "# fixture")
    assert sha256(namespace["REPO_ARCHIVE"].read_bytes()).hexdigest() == old_sha256
    register()
    namespace["CUDA_PREFLIGHT_PASSED"] = True
    exec(attach, namespace)
    new_root = namespace["REPO_ROOT"]
    assert new_root != old_root
    assert not (new_root / "src/hydroshield/old_revision.py").exists()
    assert (new_root / "src/hydroshield/new_revision.py").is_file()
    assert namespace["CUDA_PREFLIGHT_PASSED"] is False
    assert len(calls) == 2
    namespace["ATTACHMENT"].cleanup()


@pytest.mark.parametrize(
    ("stage", "reviewed", "build"),
    [
        ("RUN_SMOKE", False, False),
        ("RUN_OVERFIT", True, False),
        ("RUN_TRAIN", True, False),
        ("RUN_LOCKED_TEST_AND_VERIFY_EXPORT", True, False),
        ("RUN_TRAIN", False, False),
        ("RUN_TRAIN", True, True),
    ],
)
def test_notebook_preparation_uses_refreeze_receipts_during_execution(
    tmp_path, stage, reviewed, build,
):
    notebook, _ = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb")
    )
    source = next(
        "".join(cell["source"]) for cell in notebook["cells"]
        if cell["cell_type"] == "code" and "AUDITED_EXECUTION =" in "".join(cell["source"])
    )
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    manifest = bundle / "manifest.csv"
    manifest.write_text("fixture\n")
    (bundle / "EXPERIMENT_SCOPE.json").write_text(json.dumps({
        "evidence_tier": "exploratory_learnability", "generalization_claim_allowed": False,
    }))
    report = bundle / "vision_eda/VISION_EDA.json"
    if reviewed:
        (bundle / "POST_REVIEW_REFREEZE.json").touch()
        (bundle / "manifest_audit.json").touch()
        report.parent.mkdir()
        report.write_text(json.dumps({
            "learnability_data_gate_passed": True,
            "manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
        }))

    calls = []

    def run_project(module, action, *args):
        calls.append((module, action))
        if action == "bind-training-config":
            Path(args[1]).write_text("lora_rank: 8\n")

    run_state = {
        "LOCAL_DATA": bundle, "REPO_ROOT": tmp_path, "OUTPUT_ROOT": tmp_path,
        "selected_output_root": lambda: tmp_path,
        "CUDA_RUNTIME_MODULE": "runtime", "AUTHORIZATION_RECEIPT": tmp_path / "authority",
        "BUILD_MANIFEST_FROM_INDEX": build, "LORA_RANK": 8, "run_project": run_project,
        "hashlib": hashlib, "json": json,
        "EXPERIMENT_MODE": "exploratory_learnability",
        **{name: name == stage for name in (
            "RUN_SMOKE", "RUN_OVERFIT", "RUN_TRAIN", "RUN_LOCKED_TEST_AND_VERIFY_EXPORT",
        )},
    }
    if build or (stage == "RUN_TRAIN" and not reviewed):
        with pytest.raises(RuntimeError, match="separate run|verified post-review refreeze"):
            exec(source, run_state)
    else:
        exec(source, run_state)
        assert run_state["VISION_EDA_REPORT"] == (report if reviewed else None)
    expected = [] if build else [
        ("runtime", "bind-training-config"), ("runtime", "verify-manifest"),
    ]
    if reviewed and not build:
        expected.append(("runtime", "verify-reviewed-bundle"))
    assert calls == expected


def test_colab_gpu_segmentation_notebook_is_fail_closed_and_thin() -> None:
    notebook, source = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb")
    )
    assert notebook["metadata"]["accelerator"] == "GPU"
    runtime_source = Path("src/hydroshield/pipelines/colab_cuda_runtime.py").read_text()
    assert "torch.cuda.is_available()" in runtime_source
    assert "[TRAIN_PYTHON, '-m', module, *args]" in source
    assert "--require-hashes" in runtime_source
    assert "requirements-colab-cu130.lock.txt" in source
    assert "if not CUDA_PREFLIGHT_PASSED:" in source
    assert "run_project(CUDA_RUNTIME_MODULE, 'preflight'" in source
    assert "run_project(CUDA_RUNTIME_MODULE, 'verify-reviewed-bundle'" in source
    assert "import torch" not in source
    assert "import pandas" not in source
    assert "drive.mount('/content/drive')" in source
    assert "INPUT_MODE = 'drive'" in source
    assert "OUTPUT_MODE = 'drive'" in source
    assert "RUN_NAME = 'mastr1325-segformer-b0-lora8-exploratory-v1'" in source
    assert "LORA_RANK = 8" in source
    assert "RESUME_TRAINING = False" in source
    assert "'bind-training-config'" in source
    assert "OUTPUT_ROOT = selected_output_root()" in source
    assert "return DRIVE_ROOT / 'runs' / RUN_NAME" in source
    assert "PERSIST_BROWSER_INPUTS_TO_DRIVE = True" in source
    assert "shutil.copy2(LOCAL_INPUT / name, persistent_input / name)" in source
    assert "browser_upload" in source
    assert "files.upload()" in source
    assert "required_input_names.issubset(staged_names)" in source
    assert "LOCAL_INPUT = Path('/content')" in source
    assert "HydroShield-project.zip" in source
    assert "HydroShield-segmentation-data.zip" in source
    assert "COLAB_INPUTS.json" in source
    assert "registered_hashes" in source
    assert "Colab input hash mismatch; stop before extraction" in source
    assert "verify_colab_input_hashes" in runtime_source
    assert "Pydantic-validated Colab input registry check failed" in runtime_source
    assert "RUN_AUTOLABELER_REVIEW = False" in source
    assert "EXPERIMENT_MODE = 'exploratory_learnability'" in source
    assert "BUILD_MANIFEST_FROM_INDEX = False" in source
    assert "RUN_SMOKE = False" in source
    assert "RUN_OVERFIT = False" in source
    assert "RUN_TRAIN = False" in source
    assert "RUN_LOCKED_TEST_AND_VERIFY_EXPORT = False" in source
    assert "hydroshield.pipelines.verify_segformer_export" in source
    assert "Gradient runs require OUTPUT_MODE=drive" in source
    assert "DOWNLOAD_BROWSER_OUTPUTS = False" in source
    assert "HydroShield-segformer-results" in source
    assert "RUN_AUTHORIZATION.json" in source
    assert "validate_run_authorization" in runtime_source
    assert "REQUIRED_FIELDS" in runtime_source
    assert "DATA_READINESS.json" in source
    assert "EXPERIMENT_SCOPE.json" in source
    assert "generalization_training_ready" in source
    assert "generalization_claim_allowed" in source
    assert "candidate_revision" in runtime_source
    assert "external_receipt_required" in runtime_source
    assert "Authorization receipt does not match the configured checkpoint" in runtime_source
    assert "Manifest authority values are ambiguous" in runtime_source
    assert "hydroshield.autolabeler_review" in source
    assert "hydroshield.pipelines.build_vision_eda" in source
    assert "VISION_EDA.json" in source
    assert "learnability_data_gate_passed" in source
    assert "hydroshield.pipelines.train_segformer_mvp" in source
    assert "--overfit-report" in source
    assert "--authorization" in source
    assert "--checkpoint-dir" in source
    assert "--resume" in source
    assert "AutoLabeler is a whole-image classifier" in source
    assert "cannot establish drinking-water safety" in source
    assert "torch.nn" not in source
    assert "torch.optim" not in source


def test_training_config_binds_one_algorithm_to_the_run_directory(tmp_path):
    profile = Path("configs/kaggle_train.yaml")
    full = tmp_path / "full/training_config.yaml"
    lora = tmp_path / "lora/training_config.yaml"
    bind_training_config(profile, full, 0)
    assert TrainSettings.from_yaml(full, "warm_training").lora_rank == 0
    bind_training_config(profile, lora, 8)
    assert lora.read_bytes() == profile.read_bytes()
    selected_bytes = lora.read_bytes()
    bind_training_config(profile, lora, 8)
    assert TrainSettings.from_yaml(lora, "overfit_gate").lora_rank == 8
    assert TrainSettings.from_yaml(lora, "warm_training").lora_rank == 8
    with pytest.raises(ValueError, match="different bound training profile"):
        bind_training_config(profile, lora, 0)
    assert lora.read_bytes() == selected_bytes



@pytest.mark.parametrize(
    ("switches", "error"),
    [
        ({"RUN_OVERFIT": True, "RUN_TRAIN": True}, "Enable only one"),
        ({"RESUME_TRAINING": True}, "Resume requires"),
    ],
)
def test_colab_rejects_conflicting_stages_before_execution(switches, error):
    notebook, _ = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb")
    )
    namespace = {}
    exec("".join(notebook["cells"][1]["source"]), namespace)
    namespace.update(switches)
    gate = "".join(notebook["cells"][11]["source"])
    with pytest.raises(ValueError, match=error):
        exec(gate, namespace)


@pytest.mark.parametrize("change", ["project", "data", "authorization", "rank"])
def test_colab_run_binding_rejects_replacement_inputs(colab_inputs, tmp_path, change):
    paths, register = colab_inputs
    run_dir = tmp_path / "run"
    original = register()
    verify_run_inputs(*paths, run_dir=run_dir, rank=8, attached_sha256=original)
    binding = run_dir / "RUN_INPUTS.json"
    receipt = binding.read_bytes()
    assert json.loads(receipt) == {
        "schema_version": 1, "input_sha256": original, "lora_rank": 8,
    }
    verify_run_inputs(*paths, run_dir=run_dir, rank=8, attached_sha256=original, check_only=True)

    if change == "project" or change == "data":
        replacement = paths[1 if change == "project" else 2]
        with ZipFile(replacement, "a") as archive:
            archive.writestr("new-version.txt", "updated")
    elif change == "authorization":
        payload = json.loads(paths[3].read_bytes())
        paths[3].write_text(json.dumps(payload | {"approved_by": "updated-reviewer"}))
    updated = register()
    for check_only in (False, True):
        with pytest.raises(RuntimeError, match="different Colab inputs or LoRA rank"):
            verify_run_inputs(
                *paths, run_dir=run_dir, rank=0 if change == "rank" else 8,
                attached_sha256=updated, check_only=check_only,
            )
    assert binding.read_bytes() == receipt


def test_colab_run_binding_rejects_mixed_attachment_and_unbound_checkpoints(colab_inputs, tmp_path):
    paths, register = colab_inputs
    hashes = register()
    run_dir = tmp_path / "run"
    different = hashes | {paths[1].name: "0" * 64}
    with pytest.raises(RuntimeError, match="differ from the extracted attachment"):
        verify_run_inputs(*paths, run_dir=run_dir, rank=8, attached_sha256=different)
    with pytest.raises(ValueError, match="0 through 31"):
        verify_run_inputs(*paths, run_dir=run_dir, rank=32, attached_sha256=hashes)
    assert not run_dir.exists()
    with pytest.raises(RuntimeError, match="no input binding"):
        verify_run_inputs(*paths, run_dir=run_dir, rank=8, attached_sha256=hashes, check_only=True)
    checkpoints = run_dir / "checkpoints" / "overfit"
    checkpoints.mkdir(parents=True)
    (checkpoints / "latest.pt").touch()
    with pytest.raises(RuntimeError, match="Existing model outputs have no bound Colab inputs"):
        verify_run_inputs(*paths, run_dir=run_dir, rank=8, attached_sha256=hashes)
    assert not (run_dir / "RUN_INPUTS.json").exists()


def test_colab_overfit_checkpoint_requires_explicit_resume(tmp_path, colab_inputs, monkeypatch):
    notebook, _ = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_colab_gpu_segmentation.ipynb")
    )
    namespace = {}
    exec("".join(notebook["cells"][1]["source"]), namespace)
    paths, register = colab_inputs
    hashes = register()
    namespace.update(DRIVE_ROOT=tmp_path, RUN_NAME="fixture", OUTPUT_MODE="drive")
    run_dir = namespace["selected_output_root"]()
    verify_run_inputs(*paths, run_dir=run_dir, rank=8, attached_sha256=hashes)
    config = run_dir / "training_config.yaml"
    config.write_text("training: {lora_rank: 8}", encoding="utf-8")
    eda = tmp_path / "VISION_EDA.json"
    eda.write_text(json.dumps({"learnability_data_gate_passed": True, "manifest_sha256": "fixture"}))
    checkpoints = run_dir / "checkpoints" / "overfit"
    checkpoints.mkdir(parents=True)
    (checkpoints / "latest.pt").touch()
    calls = []

    def run_project(module, action, *args):
        calls.append((module, action, *args))
        if action == "verify-run-inputs":
            with monkeypatch.context() as patch:
                patch.setattr(colab_cuda_runtime.sys, "argv", [module, action, *args])
                colab_cuda_runtime.main()

    namespace.update(
        RUN_OVERFIT=True,
        CUDA_PREFLIGHT_PASSED=True,
        CUDA_PREFLIGHT_RANK=8,
        BOUND_LORA_RANK=8,
        BOUND_TRAINING_CONFIG_SHA256=sha256(config.read_bytes()).hexdigest(),
        VISION_EDA_REPORT=eda,
        manifest_sha256="fixture",
        MANIFEST=tmp_path / "manifest.csv",
        CONTRACT=tmp_path / "contract.yaml",
        CONFIG=config,
        INPUT_REGISTRY=paths[0], REPO_ARCHIVE=paths[1], DATA_ARCHIVE=paths[2],
        AUTHORIZATION_RECEIPT=paths[3], input_hashes=hashes,
        OUTPUT_ROOT=run_dir,
        CUDA_RUNTIME_MODULE="hydroshield.pipelines.colab_cuda_runtime",
        run_project=run_project,
    )
    gate = "".join(notebook["cells"][11]["source"])
    namespace["LORA_RANK"] = 0
    with pytest.raises(RuntimeError, match="selected LoRA rank"):
        exec(gate, namespace)
    namespace["LORA_RANK"] = 8
    config.write_text("training: {lora_rank: 2}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="training configuration changed"):
        exec(gate, namespace)
    config.write_text("training: {lora_rank: 8}", encoding="utf-8")
    with pytest.raises(FileExistsError, match="already has a checkpoint"):
        exec(gate, namespace)
    assert [call[1] for call in calls] == ["verify-run-inputs", "verify-reviewed-bundle"]

    calls.clear()
    namespace["RESUME_TRAINING"] = True
    exec(gate, namespace)
    assert [call[1] for call in calls] == ["verify-run-inputs", "verify-reviewed-bundle", "overfit"]
    assert calls[-1][-3:] == ("--checkpoint-dir", str(checkpoints), "--resume")

    for setting, value in (("RUN_NAME", "another-run"), ("OUTPUT_MODE", "local")):
        prior = namespace[setting]
        namespace[setting] = value
        calls.clear()
        with pytest.raises(RuntimeError, match="output selection changed"):
            exec(gate, namespace)
        assert calls == []
        namespace[setting] = prior

    with ZipFile(paths[1], "a") as archive:
        archive.writestr("replacement.txt", "updated source")
    namespace["input_hashes"] = register()
    for cell_index in (5, 11):
        calls.clear()
        with pytest.raises(RuntimeError, match="different Colab inputs or LoRA rank"):
            exec("".join(notebook["cells"][cell_index]["source"]), namespace)
        assert [call[1] for call in calls] == ["verify-run-inputs"]
        namespace["CUDA_PREFLIGHT_PASSED"] = True


def test_t4_preflight_binds_resume_selection_to_receipt(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace
    from hydroshield.pipelines import colab_cuda_runtime as runtime

    pins = {"torch": "2.14.1+cu130", "torchvision": "0.29.1+cu130"}
    torch = SimpleNamespace(
        __version__=pins["torch"],
        version=SimpleNamespace(cuda="13.0"),
        cuda=SimpleNamespace(
            is_available=lambda: True,
            device_count=lambda: 1,
            get_device_properties=lambda _: SimpleNamespace(
                name="Tesla T4", major=7, minor=5, total_memory=15 * 2**30,
            ),
        ),
        backends=SimpleNamespace(
            cudnn=SimpleNamespace(is_available=lambda: True, version=lambda: 9300),
        ),
    )
    monkeypatch.setitem(runtime.sys.modules, "torch", torch)
    monkeypatch.setitem(runtime.sys.modules, "torchvision", SimpleNamespace(__version__=pins["torchvision"]))
    monkeypatch.setattr(runtime, "_require_colab_profile", lambda: None)
    monkeypatch.setattr(runtime.sys, "prefix", "/fixture/venv")
    monkeypatch.setattr(runtime, "locked_versions", lambda _: pins)
    monkeypatch.setattr(runtime, "version", pins.__getitem__)
    requests = []

    def run(command, *, cwd, env, check):
        assert command[-1] == runtime.CUDA_TEST and cwd == runtime.PROJECT_ROOT and check
        requests.append((env["HYDROSHIELD_TEST_CUDA"], env[runtime.CUDA_RESUME_RANK_ENV]))

    monkeypatch.setattr(runtime.subprocess, "run", run)
    output = tmp_path / "preflight.json"
    runtime.preflight(output)
    assert requests == [("1", "8")]
    receipt = json.loads(output.read_text())
    assert receipt["synthetic_resume_passed"] is True
    assert receipt["lora_rank"] == 8
    assert receipt["tested_lora_ranks"] == [0, 8]
    assert receipt["test_sha256"] == sha256((runtime.PROJECT_ROOT / runtime.CUDA_TEST).read_bytes()).hexdigest()

    runtime.preflight(output, lora_rank=0)
    assert requests[-1] == ("1", "0")
    assert json.loads(output.read_text())["tested_lora_ranks"] == [0]
    with pytest.raises(ValueError, match="LoRA rank"):
        runtime.preflight(output, lora_rank=32)
    assert requests == [("1", "8"), ("1", "0")]


def test_colab_lock_pins_cuda_wheel_urls_and_hashes() -> None:
    from hydroshield.pipelines.colab_cuda_runtime import LOCK_FILE, locked_versions

    pins = locked_versions(LOCK_FILE)
    assert pins["torch"] == "2.14.1+cu130"
    assert pins["torchvision"] == "0.29.1+cu130"
    assert "nvidia-cudnn-cu13" in pins
    assert "pytest" in pins
    entries = LOCK_FILE.read_text(encoding="utf-8").splitlines()
    for name in ("torch", "torchvision"):
        index = next(i for i, line in enumerate(entries) if line.startswith(f"{name} @ "))
        url = entries[index].split()[2]
        assert "cu130-cp312-cp312-manylinux_2_28_x86_64.whl" in url
        digest = url.split("#sha256=")[1]
        assert len(digest) == 64
        assert any(line.strip().startswith(f"--hash=sha256:{digest}") for line in entries[index + 1:] if line.startswith(" "))


def test_water_quality_notebook_uses_local_verified_bundle_and_cpu() -> None:
    notebook, source = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_water_quality_mvp.ipynb")
    )
    assert "accelerator" not in notebook["metadata"]
    assert "artifact_manifest.json" in source
    assert "path.parents[1]" in source
    assert "exploratory_fold" in source
    assert "pairplot" in source
    assert "GPU is not justified" in source


def test_llm_notebook_keeps_training_gated_and_ollama_out_of_training() -> None:
    notebook, source = _load_and_compile_notebook(
        Path("docs/notebooks/archive/hydroshield_llm_qlora_colab.ipynb")
    )
    assert notebook["metadata"]["accelerator"] == "GPU"
    assert "RUN_STAGE_1 = False" in source
    assert "RUN_STAGE_2 = False" in source
    assert "RUN_MERGE_AND_GGUF = False" in source
    assert "adapter_model.safetensors" in source
    assert "convert_hf_to_gguf.py" in source
    assert "Ollama is the serving layer only" in source


def test_tensorflow_nvidia_notebook_is_gated_and_thin() -> None:
    notebook, source = _load_and_compile_notebook(
        Path("docs/notebooks/archive/hydroshield_tensorflow_nvidia_gpu.ipynb")
    )
    assert notebook["metadata"]["accelerator"] == "GPU"
    assert "tf.config.list_physical_devices('GPU')" in source
    assert "ENABLE_RAPIDS_TABULAR = False" in source
    assert "run_line_magic('load_ext', 'cudf.pandas')" in source
    assert "run_line_magic('load_ext', 'cuml.accel')" in source
    assert "XGBOOST_CUDA_PARAMS = {'device': 'cuda', 'tree_method': 'hist'}" in source
    assert "RUN_SMOKE = False" in source
    assert "RUN_OVERFIT = False" in source
    assert "RUN_WARM_TRAIN = False" in source
    assert "hydroshield.pipelines.train_tensorflow_mvp" in source
    assert "manifest.csv" in source
    assert "/content/hydroshield-data" in source
    assert "drive.mount('/content/drive')" in source
    assert "BUILD_MANIFEST_FROM_INDEX = False" in source
    assert "sample_index.csv" in source
    assert "SOURCE_RECEIPT.json" in source
    assert "'build-indexed'" in source
    assert "--checkpoint-dir" in source
    assert "MobileNetV2" in source
    assert "learning_curve.csv" in source
    assert "candidate.keras" in source
    assert "does not deploy" in source
    assert "hydroshield.evaluation.thesis_contract" not in source


def test_staged_water_risk_notebook_keeps_sources_separate_and_rag_gated() -> None:
    notebook, source = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_staged_water_risk_mvp.ipynb")
    )
    assert "accelerator" not in notebook["metadata"]
    assert "EvidenceSource.CAMERA" in source
    assert "EvidenceSource.IOT" in source
    assert "EvidenceSource.SCADA" in source
    assert "EvidenceSource.CLIMATE" in source
    assert "EvidenceSource.LABORATORY" in source
    assert "false_reviews_per_station_day" in source
    assert "acknowledgement_time_summary" in source
    assert "CaseKind.WATER_QUALITY_INCIDENT" in source
    assert "vision_context_status" in source
    assert "incident_evidence_status" in source
    assert "RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED" in source
    assert "build_native_case_operation" in source
    assert "does not mutate a Native database" in source


def test_pretraining_multi_agent_notebook_is_offline_and_fail_closed() -> None:
    notebook, source = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_pretraining_multi_agent.ipynb")
    )
    assert "accelerator" not in notebook["metadata"]
    assert "run_pretraining_review" in source
    assert "Managing-Multi-Agent-Teams/tree/04dac95" in source
    assert "google-adk==2.15.1" in source
    assert "google-genai==3.6.1" in source
    assert "ENABLE_GOOGLE_ADK = False" in source
    assert "ENABLE_GEMINI_REVIEW = False" in source
    assert "build_pretraining_equation_receipt" in source
    assert "build_advisory_packet" in source
    assert "gemini_environment_status" in source
    assert "FIXTURE_PASS" in source
    assert "READY_FOR_HUMAN_APPROVAL" in source
    assert "training_permitted is False" in source
    assert "W3C WAI complex-images pattern" in source


def test_pretraining_multi_agent_notebook_executes_without_provider_call() -> None:
    notebook, _ = _load_and_compile_notebook(
        Path("docs/notebooks/hydroshield_pretraining_multi_agent.ipynb")
    )
    namespace: dict[str, object] = {"__name__": "__notebook_test__"}
    for index, cell in enumerate(notebook["cells"]):
        if cell["cell_type"] == "code":
            source = "".join(cell["source"])
            exec(
                compile(source, f"pretraining-notebook-cell-{index}", "exec"),
                namespace,
            )
    assert namespace["ENABLE_GOOGLE_ADK"] is False
    assert namespace["ENABLE_GEMINI_REVIEW"] is False


def test_tensorflow_notebook_exposes_checkout_to_child_commands(
    tmp_path, monkeypatch
) -> None:
    """A clean Colab child must import from the attached checkout, not an editable install."""
    import ast
    import os
    import subprocess
    import sys

    notebook = json.loads(
        Path(
            "docs/notebooks/archive/hydroshield_tensorflow_nvidia_gpu.ipynb"
        ).read_text()
    )
    sources = ["".join(cell.get("source", [])) for cell in notebook["cells"]]
    setup = next(source for source in sources if "sys.path[:0]" in source)
    tree = ast.parse(setup)
    assignments = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Subscript)
            and isinstance(target.value, ast.Attribute)
            and isinstance(target.value.value, ast.Name)
            and target.value.value.id == "os"
            and target.value.attr == "environ"
            and isinstance(target.slice, ast.Constant)
            and target.slice.value == "PYTHONPATH"
            for target in node.targets
        )
    ]
    assert len(assignments) == 1
    package = tmp_path / "checkout" / "src" / "hydroshield"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "manifest.py").write_text("MARKER = 'attached-checkout'\n")
    monkeypatch.delenv("PYTHONPATH", raising=False)
    namespace = {"os": os, "REPO_ROOT": tmp_path / "checkout"}
    exec(
        compile(ast.Module(body=assignments, type_ignores=[]), "setup", "exec"),
        namespace,
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from hydroshield.manifest import MARKER; print(MARKER)",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "attached-checkout"


def test_tensorflow_notebook_requires_matching_passed_overfit_before_warm_training(
    tmp_path,
) -> None:
    import hashlib
    import sys
    from types import SimpleNamespace
    import pytest

    notebook = json.loads(
        Path(
            "docs/notebooks/archive/hydroshield_tensorflow_nvidia_gpu.ipynb"
        ).read_text()
    )
    source = next(
        "".join(cell.get("source", []))
        for cell in notebook["cells"]
        if "RUN_WARM_TRAIN = False" in "".join(cell.get("source", []))
    ).replace("RUN_WARM_TRAIN = False", "RUN_WARM_TRAIN = True")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("sample_id\nexample\n")
    calls = []
    namespace = {
        "sys": sys,
        "json": json,
        "subprocess": SimpleNamespace(run=lambda *args, **kwargs: calls.append(args)),
        "MANIFEST": manifest,
        "CONTRACT": tmp_path / "contract.yaml",
        "CONFIG": tmp_path / "config.yaml",
        "CHECKPOINT_DIR": tmp_path / "checkpoints",
        "WORK": tmp_path,
        "REPO_ROOT": tmp_path,
    }
    code = compile(source, "training-gate", "exec")
    with pytest.raises(RuntimeError, match="overfit gate"):
        exec(code, namespace)
    overfit = tmp_path / "overfit"
    overfit.mkdir()
    report = overfit / "training_report.json"
    report.write_text(
        json.dumps(
            {"mode": "overfit", "overfit_gate_passed": True, "manifest_sha256": "wrong"}
        )
    )
    with pytest.raises(RuntimeError, match="different manifest"):
        exec(code, namespace)
    assert not calls
    report.write_text(
        json.dumps(
            {
                "mode": "overfit",
                "overfit_gate_passed": True,
                "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            }
        )
    )
    exec(code, namespace)
    assert len(calls) == 1 and "train" in calls[0][0]
