from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from hydroshield.pipelines.package_colab_project import package_project


NOTEBOOK = "docs/notebooks/hydroshield_colab_archive_t4_preflight.ipynb"


@pytest.fixture
def driver():
    notebook = json.loads(Path(NOTEBOOK).read_bytes())
    code = ["".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code"]
    assert len(code) == 2
    namespace = {}
    exec(compile(code[0], NOTEBOOK, "exec"), namespace)
    compile(code[1], NOTEBOOK, "exec")
    return namespace


@pytest.fixture
def source_zip(tmp_path, driver):
    root = tmp_path / "source"
    inputs = {
        "pyproject.toml": b"[project]\nname = 'archive-fixture'\n",
        driver["LOCK_PATH"]: b"fixture lock\n",
        driver["TEST_PATH"]: b"# fixture resume check\n",
        "src/hydroshield/pipelines/colab_cuda_runtime.py": b"# fixture preflight\n",
    }
    for relative, data in inputs.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    output = tmp_path / "HydroShield-project.zip"
    receipt = package_project(project_root=root, output_path=output)
    return output.read_bytes(), receipt["archive_sha256"]


def test_zip_validation_rejects_the_wrong_archive_and_changed_member(driver, source_zip, tmp_path):
    data, digest = source_zip
    with pytest.raises(ValueError, match="selected SHA-256"):
        driver["extract_verified_project"](data, "0" * 64, tmp_path / "wrong")
    changed = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(changed, "w") as destination:
        for member in source.namelist():
            payload = source.read(member)
            if member.endswith("/pyproject.toml"):
                payload += b"# changed\n"
            destination.writestr(member, payload)
    changed_bytes = changed.getvalue()
    with pytest.raises(ValueError, match="member differs from manifest"):
        driver["extract_verified_project"](
            changed_bytes, sha256(changed_bytes).hexdigest(), tmp_path / "changed",
        )


@pytest.mark.parametrize("change_child_test_digest", [False, True])
def test_only_successful_resume_for_the_verified_zip_issues_a_receipt(
    driver, source_zip, tmp_path, monkeypatch, change_child_test_digest,
):
    commands = []

    def cuda_fixture(args, *, cwd, env, check):
        commands.append(args[3])
        assert check is True
        assert cwd.parent.parent == workspace
        assert env["PYTHONPATH"].split(driver["os"].pathsep) == [str(cwd / "src"), str(cwd)]
        assert args[2] == driver["RUNTIME_MODULE"]
        if args[3] == "provision":
            assert Path(args[4]) == cwd.parent / "venv"
            return
        assert args[3] == "preflight"
        assert args[5:] == ["--lora-rank", "8"]
        assert Path(args[0]) == cwd.parent / "venv/bin/python"
        expected_test_hash = sha256((cwd / driver["TEST_PATH"]).read_bytes()).hexdigest()
        Path(args[4]).write_text(json.dumps({
            "synthetic_resume_passed": True,
            "lora_rank": 8,
            "tested_lora_ranks": [0, 8],
            "lock_sha256": sha256((cwd / driver["LOCK_PATH"]).read_bytes()).hexdigest(),
            "test_sha256": "0" * 64 if change_child_test_digest else expected_test_hash,
            "python": "3.12.13",
            "cuda": "13.0",
            "gpu": "Tesla T4",
            "compute_capability": [7, 5],
        }))

    monkeypatch.setattr(driver["subprocess"], "run", cuda_fixture)
    workspace = tmp_path / "runtime"
    workspace.mkdir()
    data, digest = source_zip
    output = tmp_path / "receipt.json"
    run = driver["run_archive_preflight"]

    if change_child_test_digest:
        with pytest.raises(ValueError, match="CUDA receipt differs"):
            run(data, digest, workspace=workspace, output=output)
        assert not output.exists()
    else:
        receipt = run(data, digest, workspace=workspace, output=output)
        assert receipt == json.loads(output.read_bytes())
        assert receipt["project_sha256"] == digest
        assert receipt["project_file_count"] == 4
        assert receipt["preflight"]["tested_lora_ranks"] == [0, 8]
        assert receipt["mastr_training_started"] is False
        original = output.read_bytes()
        with pytest.raises(FileExistsError, match="already exists"):
            run(data, digest, workspace=workspace, output=output)
        assert output.read_bytes() == original
    assert commands == ["provision", "preflight"]
    assert list(workspace.iterdir()) == []


def test_downloaded_t4_receipt_requires_the_exact_archive_and_runtime(tmp_path):
    from hydroshield.cli.verify_colab_preflight import verify_receipt
    from hydroshield.pipelines.colab_cuda_runtime import CUDA_TEST, LOCK_FILE, PROJECT_ROOT, locked_versions

    source = tmp_path / "source"
    lock = source / LOCK_FILE.relative_to(PROJECT_ROOT)
    lock.parent.mkdir(parents=True)
    lock.write_bytes(LOCK_FILE.read_bytes())
    test = source / CUDA_TEST
    test.parent.mkdir()
    test.write_text("# generated-only fixture\n")
    (source / "pyproject.toml").write_text("[project]\nname = 'archive-fixture'\n")
    archive = tmp_path / "HydroShield-project.zip"
    package = package_project(project_root=source, output_path=archive)
    (tmp_path / "PROJECT_PACKAGE.json").write_text(json.dumps({
        **package, "schema_version": 1, "archive": archive.name,
    }))
    pins = locked_versions(lock)
    receipt = tmp_path / "downloaded-receipt.json"
    runtime = {
        "synthetic_resume_passed": True,
        "lora_rank": 8,
        "tested_lora_ranks": [0, 8],
        "lock_sha256": sha256(lock.read_bytes()).hexdigest(),
        "test_sha256": sha256(test.read_bytes()).hexdigest(),
        "python": "3.12.13",
        "torch": pins["torch"],
        "torchvision": pins["torchvision"],
        "cuda": "13.0",
        "cudnn": 92400,
        "gpu": "Tesla T4",
        "compute_capability": [7, 5],
        "vram_gib": 14.56,
    }
    original = {
        "project_sha256": package["archive_sha256"],
        "project_file_count": package["file_count"],
        "preflight": runtime,
        "mastr_training_started": False,
        "recorded_at_utc": "2026-12-11T10:00:00Z",
        "observation_source": "Project archive verified and its CUDA preflight exited successfully",
        "evidence_class": "generated_image_resume_only",
    }
    receipt.write_text(json.dumps(original))
    assert verify_receipt(tmp_path, receipt) == {
        "status": "RECEIPT_MATCHES_PREPARED_ARCHIVE",
        "project_sha256": package["archive_sha256"],
        "t4_receipt_sha256": sha256(receipt.read_bytes()).hexdigest(),
        "evidence_class": "generated_image_resume_only",
        "training_permitted": False,
    }
    for field, value in (
        ("torch", "2.14.1"), ("tested_lora_ranks", [8]), ("gpu", "A100"),
        ("synthetic_resume_passed", False), ("synthetic_resume_passed", 1),
        ("lock_sha256", "1" * 64), ("test_sha256", "2" * 64),
    ):
        receipt.write_text(json.dumps(original | {"preflight": runtime | {field: value}}))
        with pytest.raises(ValueError, match=field):
            verify_receipt(tmp_path, receipt)
    for field, value, expected in (
        ("project_sha256", "3" * 64, "different project ZIP"),
        ("project_file_count", 1, "incorrect project ZIP file count"),
        ("mastr_training_started", True, "mastr_training_started"),
        ("mastr_training_started", 0, "mastr_training_started"),
    ):
        receipt.write_text(json.dumps(original | {field: value}))
        with pytest.raises(ValueError, match=expected):
            verify_receipt(tmp_path, receipt)
    with archive.open("ab") as stream:
        stream.write(b"additional bytes")
    with pytest.raises(ValueError, match="differs from the prepared archive record"):
        verify_receipt(tmp_path, receipt)
