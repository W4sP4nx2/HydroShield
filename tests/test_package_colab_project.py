import json
from pathlib import Path
from zipfile import ZipFile

from hydroshield.pipelines.package_colab_project import package_project


def test_packager_keeps_source_and_rejects_secrets_and_generated_data(
    tmp_path: Path,
) -> None:
    project = tmp_path / "HydroShield"
    (project / "src").mkdir(parents=True)
    (project / "data/raw").mkdir(parents=True)
    (project / "artifacts").mkdir()
    (project / "outputs").mkdir()
    (project / "configs").mkdir()
    (project / ".uv-cache").mkdir()
    (project / ".venv").mkdir()
    (project / "backend/.aura").mkdir(parents=True)
    (project / "docs/notebooks/archive").mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname='fixture'\n")
    (project / "src/main.py").write_text("VALUE = 1\n")
    machine_files = (
        "configs/token_registry.json", "src/main.py.orig", "src/main.py~", "src/run.log",
        "src/local.sqlite3", "src/checkpoint.safetensors", "src/export.onnx",
    )
    for name in machine_files:
        (project / name).write_text("generated fixture data\n")
    (project / ".env.example").write_text("TOKEN=\n")
    (project / ".env").write_text("TOKEN=secret\n")
    (project / "data/raw/private.csv").write_text("secret\n")
    (project / "artifacts/model.onnx").write_bytes(b"model")
    (project / "outputs/intake-reply.csv").write_text("synthetic controlled output\n")
    outside = tmp_path / "local-record.txt"
    outside.write_text("synthetic outside content\n")
    (project / "src/linked-record.txt").symlink_to(outside)
    (project / "src/linked-folder").symlink_to(project / "outputs", target_is_directory=True)
    (project / ".uv-cache/CACHEDIR.TAG").write_text("Signature: fixture\n")
    (project / ".venv/python").write_bytes(b"python")
    (project / "backend/.aura/log.json").write_text("{}\n")
    (project / "docs/notebooks/archive/retired.ipynb").write_text("{}\n")
    output = tmp_path / "HydroShield-project.zip"

    summary = package_project(project_root=project, output_path=output)

    with ZipFile(output) as archive:
        names = set(archive.namelist())
        assert "HydroShield/src/main.py" in names
        assert "HydroShield/.env.example" in names
        assert "HydroShield/.env" not in names
        assert names.isdisjoint(f"HydroShield/{name}" for name in machine_files)
        assert "HydroShield/data/raw/private.csv" not in names
        assert "HydroShield/artifacts/model.onnx" not in names
        assert not any(name.startswith("HydroShield/outputs/") for name in names)
        assert not any(name.startswith("HydroShield/src/linked-") for name in names)
        assert "HydroShield/.uv-cache/CACHEDIR.TAG" not in names
        assert "HydroShield/.venv/python" not in names
        assert "HydroShield/backend/.aura/log.json" not in names
        assert "HydroShield/docs/notebooks/archive/retired.ipynb" not in names
        manifest = json.loads(
            archive.read("HydroShield/PACKAGE_MANIFEST.json").decode("utf-8")
        )
    assert summary["file_count"] == manifest["file_count"]
    assert summary["archive_sha256"]


def test_rebuilding_inside_the_source_excludes_earlier_packaging_files(tmp_path: Path) -> None:
    project = tmp_path / "HydroShield"
    project.mkdir()
    (project / "pyproject.toml").write_text("[project]\nname='fixture'\n")
    (project / "PACKAGE_MANIFEST.json").write_text('{"older_manifest":true}\n')
    output = project / "HydroShield-project.zip"
    output.write_bytes(b"previous package")
    output.with_suffix(".zip.tmp").write_bytes(b"older interrupted package")
    abandoned_stage = project / ".colab-project-interrupted"
    abandoned_stage.mkdir()
    (abandoned_stage / "project.zip").write_bytes(b"interrupted package")

    first = package_project(project_root=project, output_path=output)
    original = output.read_bytes()
    assert package_project(project_root=project, output_path=output) == first
    assert output.read_bytes() == original
    with ZipFile(output) as archive:
        assert archive.namelist() == [
            "HydroShield/pyproject.toml",
            "HydroShield/PACKAGE_MANIFEST.json",
        ]
        assert archive.testzip() is None
