"""Execute graph stages against the enrolled project and reviewed data bytes."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
from zipfile import ZipFile

from hydroshield.colab_handoff import archive_entries
from hydroshield.reviewed_bundle import payload_sha256, verify_reviewed_bundle


PROJECT_INVENTORY = "HydroShield/PACKAGE_MANIFEST.json"
DATA_INVENTORY = "exploratory-bundle/BUNDLE_PACKAGE_MANIFEST.json"
EXECUTION_DIRECTORY = ".verified-inputs"


@dataclass(frozen=True)
class VisionPlan:
    project_sha256: str
    data_sha256: str
    authorization_sha256: str
    manifest_sha256: str
    output: Path

    @property
    def digest(self) -> str:
        return payload_sha256({
            "registered_inputs": [self.project_sha256, self.data_sha256, self.authorization_sha256],
            "reviewed_manifest": self.manifest_sha256,
            "output": str(self.output.resolve()),
        })


@dataclass(frozen=True)
class VisionExecution:
    run_root: Path

    @property
    def root(self) -> Path:
        return self.run_root / EXECUTION_DIRECTORY

    @property
    def project(self) -> Path:
        return self.root / "HydroShield"

    @property
    def manifest(self) -> Path:
        return self.root / "exploratory-bundle/manifest.csv"

    @property
    def authorization(self) -> Path:
        return self.root / "RUN_AUTHORIZATION.json"

    @property
    def common_args(self) -> list[str]:
        return [
            "--manifest", str(self.manifest),
            "--contract", str(self.project / "configs/data_contract.yaml"),
            "--config", str(self.project / "configs/kaggle_train.yaml"),
            "--device", "cuda",
        ]

    def run(self, module: str, *args: str) -> None:
        environment = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(self.project / "src"), str(self.project))),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
        }
        subprocess.run([sys.executable, "-m", module, *args], check=True, cwd=self.project, env=environment)


def verified_bytes(path: Path, expected: str) -> bytes:
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"approved input changed before execution: {path.name}")
    return payload


def materialize(payload: bytes, *, directory: Path, inventory: str, identity: dict) -> None:
    with ZipFile(BytesIO(payload)) as archive:
        manifest = json.loads(archive.read(inventory))
        files = archive_entries(archive, inventory, count=manifest["file_count"], identity=identity)
        for name, item in files.items():
            data = archive.read(name)
            if len(data) != item["size_bytes"] or sha256(data).hexdigest() != item["sha256"]:
                raise ValueError(f"approved archive member differs from its inventory: {name}")
            relative = PurePosixPath(name)
            target = directory.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        directory.joinpath(*PurePosixPath(inventory).parts).write_bytes(archive.read(inventory))


def stage_execution(plan: VisionPlan, *, project: Path, data: Path, authorization: Path) -> VisionExecution:
    project_bytes = verified_bytes(project, plan.project_sha256)
    data_bytes = verified_bytes(data, plan.data_sha256)
    authorization_bytes = verified_bytes(authorization, plan.authorization_sha256)
    plan.output.mkdir(parents=True, exist_ok=False)
    execution = VisionExecution(plan.output)
    execution.root.mkdir(mode=0o700)
    materialize(project_bytes, directory=execution.root, inventory=PROJECT_INVENTORY,
                identity={"project": "HydroShield"})
    materialize(data_bytes, directory=execution.root, inventory=DATA_INVENTORY,
                identity={"dataset": "mastr1325", "study_class": "PUBLIC_VISION_FEASIBILITY"})
    verified_bytes(execution.manifest, plan.manifest_sha256)
    verify_reviewed_bundle(execution.manifest.parent)
    execution.authorization.write_bytes(authorization_bytes)
    execution.authorization.chmod(0o600)
    return execution
