"""Stage and verify a local, unsigned ONNX candidate review package."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager, suppress
import hashlib
from io import BytesIO
import json
import re
from os import link
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

from pydantic import BaseModel, ConfigDict, Field

from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES
from hydroshield.evaluation.onnx_parity import ONNX_VARIANTS, OnnxVariant
from hydroshield.evaluation.vision_preview import open_candidate, read_warm_dossier
from hydroshield.reviewed_bundle import verify_reviewed_bundle
from hydroshield.training_artifacts import PreprocessingContract, TrainingArtifactManifest
from hydroshield.vision_metrics import (
    MAX_GRAPH_P95_MS,
    MAX_ONNX_MODEL_BYTES,
    MAX_PROCESS_RSS_BYTES,
    WATER_QUALITY_TARGETS,
    Sha256,
    TargetStatus,
    VisionLockedTestMetrics,
    candidate_target_checks,
)


MANIFEST = "manifest.json"
FILES = {
    "README.md", "model.onnx", "preprocessing_contract.json",
    "vision_metrics.json", "runtime_benchmark.json",
}
HASH = re.compile(r"[0-9a-f]{64}")
HUB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
ProfileLabel = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,127}$")]
FractionDelta = Annotated[float, Field(ge=-1.0, le=1.0)]


class Benchmark(BaseModel):
    """Allowlist runtime data that belongs in a portable model review."""

    model_config = ConfigDict(strict=True, frozen=True, extra="ignore")
    evidence_class: Literal["candidate_runtime"]
    variant: OnnxVariant
    model_sha256: Sha256
    input_sha256: Sha256
    locked_test_report_sha256: Sha256
    source_manifest_sha256: Sha256
    model_bytes: int = Field(gt=0)
    image_size: int = Field(default=512, ge=4)
    device: ProfileLabel
    provider: Literal["CPUExecutionProvider"]
    onnxruntime: ProfileLabel
    cpu_threads: int = Field(gt=0)
    measured_runs: int = Field(ge=20)
    warm_p95_ms: float = Field(ge=0.0, allow_inf_nan=False)
    peak_process_rss_bytes: int = Field(gt=0)


class FileDigest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    sha256: Sha256
    size_bytes: int = Field(gt=0)


class BaselineDelta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    water_iou: FractionDelta | None
    mean_boundary_f1: FractionDelta | None


class HandoffManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1, 2] = 1
    status: Literal["HOLD"] = "HOLD"
    evidence_basis: Literal["reviewed_public_camera", "synthetic_fixture"]
    variant: OnnxVariant
    refreeze_receipt_sha256: Sha256 | None = None
    artifact_manifest_sha256: Sha256
    onnx_verification_sha256: Sha256
    calibration_probe_sha256: Sha256
    baseline_deltas: dict[str, BaselineDelta] = Field(default_factory=dict)
    target_checks: dict[str, TargetStatus] | None = None
    files: dict[str, FileDigest]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _target_table(
    checks: dict[str, TargetStatus], metrics: VisionLockedTestMetrics, benchmark: Benchmark,
) -> list[str]:
    rows = ["| Metric | Measured | Target | Result |", "| --- | --- | --- | --- |"]
    for key, label, threshold in WATER_QUALITY_TARGETS:
        value = getattr(metrics, key)
        measured = "Unavailable" if value is None else f"{value:.2%}"
        rows.append(f"| {label} | {measured} | >{threshold:.0%} | {checks[key]} |")
    rows.extend([
        f"| Warm ONNX graph p95 | {benchmark.warm_p95_ms:.2f} ms | <{MAX_GRAPH_P95_MS} ms | "
        f"{checks['warm_p95_ms']} |",
        f"| Peak benchmark RSS | {benchmark.peak_process_rss_bytes / 1_000_000:.2f} MB | "
        f"<{MAX_PROCESS_RSS_BYTES // 1_000_000} MB | {checks['peak_process_rss_bytes']} |",
        f"| ONNX file size | {benchmark.model_bytes / 1_000_000:.2f} MB | "
        f"<{MAX_ONNX_MODEL_BYTES // 1_000_000} MB | {checks['model_bytes']} |",
    ])
    return rows


def _card(
    manifest: HandoffManifest, metrics: VisionLockedTestMetrics, benchmark: Benchmark,
    *, checks: dict[str, TargetStatus], checkpoint: str, checkpoint_revision: str, rank: int | None,
) -> bytes:
    example = manifest.evidence_basis == "synthetic_fixture"
    has_hub_id = (
        not example and HUB_ID.fullmatch(checkpoint)
        and re.fullmatch(r"[0-9a-f]{40}", checkpoint_revision)
    )
    source = (
        f"Base model `{checkpoint}` at revision `{checkpoint_revision}`."
        if has_hub_id else "Check base model lineage against the original training dossier."
    )
    metadata = ["---", "pipeline_tag: image-segmentation", "tags:", "- onnx"]
    if has_hub_id:
        metadata.append(f'base_model: "{checkpoint}"')
    detail = [
        "---",
        "",
        "# HydroShield SegFormer ONNX candidate",
        "",
        "**Status** HOLD pending release review.",
        "**Evidence** Synthetic fixture." if example else "**Evidence** Reviewed public camera data.",
        "",
        "This export segments visible water for camera evidence review. Drinking-water decisions",
        "remain with qualified operators and laboratory procedures.",
        "",
        "## Model and input",
        "",
        source,
        f"Selected variant `{manifest.variant}`. Input side {benchmark.image_size} pixels.",
        "Read `preprocessing_contract.json` for RGB normalization, letterboxing, labels and threshold.",
        "",
        "## Evidence",
        "",
        f"The held-out evaluation covered {metrics.test_samples} frames across {metrics.test_groups} groups.",
        f"The graph benchmark used {benchmark.cpu_threads} CPU threads over {benchmark.measured_runs} runs on `{benchmark.device}`.",
        "",
        *_target_table(checks, metrics, benchmark),
        "",
        "Water pixel F1 is Dice. Boundary F1 is reported separately. Target checks use unrounded values.",
        "Graph timing excludes image decoding, preprocessing and service overhead.",
        "",
        "See `vision_metrics.json`, `runtime_benchmark.json` and baseline margins in `manifest.json`.",
        "The owner confirms derivative sharing rights and the approved private destination before Hub upload.",
        "Deployment requires a target-camera evaluation and signed release approval.",
        "",
    ]
    if rank:
        detail.insert(detail.index(source) + 1, f"Training used LoRA rank {rank}.")
    return ("\n".join(metadata + detail) + "\n").encode("utf-8")


def _validate_bindings(
    manifest: HandoffManifest,
    metrics: VisionLockedTestMetrics,
    preprocessing: PreprocessingContract,
    benchmark: Benchmark,
) -> None:
    model = manifest.files["model.onnx"]
    if metrics.evaluation_scope != "public_camera_grouped_onnx_test":
        raise ValueError("handoff requires the selected ONNX's complete locked evaluation")
    if preprocessing.label_mapping != {"background": 0, "water": 1, "ignore": 255}:
        raise ValueError("handoff has an unexpected segmentation label mapping")
    if (
        benchmark.model_sha256 != metrics.model_sha256
        or model.sha256 != metrics.model_sha256
        or benchmark.locked_test_report_sha256 != metrics.locked_report_sha256
        or benchmark.source_manifest_sha256 != metrics.source_manifest_sha256
        or benchmark.variant != manifest.variant
        or benchmark.input_sha256 != manifest.calibration_probe_sha256
        or benchmark.image_size != preprocessing.image_size
        or preprocessing.water_probability_threshold != metrics.mask_threshold
        or benchmark.model_bytes != model.size_bytes
    ):
        raise ValueError("ONNX, preprocessing, locked evaluation and benchmark do not match")
    if manifest.evidence_basis == "reviewed_public_camera" and manifest.refreeze_receipt_sha256 is None:
        raise ValueError("public camera handoff requires reviewed dataset lineage")
    if manifest.baseline_deltas and set(manifest.baseline_deltas) != set(FIXED_WATER_MASK_RULES):
        raise ValueError("unexpected fixed baselines in the locked ONNX report")
    if manifest.schema_version == 2 or manifest.target_checks is not None:
        expected = candidate_target_checks(
            metrics, warm_p95_ms=benchmark.warm_p95_ms,
            peak_process_rss_bytes=benchmark.peak_process_rss_bytes, model_bytes=benchmark.model_bytes,
        )
        if manifest.target_checks != expected:
            raise ValueError("candidate target checks differ from the locked metrics or benchmark")


@contextmanager
def _verified_handoff(
    path: Path, expected_sha256: str | None,
) -> Iterator[tuple[ZipFile, dict[str, str]]]:
    # Hash and read the same snapshot, including when the input path is replaced.
    data = path.read_bytes()
    archive_sha256 = _sha(data)
    if expected_sha256 is not None and archive_sha256 != expected_sha256:
        raise ValueError("archive differs from the expected SHA-256")
    with ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names) != len(FILES) + 1 or set(names) != FILES | {MANIFEST}:
            raise ValueError("unexpected, missing or duplicate handoff members")
        manifest = HandoffManifest.model_validate_json(archive.read(MANIFEST))
        if set(manifest.files) != FILES:
            raise ValueError("unexpected handoff inventory")
        for name, item in manifest.files.items():
            with archive.open(name) as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if archive.getinfo(name).file_size != item.size_bytes or digest != item.sha256:
                raise ValueError(f"handoff artifact differs from its inventory: {name}")
        _validate_bindings(
            manifest,
            VisionLockedTestMetrics.model_validate_json(archive.read("vision_metrics.json")),
            PreprocessingContract.model_validate_json(archive.read("preprocessing_contract.json")),
            Benchmark.model_validate_json(archive.read("runtime_benchmark.json")),
        )
        yield archive, {
            "archive_sha256": archive_sha256,
            "status": manifest.status,
            "variant": manifest.variant,
            "evidence_basis": manifest.evidence_basis,
        }


def verify_handoff(path: Path, *, expected_sha256: str | None = None) -> dict[str, str]:
    with _verified_handoff(path, expected_sha256) as (_, receipt):
        return receipt


def stage_handoff(path: Path, output_dir: Path, *, expected_sha256: str) -> dict[str, str]:
    """Write only the verified members to a fresh local directory."""
    if not expected_sha256 or not HASH.fullmatch(expected_sha256):
        raise ValueError("staging requires the recorded archive SHA-256")
    with _verified_handoff(path, expected_sha256) as (archive, receipt):
        output_dir.mkdir(parents=True, exist_ok=False)
        written = []
        try:
            # The manifest becomes visible after the artifacts have been written.
            for name in (*sorted(FILES), MANIFEST):
                target = output_dir / name
                with archive.open(name) as source, target.open("xb") as destination:
                    written.append(target)
                    copyfileobj(source, destination)
        except BaseException:
            for target in written:
                with suppress(OSError):
                    target.unlink(missing_ok=True)
            with suppress(OSError):
                output_dir.rmdir()
            raise
    return receipt


def _reviewed_receipt(bundle: Path | None, training: dict, manifest_sha256: str) -> str:
    receipt_hash = training.get("post_review_refreeze_receipt_sha256")
    if (
        bundle is None or training.get("mode") != "warm_train"
        or not isinstance(receipt_hash, str) or not HASH.fullmatch(receipt_hash)
    ):
        raise ValueError("handoff requires a warm run bound to reviewed dataset lineage and its reviewed bundle")
    reviewed = verify_reviewed_bundle(bundle)
    if receipt_hash != reviewed.receipt_sha256 or manifest_sha256 != reviewed.output_manifest_sha256:
        raise ValueError("handoff run and reviewed dataset lineage differ")
    return reviewed.receipt_sha256


def build_handoff(
    run_dir: Path, benchmark_path: Path, output: Path, *, variant: OnnxVariant,
    fixture: bool = False, reviewed_bundle: Path | None = None,
) -> dict[str, str]:
    if output.exists():
        raise FileExistsError(f"handoff archive already exists: {output}")
    dossier_bytes = (run_dir / "artifact_manifest.json").read_bytes()
    dossier = read_warm_dossier(run_dir)
    if dossier != TrainingArtifactManifest.model_validate_json(dossier_bytes):
        raise ValueError("training dossier changed while assembling the handoff")
    segmenter, metrics = open_candidate(run_dir, variant=variant)
    if metrics is None or metrics.evaluation_scope != "public_camera_grouped_onnx_test":
        raise ValueError("handoff requires the selected ONNX's complete locked evaluation")
    locked_bytes = (run_dir / "locked_test_report.json").read_bytes()
    parity_bytes = (run_dir / "onnx_verification/report.json").read_bytes()
    training_bytes = (run_dir / "training_report.json").read_bytes()
    locked = json.loads(locked_bytes)
    parity = json.loads(parity_bytes)
    training = json.loads(training_bytes)
    if (
        _sha(locked_bytes) != metrics.locked_report_sha256
        or _sha(dossier_bytes) != locked.get("artifact_manifest_sha256")
        or _sha(parity_bytes) != locked.get("onnx_verification_sha256")
        or _sha(training_bytes) != dossier.training_report.sha256
    ):
        raise ValueError("candidate evidence changed while assembling the handoff")
    refreeze = None if fixture else _reviewed_receipt(reviewed_bundle, training, metrics.source_manifest_sha256)
    benchmark = Benchmark.model_validate_json(benchmark_path.read_bytes())
    if benchmark.input_sha256 != parity.get("benchmark_input_sha256"):
        raise ValueError("benchmark input differs from the verified calibration probe")
    deltas = locked.get("onnx_baseline_deltas", {}).get(variant, {})
    rank = training.get("lora_rank")
    if type(rank) is not int or rank < 0:
        rank = None
    data = {
        "model.onnx": segmenter.model_path.read_bytes(),
        "preprocessing_contract.json": dossier.preprocessing_contract.model_dump_json(indent=2).encode(),
        "vision_metrics.json": metrics.model_dump_json(indent=2).encode(),
        "runtime_benchmark.json": benchmark.model_dump_json(indent=2).encode(),
    }
    checks = candidate_target_checks(
        metrics, warm_p95_ms=benchmark.warm_p95_ms,
        peak_process_rss_bytes=benchmark.peak_process_rss_bytes, model_bytes=benchmark.model_bytes,
    )
    manifest = HandoffManifest(
        schema_version=2, variant=variant, evidence_basis="synthetic_fixture" if fixture else "reviewed_public_camera",
        refreeze_receipt_sha256=refreeze,
        artifact_manifest_sha256=locked["artifact_manifest_sha256"],
        onnx_verification_sha256=locked["onnx_verification_sha256"],
        calibration_probe_sha256=parity["benchmark_input_sha256"],
        baseline_deltas={name: BaselineDelta.model_validate(item) for name, item in deltas.items()},
        target_checks=checks,
        files={name: FileDigest(sha256=_sha(item), size_bytes=len(item)) for name, item in data.items()},
    )
    _validate_bindings(manifest, metrics, dossier.preprocessing_contract, benchmark)
    data["README.md"] = _card(
        manifest, metrics, benchmark, checks=checks, checkpoint=dossier.training_contract.checkpoint,
        checkpoint_revision=dossier.training_contract.checkpoint_revision, rank=rank,
    )
    manifest = manifest.model_copy(update={"files": {
        **manifest.files, "README.md": FileDigest(sha256=_sha(data["README.md"]), size_bytes=len(data["README.md"])),
    }})
    data[MANIFEST] = (manifest.model_dump_json(indent=2) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="vision-handoff-", dir=output.parent) as directory:
        staged = Path(directory) / "candidate.zip"
        with ZipFile(staged, "w") as archive:
            for name, payload in sorted(data.items()):
                archive.writestr(ZipInfo(name, (2026, 1, 1, 0, 0, 0)), payload, compress_type=ZIP_DEFLATED)
        result = verify_handoff(staged)
        link(staged, output)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    operations = parser.add_subparsers(dest="operation", required=True)
    build = operations.add_parser("build")
    build.add_argument("--run-dir", type=Path, required=True)
    build.add_argument("--benchmark", type=Path, required=True)
    build.add_argument("--variant", choices=ONNX_VARIANTS, default="fp32")
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--reviewed-bundle", type=Path, help="refrozen bundle used by the warm run")
    build.add_argument("--fixture", action="store_true", help="Label a generated QA run as synthetic")
    verify = operations.add_parser("verify")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--expected-sha256")
    stage = operations.add_parser("stage", help="copy a verified archive into a new local review directory")
    stage.add_argument("--archive", type=Path, required=True)
    stage.add_argument("--expected-sha256", required=True)
    stage.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.operation == "build":
            result = build_handoff(
                args.run_dir, args.benchmark, args.output, variant=args.variant,
                fixture=args.fixture, reviewed_bundle=args.reviewed_bundle,
            )
        elif args.operation == "verify":
            result = verify_handoff(args.archive, expected_sha256=args.expected_sha256)
        else:
            result = stage_handoff(args.archive, args.output_dir, expected_sha256=args.expected_sha256)
    except (BadZipFile, OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
