"""Isolated Colab runtime and synthetic gate for the SegFormer notebook."""

from __future__ import annotations

import argparse
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from zipfile import Path as ZipPath

from hydroshield.run_authorization import (
    REQUIRED_FIELDS,
    load_run_authorization,
    validate_run_authorization,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
LOCK_FILE = PROJECT_ROOT / "docs/notebooks/requirements-colab-cu130.lock.txt"
PYTHON_VERSION = (3, 12, 13)
CUDA_VERSION = "13.0"
GPU_CAPABILITY = (7, 5)
CUDA_TEST = "tests/test_segformer_resume_e2e.py"
CUDA_RESUME_RANK_ENV = "HYDROSHIELD_TEST_CUDA_LORA_RANK"
SYNTHETIC_RESUME_WIDTHS = (32, 64, 160, 256)


def _require_colab_profile() -> None:
    if sys.version_info[:3] != PYTHON_VERSION or (platform.system(), platform.machine()) != (
        "Linux", "x86_64"
    ):
        raise RuntimeError("Select Colab past runtime 2026.07 (Linux x86_64, Python 3.12.13)")


def provision(venv_path: Path) -> None:
    _require_colab_profile()
    if not (venv_path / "bin/python").is_file():
        subprocess.run([sys.executable, "-m", "venv", str(venv_path)], check=True)
    python = str(venv_path / "bin/python")
    pip_check = subprocess.run(
        [python, "-m", "pip", "--version"], capture_output=True,
    )
    if pip_check.returncode != 0:
        subprocess.run(
            [sys.executable, "-m", "pip", "--python", python, "install", "pip"],
            check=True,
        )
    subprocess.run(
        [python, "-m", "pip", "--isolated", "install", "--require-hashes",
         "--only-binary=:all:", "-r", str(LOCK_FILE)],
        check=True,
    )
    subprocess.run([python, "-m", "pip", "--isolated", "check"], check=True)


def locked_versions(lock_file: Path | ZipPath) -> dict[str, str]:
    expected = {}
    for line in lock_file.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([a-z0-9_-]+)==([^ ;\\]+)", line)
        if not match:
            match = re.match(
                r"^([a-z0-9_-]+) @ https://download-r2\.pytorch\.org/whl/cu130/"
                r"\1-([^%]+)%2B(cu130)-cp312-", line
            )
            if match:
                expected[match[1]] = f"{match[2]}+{match[3]}"
        else:
            expected[match[1]] = match[2]
    return expected


def synthetic_resume_ranks(lora_rank: int | None = None) -> tuple[int, ...]:
    if lora_rank is None:
        import yaml

        profile = PROJECT_ROOT / "configs/kaggle_train.yaml"
        lora_rank = yaml.safe_load(profile.read_text(encoding="utf-8"))["training"].get("lora_rank", 0)
    if type(lora_rank) is not int or not 0 <= lora_rank < min(SYNTHETIC_RESUME_WIDTHS):
        raise ValueError("LoRA rank must be an integer from 0 through 31 for SegFormer-B0")
    return (0, lora_rank) if lora_rank else (0,)


def preflight(output: Path, *, lora_rank: int | None = None) -> None:
    import torch
    import torchvision

    _require_colab_profile()
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Colab preflight must run in the isolated project environment")
    expected = locked_versions(LOCK_FILE)
    observed = {name: version(name) for name in expected}
    mismatches = {
        name: {"expected": expected[name], "observed": actual}
        for name, actual in observed.items() if actual != expected[name]
    }
    if mismatches:
        raise RuntimeError(f"Installed packages differ from the Colab lock: {mismatches}")
    if (str(torch.__version__) != expected["torch"]
            or str(torchvision.__version__) != expected["torchvision"]
            or torch.version.cuda != CUDA_VERSION or not torch.cuda.is_available()):
        raise RuntimeError("The pinned CUDA wheels require an available CUDA 13.0 GPU")
    gpu = torch.cuda.get_device_properties(0)
    if torch.cuda.device_count() != 1 or "T4" not in gpu.name.split() or (gpu.major, gpu.minor) != GPU_CAPABILITY:
        raise RuntimeError(f"Select a single T4 GPU. Detected {gpu.name!r}")
    if not torch.backends.cudnn.is_available():
        raise RuntimeError("CUDA preflight requires cuDNN")

    tested_lora_ranks = synthetic_resume_ranks(lora_rank)
    selected_rank = tested_lora_ranks[-1]
    synthetic_env = {
        **os.environ,
        "HYDROSHIELD_TEST_CUDA": "1",
        CUDA_RESUME_RANK_ENV: str(selected_rank),
        "CUBLAS_WORKSPACE_CONFIG": ":4096:8",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }
    subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", CUDA_TEST],
        cwd=PROJECT_ROOT,
        env=synthetic_env,
        check=True,
    )
    receipt = {
        "synthetic_resume_passed": True,
        "lora_rank": selected_rank,
        "tested_lora_ranks": list(tested_lora_ranks),
        "lock_sha256": sha256(LOCK_FILE.read_bytes()).hexdigest(),
        "test_sha256": sha256((PROJECT_ROOT / CUDA_TEST).read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "torch": expected["torch"],
        "torchvision": expected["torchvision"],
        "cuda": torch.version.cuda,
        "cudnn": torch.backends.cudnn.version(),
        "gpu": gpu.name,
        "compute_capability": [gpu.major, gpu.minor],
        "vram_gib": round(gpu.total_memory / 2**30, 2),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt))


def verify_inputs(registry: Path, project: Path, data: Path, authorization: Path) -> dict[str, str]:
    from hydroshield.colab_handoff import verify_colab_input_hashes

    checks = verify_colab_input_hashes(
        registry_path=registry, project_archive=project, data_archive=data,
        authorization_receipt=authorization,
    )
    if not all(item.matches_registered_hash for item in checks):
        raise RuntimeError("Pydantic-validated Colab input registry check failed")
    payload = load_run_authorization(authorization)
    missing = sorted(set(REQUIRED_FIELDS) - set(payload))
    if missing or payload.get("authorized") is not True:
        raise RuntimeError(f"Training authorization is incomplete: missing={missing}")
    return {item.name: item.actual_sha256 for item in checks}


def verify_run_inputs(
    registry: Path,
    project: Path,
    data: Path,
    authorization: Path,
    *,
    run_dir: Path,
    rank: int,
    attached_sha256: dict[str, str],
    check_only: bool = False,
) -> None:
    """Bind or verify the named run's exact extracted inputs and LoRA rank."""
    synthetic_resume_ranks(rank)
    verified_sha256 = verify_inputs(registry, project, data, authorization)
    if verified_sha256 != attached_sha256:
        raise RuntimeError("Verified Colab inputs differ from the extracted attachment")

    binding = run_dir / "RUN_INPUTS.json"
    expected = (json.dumps({
        "schema_version": 1,
        "input_sha256": verified_sha256,
        "lora_rank": rank,
    }, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not check_only and not binding.exists():
        if any((run_dir / name).exists() for name in ("smoke", "overfit", "train", "checkpoints")):
            raise RuntimeError("Existing model outputs have no bound Colab inputs; use a new RUN_NAME")
        run_dir.mkdir(parents=True, exist_ok=True)
        try:
            with binding.open("xb") as stream:
                stream.write(expected)
            return
        except FileExistsError:
            pass
    try:
        recorded = binding.read_bytes()
    except FileNotFoundError:
        raise RuntimeError("The run has no input binding; rerun Colab preflight") from None
    if recorded != expected:
        raise RuntimeError("This run is bound to different Colab inputs or LoRA rank; use a new RUN_NAME")


def verify_manifest(manifest: Path, config: Path, authorization: Path, evidence_tier: str) -> None:
    import yaml

    from hydroshield.manifest import read_manifest

    payload = load_run_authorization(authorization)
    experiment = yaml.safe_load(config.read_text(encoding="utf-8"))
    if experiment["experiment"]["evidence_tier"] != evidence_tier or payload.get("evidence_tier") != evidence_tier:
        raise RuntimeError("Notebook, config and authorization evidence tiers do not match")
    model_authorization = experiment["model_authorization"]
    checkpoint = experiment["training"]["checkpoint"]
    if checkpoint != payload.get("checkpoint"):
        raise RuntimeError("Authorization receipt does not match the configured checkpoint")
    revision = model_authorization.get("approved_revision") or model_authorization.get("candidate_revision")
    if model_authorization.get("status") not in {"approved", "external_receipt_required"} or revision != payload.get("checkpoint_revision"):
        raise RuntimeError("Repository model candidate is not pinned to the authorized checkpoint revision")

    frame = read_manifest(manifest)
    if evidence_tier == "exploratory_learnability" and set(frame["split_rationale"]) != {
        "exploratory_similarity_guard_not_capture_independent"
    }:
        raise RuntimeError("Exploratory manifest is missing the explicit claim-ceiling rationale")
    images = frame.loc[frame["modality"].eq("image")]
    authority = {column: set(images[column]) for column in ("dataset", "source_revision", "license_id")}
    ambiguous = {column: sorted(values) for column, values in authority.items() if len(values) != 1}
    if ambiguous:
        raise RuntimeError(f"Manifest authority values are ambiguous: {ambiguous}")
    validate_run_authorization(
        authorization, checkpoint=checkpoint, checkpoint_revision=revision,
        evidence_tier=evidence_tier, dataset=next(iter(authority["dataset"])),
        dataset_revision=next(iter(authority["source_revision"])),
        dataset_license=next(iter(authority["license_id"])),
    )


def bind_training_config(profile: Path, output: Path, rank: int) -> None:
    """Persist the exact full/LoRA profile without changing an existing run."""
    import yaml

    if type(rank) is not int or rank < 0:
        raise ValueError("LoRA rank must be a nonnegative integer")
    profile_bytes = profile.read_bytes()
    config = yaml.safe_load(profile_bytes)
    common = config["training"]
    if any("lora_rank" in config.get(stage, {}) for stage in ("overfit_gate", "warm_training")):
        raise ValueError("bind one shared LoRA rank for both training stages")
    if common.get("lora_rank", 0) != rank:
        common["lora_rank"] = rank
        profile_bytes = yaml.safe_dump(config, sort_keys=False).encode("utf-8")

    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output.open("xb") as stream:
            stream.write(profile_bytes)
    except FileExistsError:
        if output.read_bytes() != profile_bytes:
            raise ValueError("this run already has a different bound training profile; use a new run directory") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("provision").add_argument("venv", type=Path)
    preflight_parser = actions.add_parser("preflight")
    preflight_parser.add_argument("output", type=Path)
    preflight_parser.add_argument("--lora-rank", type=int, help="Default: rank in configs/kaggle_train.yaml")
    inputs = actions.add_parser("verify-inputs")
    run_inputs = actions.add_parser("verify-run-inputs")
    for cli in (inputs, run_inputs):
        for field in ("registry", "project", "data", "authorization"):
            cli.add_argument(field, type=Path)
    run_inputs.add_argument("--run-dir", type=Path, required=True)
    run_inputs.add_argument("--rank", type=int, required=True)
    run_inputs.add_argument("--attached-sha256", type=json.loads, required=True)
    run_inputs.add_argument("--check-only", action="store_true")
    manifest = actions.add_parser("verify-manifest")
    for field in ("manifest", "config", "authorization"):
        manifest.add_argument(field, type=Path)
    manifest.add_argument("evidence_tier")
    profile = actions.add_parser("bind-training-config")
    profile.add_argument("profile", type=Path)
    profile.add_argument("output", type=Path)
    profile.add_argument("rank", type=int)
    actions.add_parser("verify-reviewed-bundle").add_argument("root", type=Path)

    args = parser.parse_args()
    if args.action == "provision":
        provision(args.venv)
    elif args.action == "preflight":
        preflight(args.output, lora_rank=args.lora_rank)
    elif args.action == "verify-inputs":
        verify_inputs(args.registry, args.project, args.data, args.authorization)
    elif args.action == "verify-run-inputs":
        verify_run_inputs(
            args.registry, args.project, args.data, args.authorization,
            run_dir=args.run_dir, rank=args.rank, attached_sha256=args.attached_sha256,
            check_only=args.check_only,
        )
    elif args.action == "verify-manifest":
        verify_manifest(args.manifest, args.config, args.authorization, args.evidence_tier)
    elif args.action == "bind-training-config":
        bind_training_config(args.profile, args.output, args.rank)
    else:
        from hydroshield.reviewed_bundle import verify_reviewed_bundle

        verify_reviewed_bundle(args.root)


if __name__ == "__main__":
    main()
