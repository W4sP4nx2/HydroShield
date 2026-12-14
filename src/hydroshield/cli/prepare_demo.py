"""Prepare the offline dashboard and public replay inputs from a source checkout."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

from hydroshield.cli.build_demo import build_demo

CAMERA = "PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json"
BUNDLE = "HydroShield-product-demo.html"


def _file(root: Path, name: str) -> Path:
    path = root / name
    if not path.is_relative_to(root) or ".." in path.parts or path.resolve() != path:
        raise ValueError(f"Expected a regular path below {root}")
    return path


def _save(path: Path, content: bytes) -> None:
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise FileExistsError(f"Preserving changed local file {path}")
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as target:
        target.write(content)


def prepare(root: Path) -> None:
    root = root.resolve(strict=True)
    fixtures = _file(root, "tests/fixtures/public")
    manifest = json.loads(_file(fixtures, "checksums.json").read_bytes())
    loaded = {}
    for name, digest in manifest.items():
        content = _file(fixtures, name).read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"Public fixture checksum mismatch for {name}")
        loaded[name] = content
    demo = _file(root, "frontend/demo")
    station = fixtures / "Station-replay"
    content = build_demo(
        demo,
        indicator_receipt=fixtures / "HydroShield-chart-options/figure-evidence.json",
        formatter_receipt=fixtures / "HydroShield-formatter-wording-audit.json",
        camera_reference_receipt=fixtures / CAMERA,
        public_indicator_receipt=fixtures / "HydroShield-public-study-v5.json",
        station_replay=station / "HydroShield-station-replay.json",
        shared_summary=station / "shared/summary.json",
    ).encode()
    output = _file(root, "outputs")
    for name, data in loaded.items():
        _save(_file(output, name), data)
    for folder in (output, demo):
        _save(_file(folder, BUNDLE), content)


if __name__ == "__main__":
    prepare(Path.cwd())
    print("Verified public fixtures and prepared the local dashboard.")
