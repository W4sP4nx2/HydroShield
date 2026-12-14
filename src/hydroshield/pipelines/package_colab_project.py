"""Create a deterministic, secret-safe HydroShield project ZIP for Colab."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

EXCLUDED_TOP_LEVEL = frozenset(
    {
        ".aura",
        ".git",
        ".pytest_cache",
        ".ruff_cache",
        ".uv-cache",
        ".venv",
        "HydroShield-controlled",
        "PACKAGE_MANIFEST.json",
        "artifacts",
        "logs",
        "models",
        "outputs",
        "pdf",
        "tmp",
    }
)
EXCLUDED_ANYWHERE = frozenset(
    {
        ".aura",
        ".git",
        ".ipynb_checkpoints",
        ".mypy_cache",
        ".venv",
        ".venv-edge",
        ".venv-test",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
    }
)
EXCLUDED_DATA_SUBTREES = frozenset({"processed", "raw", "reports"})
EXCLUDED_SUFFIXES = frozenset({
    ".bak", ".bin", ".log", ".onnx", ".orig", ".pt", ".pth", ".pyc", ".pyo", ".rej",
    ".safetensors", ".sqlite3", ".swp", ".tmp", ".trace",
})
FIXED_ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
STAGING_PREFIX = ".colab-project-"


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _excluded(relative: Path) -> bool:
    parts = relative.parts
    if not parts:
        return True
    if parts[0] in EXCLUDED_TOP_LEVEL:
        return True
    if any(part in EXCLUDED_ANYWHERE or part.startswith(STAGING_PREFIX) for part in parts):
        return True
    if parts[:3] == ("docs", "notebooks", "archive"):
        return True
    if len(parts) > 1 and parts[0] == "data" and parts[1] in EXCLUDED_DATA_SUBTREES:
        return True
    name = relative.name
    if name == ".DS_Store" or name.endswith("~") or relative.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if parts == ("configs", "token_registry.json"):
        return True
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    return False


def _project_files(project_root: Path, output_path: Path) -> list[Path]:
    destination = output_path.parent.resolve() / output_path.name
    excluded_files = {destination, destination.with_suffix(destination.suffix + ".tmp")}
    selected = []
    for directory, children, names in project_root.walk():
        children[:] = [
            name for name in children
            if not _excluded((directory / name).relative_to(project_root))
        ]
        for name in names:
            path = directory / name
            if (
                path not in excluded_files
                and not _excluded(path.relative_to(project_root))
                and not path.is_symlink()
                and path.is_file()
            ):
                selected.append(path)
    return sorted(selected, key=lambda path: path.relative_to(project_root).as_posix())


def _zip_info(path: str) -> ZipInfo:
    info = ZipInfo(path, FIXED_ZIP_TIMESTAMP)
    info.compress_type = ZIP_DEFLATED
    info.external_attr = 0o100644 << 16
    return info


def package_project(
    *,
    project_root: Path,
    output_path: Path,
) -> dict[str, Any]:
    project_root = project_root.resolve()
    if not (project_root / "pyproject.toml").is_file():
        raise ValueError(f"not a HydroShield project root: {project_root}")
    selected = _project_files(project_root, output_path)
    if not selected:
        raise ValueError("project package would be empty")

    entries: list[dict[str, Any]] = []
    payloads: list[tuple[str, bytes]] = []
    for path in selected:
        relative = path.relative_to(project_root).as_posix()
        payload = path.read_bytes()
        archive_path = str(PurePosixPath("HydroShield") / relative)
        payloads.append((archive_path, payload))
        entries.append(
            {
                "path": archive_path,
                "sha256": _sha256_bytes(payload),
                "size_bytes": len(payload),
            }
        )
    package_manifest = {
        "schema_version": 1,
        "project": "HydroShield",
        "file_count": len(entries),
        "files": entries,
    }
    manifest_payload = (
        json.dumps(package_manifest, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=STAGING_PREFIX, dir=output_path.parent) as directory:
        temporary = Path(directory) / "project.zip"
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for archive_path, payload in payloads:
                archive.writestr(_zip_info(archive_path), payload)
            archive.writestr(
                _zip_info("HydroShield/PACKAGE_MANIFEST.json"), manifest_payload
            )
        with temporary.open("rb") as stream:
            archive_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        size_bytes = temporary.stat().st_size
        temporary.replace(output_path)
    return {
        "archive": str(output_path),
        "archive_sha256": archive_sha256,
        "file_count": len(entries),
        "size_bytes": size_bytes,
        "manifest_path": "HydroShield/PACKAGE_MANIFEST.json",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = package_project(project_root=args.project_root, output_path=args.output)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
