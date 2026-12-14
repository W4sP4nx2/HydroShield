"""Offline engineering smoke for the pinned SegFormer-B0 weights on generated inputs."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import onnxruntime
import torch

from backend.app.vision import OnnxSegmenter
from backend.app.vision.preprocess import (
    PreprocessedFrame,
    PreprocessConfig,
    SpatialTransform,
    letterbox_transform,
    preprocess_rgb_image,
)
from hydroshield.evaluation import compact_onnx
from hydroshield.evaluation.onnx_parity import compare_outputs as compare_onnx_outputs
from hydroshield.pipelines.segformer_lora import LoRALinear, save_adapter_and_merge
from hydroshield.pipelines.train_segformer_mvp import (
    SegformerEdgeExport,
    TrainSettings,
    build_binary_model,
    configure_optimizer,
    export_fixed_onnx,
    train_epoch,
)
from hydroshield.pipelines.verify_segformer_export import (
    ABSOLUTE_TOLERANCE,
    COMPACT_MODEL_LIMIT_BYTES,
    MASK_DISAGREEMENT_LIMIT,
    RELATIVE_TOLERANCE,
)
from hydroshield.reviewed_bundle import sha256_file

BASE = "nvidia/segformer-b0-finetuned-ade-512-512"
REVISION = "489d5cd81a0b59fab9b7ea758d3548ebe99677da"
WEIGHTS_SHA256 = "6ae39addd01de6b1b8bde2cf677d43a5cd733424b8d186de3f95d1c51fee23f9"
RTOL = 1e-4
ATOL = 1e-5


def generated_batch(size: int, count: int) -> dict[str, torch.Tensor]:
    rows, columns = np.indices((size, size))
    rng = np.random.default_rng(20261210)
    frames, targets = [], []
    for index in range(count):
        water = rows >= size // 2 + (columns - size // 2) // (10 + index) + 8 * index
        colors = np.where(water[..., None], [27, 78, 110], [132, 119, 85])
        rgb = np.clip(colors + rng.integers(-15, 16, size=colors.shape), 0, 255).astype(np.uint8)
        frames.append(preprocess_rgb_image(rgb, PreprocessConfig(image_size=size)).tensor)
        target = water.astype(np.int64)
        target[:, :4] = 255
        targets.append(target)
    return {
        "pixel_values": torch.from_numpy(np.concatenate(frames)),
        "labels": torch.from_numpy(np.stack(targets)),
    }


def outputs(model, frame: torch.Tensor) -> tuple[np.ndarray, np.ndarray]:
    with torch.inference_mode():
        logits, embedding = SegformerEdgeExport(model.eval())(frame)
    return logits.numpy(), embedding.numpy()


def compare_outputs(expected, observed) -> dict[str, float]:
    differences = {}
    for name, before, after in zip(("logits", "embedding"), expected, observed, strict=True):
        if before.shape != after.shape or not np.isfinite(after).all():
            raise ValueError(f"unexpected {name} shape or non-finite values")
        np.testing.assert_allclose(after, before, rtol=RTOL, atol=ATOL)
        differences[name] = float(np.max(np.abs(after - before)))
    return differences


def optimizer_probe(model_dir: Path, settings: TrainSettings):
    torch.manual_seed(settings.seed)
    device = torch.device("cpu")
    model = build_binary_model(str(model_dir), settings.checkpoint_revision).to(device)
    if tuple(model.config.depths) != (2, 2, 2, 2) or model.config.num_labels != 2:
        raise ValueError("expected the full B0 encoder and binary decoder")
    optimizer = configure_optimizer(model, settings)
    layers = [layer for layer in model.modules() if isinstance(layer, LoRALinear)]
    assert len(layers) == 16 and all(layer.rank == 8 for layer in layers)
    frozen = {
        name: parameter.detach().clone()
        for name, parameter in model.named_parameters() if not parameter.requires_grad
    }
    trainable = sum(parameter.numel() for parameter in model.parameters() if parameter.requires_grad)
    before_decoder = model.decode_head.classifier.weight.detach().clone()
    count = settings.batch_size * settings.gradient_accumulation_steps
    generated = generated_batch(settings.image_size, count)
    batches = [
        {key: value[offset:offset + settings.batch_size] for key, value in generated.items()}
        for offset in range(0, count, settings.batch_size)
    ]
    step_started = perf_counter()
    loss, gradient = train_epoch(
        model, batches, optimizer, device, gradient_accumulation_steps=settings.gradient_accumulation_steps,
    )
    step_seconds = perf_counter() - step_started
    step_counts = {int(state["step"].item()) for state in optimizer.state.values()}
    if (
        step_counts != {1}
        or not gradient["finite"] or not gradient["nonzero"] or not np.isfinite(loss)
        or not any(torch.count_nonzero(layer.lora_up.weight).item() for layer in layers)
        or torch.equal(model.decode_head.classifier.weight, before_decoder)
        or any(not torch.equal(value, model.get_parameter(name)) for name, value in frozen.items())
    ):
        raise ValueError("fixture optimizer step violated the rank-8 update contract")
    frame = generated["pixel_values"][:1].clone()
    return model, frame, {
        "batch_input_shape": list(batches[0]["pixel_values"].shape),
        "batch_label_shape": list(batches[0]["labels"].shape),
        "rank": 8, "lora_projections": len(layers), "trainable_parameters": trainable,
        "optimizer_updates": 1, "accumulation_batches": len(batches), "generated_frames": count,
        "generated_loss": loss, "gradient": gradient, "fp32_step_seconds": round(step_seconds, 3),
        "frozen_weights_preserved": True,
    }


def generated_export_frames(size: int) -> Iterator[PreprocessedFrame]:
    shapes = ((384, 640), (512, 512), (560, 440), (320, 512), (650, 410))
    rng = np.random.default_rng(18427)
    for index, (height, width) in enumerate(shapes):
        rows, columns = np.indices((height, width))
        boundary = height * (0.2 + 0.13 * index) + 15 * np.cos(columns / (13 + index))
        water_color = [24 + 17 * index, 62 + 2 * index, 123 - 7 * index]
        ground_color = [140 - 8 * index, 120, 87 + 6 * index]
        colors = np.where((rows > boundary)[..., None], water_color, ground_color)
        rgb = np.clip(colors + rng.integers(-20, 21, size=colors.shape), 0, 255).astype(np.uint8)
        yield preprocess_rgb_image(rgb, PreprocessConfig(image_size=size))


def probe_compact_export(
    graph: Path,
    compact_path: Path,
    write_variant: Callable[[Path, Path], int],
    samples: list[tuple[np.ndarray, SpatialTransform, dict[str, np.ndarray]]],
) -> dict:
    initializer_count = write_variant(graph, compact_path)
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    session = onnxruntime.InferenceSession(
        str(compact_path), options, providers=["CPUExecutionProvider"],
    )
    names = [output.name for output in session.get_outputs()]
    segmenter = OnnxSegmenter(graph, conformal_qhat=None, image_size=samples[0][1].target_size)
    reports = []
    for tensor, transform, expected in samples:
        values = dict(zip(names, session.run(names, {"pixel_values": tensor}), strict=True))
        parity = compare_onnx_outputs(
            expected, values, absolute_tolerance=ABSOLUTE_TOLERANCE,
            relative_tolerance=RELATIVE_TOLERANCE,
        )
        reference = segmenter.restore_water_probability(expected["logits"], transform) >= 0.5
        actual = segmenter.restore_water_probability(values["logits"], transform) >= 0.5
        fraction = float(np.mean(reference != actual))
        reports.append({
            "original_shape": [transform.original_height, transform.original_width],
            "output_parity": parity.to_dict(),
            "mask_disagreement_fraction": fraction,
            "passed": parity.passed and fraction <= MASK_DISAGREEMENT_LIMIT,
        })

    model_bytes = compact_path.stat().st_size
    size_pass = model_bytes < COMPACT_MODEL_LIMIT_BYTES
    return {
        "status": "PASS" if size_pass and all(report["passed"] for report in reports) else "FAIL",
        "file_bytes": model_bytes, "exclusive_size_limit_bytes": COMPACT_MODEL_LIMIT_BYTES,
        "size_pass": size_pass, "sha256": sha256_file(compact_path),
        "converted_weight_initializers": initializer_count,
        "output_parity": reports[0]["output_parity"],
        "mask_disagreement_fraction": reports[0]["mask_disagreement_fraction"],
        "mask_disagreement_limit": MASK_DISAGREEMENT_LIMIT,
        "additional_generated_probes": reports[1:],
    }


def profile_signed_service(compact: Path, output: Path, *options: str) -> dict:
    project = Path(__file__).resolve().parents[1]
    serving_harness = Path(__file__).with_name("run_signed_vision_rehearsal.py").resolve()
    expected_model = sha256_file(compact)
    service = subprocess.run([
        sys.executable, str(serving_harness), "--fixture-model", str(compact),
        "--output", str(output), *options,
    ], cwd=project, check=False, timeout=600)
    if not output.is_file():
        service.check_returncode()
        raise RuntimeError("signed service test did not write a receipt")
    report = json.loads(output.read_bytes())
    if report["healthy_revision"]["model_sha256"] != expected_model:
        raise ValueError("signed staging test did not use the measured compact graph")
    if report["status"] == "PASS":
        service.check_returncode()
    return report


def profile_paced_runtime(compact: Path, arrival_rates: tuple[int, ...]) -> dict:
    profiles = {}
    for slots in (2, 1):
        report = profile_signed_service(
            compact, compact.with_name(f"paced-service-{slots}.json"),
            "--cold-starts", "1", "--endurance-seconds", "15",
            "--fixture-inference-slots", str(slots), "--arrival-rates", *(str(rate) for rate in arrival_rates),
        )
        if report["load_server"]["vision_max_inferences"] != slots:
            raise ValueError("signed paced service ran with the wrong inference limit")
        profiles[f"{slots}_slots"] = report
    return {
        "signed_paced_services": profiles,
        "status": "PASS" if all(report["status"] == "PASS" for report in profiles.values()) else "FAIL",
    }


def profile_runtime(graph: Path, compact: Path, tensor: np.ndarray) -> dict:
    """Use one fresh process per CPU measurement and a separate loopback service."""
    project = Path(__file__).resolve().parents[1]
    probe = graph.with_name("generated-benchmark-input.npy")
    np.save(probe, tensor, allow_pickle=False)
    digests = {model: sha256_file(model) for model in (graph, compact)}
    expected_input = sha256_file(probe)
    model_runs = []
    for trial, threads in enumerate((1, 4, 6, 6, 4), start=1):
        profiles = (("fp32", graph), ("int16_weights", compact))
        if trial % 2 == 0:
            profiles = profiles[::-1]
        for variant, model in profiles:
            output = graph.with_name(f"runtime-{trial}-{variant}.json")
            subprocess.run([
                sys.executable, "-m", "hydroshield.evaluation.benchmark_onnx",
                "--fixture", "--model", str(model), "--input-npy", str(probe),
                "--threads", str(threads), "--output", str(output),
            ], cwd=project, check=True, stdout=subprocess.DEVNULL, timeout=120)
            report = json.loads(output.read_bytes())
            if report["model_sha256"] != digests[model] or report["input_sha256"] != expected_input:
                raise ValueError("CPU fixture benchmark did not use the expected graph and input")
            model_runs.append({"variant": variant, "trial": trial, **report})

    report = profile_signed_service(compact, graph.with_name("full-size-signed-service.json"))
    return {
        "model_benchmarks": model_runs,
        "signed_compact_service": report,
        "status": report["status"],
    }


def run(
    model_dir: Path, config_path: Path, *, benchmark_runtime: bool = False,
    arrival_rates: tuple[int, ...] = (),
) -> dict:
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    model_dir = model_dir.resolve()
    model_files = {
        name: sha256_file(model_dir / name)
        for name in ("model.safetensors", "config.json", "preprocessor_config.json")
    }
    if model_files["model.safetensors"] != WEIGHTS_SHA256:
        raise ValueError("the local weights do not match the pinned NVIDIA revision")
    overfit = TrainSettings.from_yaml(config_path, "overfit_gate")
    warm = TrainSettings.from_yaml(config_path, "warm_training")
    for profile, batch_size, accumulation in ((overfit, 10, 1), (warm, 4, 4)):
        if (
            profile.checkpoint != BASE or profile.checkpoint_revision != REVISION
            or (profile.image_size, profile.lora_rank) != (512, 8)
            or (profile.batch_size, profile.gradient_accumulation_steps) != (batch_size, accumulation)
        ):
            raise ValueError("expected the pinned rank-8, 512 px MaSTr1325 training settings")

    started = perf_counter()
    torch.set_num_threads(4)
    overfit_model, overfit_frame, overfit_result = optimizer_probe(model_dir, overfit)
    del overfit_model, overfit_frame
    model, frame, warm_result = optimizer_probe(model_dir, warm)
    before_merge = outputs(model, frame)
    with TemporaryDirectory(prefix="hydroshield-generated-rank8-") as directory:
        root = Path(directory)
        adapter = root / "generated-lora.safetensors"
        checkpoint = root / "checkpoint"
        graph = root / "generated-model.onnx"
        save_adapter_and_merge(model, adapter, f"{BASE}@{REVISION}")
        merged = outputs(model, frame)
        merge_error = compare_outputs(before_merge, merged)
        model.save_pretrained(checkpoint, safe_serialization=True)
        restored = build_binary_model(str(checkpoint))
        reload_error = compare_outputs(merged, outputs(restored, frame))
        export_fixed_onnx(restored, graph, image_size=warm.image_size)
        session = onnxruntime.InferenceSession(str(graph), providers=["CPUExecutionProvider"])
        graph_inputs = [item.name for item in session.get_inputs()]
        names = [output.name for output in session.get_outputs()]
        if names != ["logits", "embedding"]:
            raise ValueError("ONNX output names differ from the edge contract")
        observed = session.run(names, {"pixel_values": frame.numpy()})
        onnx_error = compare_outputs(merged, observed)
        mask_changes = int(np.count_nonzero(
            (merged[0][:, 1] >= merged[0][:, 0]) != (observed[0][:, 1] >= observed[0][:, 0])
        ))
        if mask_changes:
            raise ValueError("ONNX changed the fixed probe mask")
        size = warm.image_size
        samples = [
            (frame.numpy(), letterbox_transform((size, size), size), dict(zip(names, merged, strict=True))),
        ]
        for sample in generated_export_frames(size):
            expected = outputs(restored, torch.from_numpy(sample.tensor))
            samples.append((sample.tensor, sample.transform, dict(zip(names, expected, strict=True))))
        fp16 = probe_compact_export(
            graph, graph.with_name("generated-model-fp16.onnx"),
            compact_onnx.write_fp16_weight_variant, samples,
        )
        compact = graph.with_name("generated-model-int16.onnx")
        int16 = probe_compact_export(graph, compact, compact_onnx.write_int16_weight_variant, samples)
        exported = {
            name: {"sha256": sha256_file(path), "bytes": path.stat().st_size}
            for name, path in (
                ("adapter", adapter), ("merged_weights", checkpoint / "model.safetensors"), ("onnx", graph),
            )
        }
        del session, restored, model
        runtime = None
        if int16["status"] == "PASS":
            if arrival_rates:
                runtime = profile_paced_runtime(compact, arrival_rates)
            elif benchmark_runtime:
                runtime = profile_runtime(graph, compact, frame.numpy())
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "schema_version": 1,
        "status": int16["status"] if runtime is None else runtime["status"],
        "evidence_class": "generated_input_pretrained_base_smoke",
        "recorded_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "base_checkpoint": {"model_id": BASE, "revision": REVISION, "source_sha256": model_files},
        "profile_sha256": sha256_file(config_path),
        "smoke_source_sha256": sha256_file(Path(__file__)),
        "compact_codec_sha256": sha256_file(Path(compact_onnx.__file__)),
        "environment": {
            "device": "cpu", "os": platform.system(), "machine": platform.machine(),
            "python": platform.python_version(), "torch": torch.__version__,
            "transformers": version("transformers"), "onnxruntime": version("onnxruntime"),
            "torch_threads": torch.get_num_threads(),
            "peak_rss_bytes": rss if platform.system() == "Darwin" else rss * 1024,
        },
        "training_probes": {"overfit_batch": overfit_result, "warm_accumulation": warm_result},
        "export_probe": {
            "graph_inputs": graph_inputs,
            "graph_outputs": names,
            "logits_shape": list(observed[0].shape), "embedding_shape": list(observed[1].shape),
            "merge_max_abs": merge_error, "checkpoint_reload_max_abs": reload_error,
            "onnx_max_abs": onnx_error, "changed_probe_mask_cells": mask_changes,
            "comparison_rtol": RTOL, "comparison_atol": ATOL,
            "fp16_weight_storage": fp16,
            "int16_weight_storage": int16,
            "deleted_fixture_artifacts": exported,
        },
        **({"runtime_profile": runtime} if runtime is not None else {}),
        "total_seconds": round(perf_counter() - started, 3),
        "claim_scope": "One FP32 CPU update per planned batch profile on generated inputs, followed by export parity.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--training-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    runtime_modes = parser.add_mutually_exclusive_group()
    runtime_modes.add_argument("--benchmark-runtime", action="store_true", help="Measure CPU speed and signed loopback serving")
    runtime_modes.add_argument("--arrival-rates", type=int, nargs="+", default=(), help="Compare signed serving at fixed mixed requests per second")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a fresh output path")
    if any(rate < 1 for rate in args.arrival_rates):
        parser.error("arrival rates must be positive")
    report = run(
        args.model_dir, args.training_config, benchmark_runtime=args.benchmark_runtime,
        arrival_rates=tuple(args.arrival_rates),
    )
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, allow_nan=False, indent=2) + "\n")
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
