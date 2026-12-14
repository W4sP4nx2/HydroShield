#!/usr/bin/env python3
"""Exercise the handoff shell helper with a fake HOME and synthetic files."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


PROJECT = "HydroShield-project.zip"
DATA = "HydroShield-segmentation-data.zip"
AUTHORIZATION = "RUN_AUTHORIZATION.json"
REGISTRY = "COLAB_INPUTS.json"
NOTEBOOK = "hydroshield_colab_gpu_segmentation.ipynb"
RECEIPT = "DUPLICATE_REVIEW_RECEIPT.json"
MANIFEST = "reviewed-bundle/manifest.csv"
PAYLOADS = {
    PROJECT: b"synthetic project archive bytes",
    DATA: b"synthetic reviewed data archive bytes",
    AUTHORIZATION: b'{"fixture":"synthetic authorization"}',
    NOTEBOOK: b'{"cells":[]}',
}

REGISTRY_STUB = """
import hashlib
import json


def build_colab_input_registry(*, project_archive, data_archive, authorization_receipt):
    return {
        "files": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (project_archive, data_archive, authorization_receipt)
        }
    }


def write_colab_input_registry(registry, path):
    path.write_text(json.dumps(registry), encoding="utf-8")
"""

VERIFY_STUB = """
import hashlib
import json
import os
from pathlib import Path


def verify_manifest(manifest, config, authorization, tier):
    assert manifest.read_bytes() == b"fixture_id\\nfixture-1\\n"
    assert config.read_bytes() == b"fixture: true\\n"
    assert authorization.read_bytes() == b'{"fixture":"synthetic authorization"}'
    assert tier == "exploratory_learnability"


def verify_inputs(registry_path, *inputs):
    destination = Path(os.environ["FIXTURE_DESTINATION"])
    mode = os.environ["FIXTURE_MODE"]
    assert destination.is_dir() == (mode == "preexisting")
    expected = json.loads(registry_path.read_bytes())["files"]
    actual = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs}
    assert expected == actual
    if mode == "verify_inputs":
        raise SystemExit("synthetic failure from verify_inputs")
    if mode in {"competitor_empty", "competitor_sentinel"}:
        destination.mkdir()
        if mode == "competitor_sentinel":
            (destination / "competitor.txt").write_bytes(b"competing publication")
"""

REVIEWED_BUNDLE_STUB = """
def verify_reviewed_bundle(root):
    assert (root / "manifest.csv").is_file()
"""

RENAME_BOUNDARY_SHIM = """
import ctypes
import os
from pathlib import Path


fixture_destination = Path(os.environ["FIXTURE_DESTINATION"])


def create_competing_directory(target):
    target = Path(os.fsdecode(target))
    if target != fixture_destination:
        return
    target.mkdir()
    inode_path = Path(os.environ["FIXTURE_ROOT"]) / "competitor_inode"
    inode_path.write_text(str(target.stat().st_ino), encoding="utf-8")


unpatched_path_rename = Path.rename


def path_rename_with_competitor(self, target):
    create_competing_directory(target)
    return unpatched_path_rename(self, target)


class NativeRenameWithCompetitor:
    def __init__(self, function):
        object.__setattr__(self, "function", function)

    def __setattr__(self, name, value):
        setattr(self.function, name, value)

    def __call__(self, source, target, flags):
        create_competing_directory(target)
        return self.function(source, target, flags)


unpatched_native_lookup = ctypes.CDLL.__getitem__


def native_lookup_with_competitor(self, name):
    function = unpatched_native_lookup(self, name)
    if name == "renamex_np":
        return NativeRenameWithCompetitor(function)
    return function


Path.rename = path_rename_with_competitor
ctypes.CDLL.__getitem__ = native_lookup_with_competitor
"""


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def populate_snapshot(snapshot):
    for name in (PROJECT, AUTHORIZATION, NOTEBOOK):
        write(snapshot / name, PAYLOADS[name])
    project = snapshot / "HydroShield"
    for name in ("data_contract.yaml", "kaggle_train.yaml"):
        write(project / "configs" / name, b"fixture: true\n")
    module_root = project / "src" / "hydroshield"
    for name, source in {
        "colab_handoff.py": REGISTRY_STUB,
        "pipelines/colab_cuda_runtime.py": VERIFY_STUB,
        "reviewed_bundle.py": REVIEWED_BUNDLE_STUB,
    }.items():
        write(module_root / name, source.encode())


def fake_python(args):
    mode = os.environ["FIXTURE_MODE"]
    fixture_root = Path(os.environ["FIXTURE_ROOT"]).resolve(strict=True)
    if args[0] == "-c":
        assert len(args) == 3 and "resolve(strict=True)" in args[1], args
        decision = Path(args[2]).resolve(strict=True)
        decision.relative_to(fixture_root)
        print(decision)
        return 0
    if args[0] == "-":
        source = sys.stdin.read()
        if "from zipfile import ZipFile" in source:
            prep, snapshot = (Path(arg).resolve(strict=True) for arg in args[1:])
            prep.relative_to(fixture_root)
            snapshot.relative_to(fixture_root)
            populate_snapshot(snapshot)
            return 0
        assert "from hydroshield.colab_handoff import" in source, source
        if mode == "competitor_at_rename":
            source = RENAME_BOUNDARY_SHIM + source
        return subprocess.run([sys.executable, *args], input=source, text=True).returncode
    assert args[0] == "-m", args
    if args[1] == "hydroshield.cli.duplicate_review":
        stage = args[2]
        flags = args[3:]
    else:
        assert args[1] == "hydroshield.cli.refreeze_mastr_bundle", args
        stage = "refreeze"
        flags = args[2:]
    assert len(flags) % 2 == 0, flags
    paths = dict(zip(flags[::2], map(Path, flags[1::2])))
    for path in paths.values():
        path.resolve().relative_to(fixture_root)
    assert paths["--decision"].read_bytes() == b'{"fixture":"synthetic decision"}'
    assert paths["--review-csv"].is_file()
    assert paths["--summary"].is_file()
    if stage == "validate":
        return 0
    if stage == "finalize":
        write(paths["--output"], b'{"fixture":"synthetic receipt"}')
    else:
        assert paths["--contract"].is_file()
        assert paths["--base-bundle"].is_dir()
        assert paths["--duplicate-review-receipt"].is_file()
        write(paths["--output-bundle"] / "manifest.csv", b"fixture_id\nfixture-1\n")
        write(paths["--output-archive"], PAYLOADS[DATA])
        write(paths["--archive-receipt"], b'{"fixture":"synthetic archive receipt"}')
    if mode == stage:
        raise SystemExit(f"synthetic failure from {stage}")
    return 0


class Fixture:
    def __init__(self, directory, helper):
        self.root = directory
        self.home = directory / "fake-home"
        self.tmp = directory / "snapshots"
        self.tmp.mkdir(parents=True)
        self.prep = self.home / "Desktop/HydroShield-data/colab/fixture"
        self.prep.mkdir(parents=True)
        self.destination = self.prep / "after-review"
        self.helper = self.prep / "finish_review.sh"
        shutil.copyfile(helper, self.helper)
        self.decision = directory / "synthetic-decision.json"
        write(self.decision, b'{"fixture":"synthetic decision"}')
        mastr = self.home / "Desktop/HydroShield-data/mastr1325"
        write(mastr / "duplicate-review/DUPLICATE_REVIEW.csv", b"fixture_id\nfixture-1\n")
        write(mastr / "duplicate-review/DUPLICATE_REVIEW_SUMMARY.json", b"{}")
        (mastr / "exploratory-bundle").mkdir()
        stub = self.home / "Desktop/HydroShield/.venv/bin/python"
        command = shlex.join((sys.executable, str(Path(__file__).resolve()), "--fake-python"))
        write(stub, f'#!/bin/sh\nexec {command} "$@"\n'.encode())
        stub.chmod(0o755)

    def run(self, mode):
        environment = dict(
            PATH=os.defpath,
            HOME=str(self.home),
            TMPDIR=str(self.tmp),
            FIXTURE_ROOT=str(self.root),
            FIXTURE_DESTINATION=str(self.destination),
            FIXTURE_MODE=mode,
        )
        process = subprocess.run(
            ["/bin/bash", str(self.helper), str(self.decision)],
            cwd=self.root,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )
        residual = {path.name for path in self.prep.iterdir()} - {"finish_review.sh", "after-review"}
        context = f"{mode}: exit {process.returncode}\n{process.stdout}\n{process.stderr}"
        assert not residual, f"leftover staging files {residual}\n{context}"
        assert not list(self.tmp.iterdir()), f"leftover project snapshot\n{context}"
        return process, context

    def assert_retry(self):
        result, context = self.run("success")
        assert result.returncode == 0, context
        assert str(self.destination) in result.stdout, context
        assert (self.destination / RECEIPT).is_file()
        assert (self.destination / MANIFEST).is_file()
        for name, payload in PAYLOADS.items():
            assert (self.destination / name).read_bytes() == payload, name
        registry = json.loads((self.destination / REGISTRY).read_bytes())
        expected = {
            name: hashlib.sha256(PAYLOADS[name]).hexdigest()
            for name in (PROJECT, DATA, AUTHORIZATION)
        }
        assert registry["files"] == expected, registry


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--fake-python":
        return fake_python(sys.argv[2:])
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {Path(sys.argv[0]).name} /absolute/path/finish_review.sh")
    if sys.platform != "darwin":
        raise SystemExit("This fixture exercises macOS exclusive directory publication.")
    helper = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="colab-retry-fixture-") as temporary:
        root = Path(temporary).resolve()

        for stage in ("finalize", "refreeze", "verify_inputs"):
            fixture = Fixture(root / stage, helper)
            result, context = fixture.run(stage)
            assert result.returncode != 0 and f"synthetic failure from {stage}" in result.stderr, context
            assert not fixture.destination.exists(), context
            fixture.assert_retry()
            print(f"PASS: {stage} failure cleans up and permits retry")

        for marker in (None, "sentinel.txt"):
            label = "empty" if marker is None else "sentinel"
            fixture = Fixture(root / label, helper)
            fixture.destination.mkdir()
            if marker is not None:
                write(fixture.destination / marker, b"existing directory content")
            inode = fixture.destination.stat().st_ino
            result, context = fixture.run("preexisting")
            assert result.returncode != 0, context
            assert fixture.destination.stat().st_ino == inode, context
            assert {path.name for path in fixture.destination.iterdir()} == ({marker} if marker else set()), context
            if marker is not None:
                assert (fixture.destination / marker).read_bytes() == b"existing directory content"
            print(f"PASS: pre-existing {label} directory stays intact")

        for marker in (None, "competitor.txt"):
            label = "empty" if marker is None else "sentinel"
            fixture = Fixture(root / f"late-competitor-{label}", helper)
            result, context = fixture.run(f"competitor_{label}")
            assert result.returncode != 0, context
            assert {path.name for path in fixture.destination.iterdir()} == ({marker} if marker else set()), context
            if marker is not None:
                assert (fixture.destination / marker).read_bytes() == b"competing publication"
            print(f"PASS: late competing {label} directory stays intact")

        fixture = Fixture(root / "competitor-at-rename", helper)
        result, context = fixture.run("competitor_at_rename")
        inode = int((fixture.root / "competitor_inode").read_text(encoding="utf-8"))
        assert result.returncode != 0, context
        assert fixture.destination.stat().st_ino == inode, context
        assert not list(fixture.destination.iterdir()), context
        print("PASS: empty competing directory created at the rename call stays intact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
