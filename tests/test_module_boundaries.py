"""Each service starts without the heavy packages of the other parts, and the install groups keep them apart."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TRAINING = {"torch", "torchvision", "transformers", "tensorflow", "segmentation_models_pytorch", "onnxscript"}
STUDIES = {"pandas", "matplotlib", "sklearn", "scipy", "rasterio"}
SERVICES = {
    "backend.intake_demo": TRAINING | STUDIES | {"numpy", "cv2", "onnxruntime", "langchain", "langgraph", "qdrant_client"},
    "backend.agents.app": TRAINING | STUDIES | {"cv2", "onnxruntime", "qdrant_client"},
    "backend.app.main": TRAINING | STUDIES | {"onnxruntime", "qdrant_client", "langchain"},
}


@pytest.mark.parametrize(("service", "banned"), SERVICES.items())
def test_a_service_starts_without_packages_it_does_not_need(service, banned):
    pytest.importorskip("flask" if "agents" in service else "cv2" if "app" in service else "fastapi")
    code = f"import json, sys\nsys.path[:0] = ['src', '.']\nimport {service}\nprint(json.dumps(sorted(sys.modules)))"
    found = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, check=True)
    loaded = {name.split(".")[0] for name in json.loads(found.stdout.splitlines()[-1])}
    assert not loaded & banned


def test_training_packages_are_only_in_the_training_groups():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    groups = {"base": project["dependencies"], **project["optional-dependencies"]}
    heavy = ("torch", "transformers", "tensorflow", "segmentation-models")
    assert {name for name, items in groups.items() if any(item.startswith(heavy) for item in items)} == {"train", "tensorflow"}
    site = (ROOT / "deploy/vercel/pyproject.toml").read_text(encoding="utf-8")
    assert not any(f'"{name}' in site for name in (*heavy, "pandas", "matplotlib", "opencv"))


def test_the_agents_image_installs_the_sign_in_library():
    assert "\npyjwt==" in (ROOT / "backend/requirements-agents.lock.txt").read_text(encoding="utf-8")


def test_the_public_bundle_holds_only_what_the_services_import():
    command = [sys.executable, "scripts/bundle_files.py", *map(str, sorted((ROOT / "deploy/vercel/api").glob("*.py")))]
    files = set(subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout.split())
    assert {"backend/intake_demo.py", "backend/agents/app.py", "backend/agents/satellite.py", "src/hydroshield/__init__.py"} <= files
    assert not [name for name in files if name.startswith(("src/hydroshield/pipelines/", "backend/evals/")) or "train" in name or "sen1" in name]
