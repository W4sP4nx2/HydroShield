"""Measure the standalone SegFormer ONNX graph on a local CPU profile."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import sys
from io import BytesIO
from pathlib import Path
from time import perf_counter

import numpy as np

from hydroshield.evaluation.onnx_parity import ONNX_VARIANTS, OnnxVariant
from hydroshield.vision_metrics import MAX_GRAPH_P95_MS, MAX_ONNX_MODEL_BYTES, MAX_PROCESS_RSS_BYTES


def benchmark_candidate(
    run_dir: Path, *, variant: OnnxVariant, warmups: int, runs: int, threads: int
) -> dict[str, object]:
    from hydroshield.evaluation.vision_preview import open_candidate
    from hydroshield.reviewed_bundle import sha256_file

    segmenter, metrics = open_candidate(run_dir, variant=variant)
    if metrics is None or metrics.evaluation_scope != "public_camera_grouped_onnx_test":
        raise ValueError("candidate benchmarking requires the complete locked ONNX test")
    verification = run_dir / "onnx_verification"
    probe = verification / "benchmark_input.npy"
    locked_bytes = (run_dir / "locked_test_report.json").read_bytes()
    if hashlib.sha256(locked_bytes).hexdigest() != metrics.locked_report_sha256:
        raise ValueError("locked ONNX test report changed before benchmarking")
    expected_parity_sha256 = json.loads(locked_bytes).get("onnx_verification_sha256")
    parity_bytes = (verification / "report.json").read_bytes()
    if hashlib.sha256(parity_bytes).hexdigest() != expected_parity_sha256:
        raise ValueError("ONNX verification report differs from the locked test")
    parity = json.loads(parity_bytes)
    if sha256_file(probe) != parity.get("benchmark_input_sha256"):
        raise ValueError("benchmark tensor differs from the verified calibration probe")
    result = benchmark(
        segmenter.model_path, probe, warmups=warmups, runs=runs, threads=threads, fixture=False,
        image_size=segmenter.image_size,
    )
    if result["model_sha256"] != metrics.model_sha256 or result["input_sha256"] != parity["benchmark_input_sha256"]:
        raise ValueError("candidate files changed during benchmarking")
    return {
        **result,
        "locked_test_report_sha256": metrics.locked_report_sha256,
        "source_manifest_sha256": metrics.source_manifest_sha256,
        "variant": variant,
    }


def benchmark(
    model: Path,
    input_path: Path,
    *,
    warmups: int,
    runs: int,
    threads: int,
    fixture: bool,
    image_size: int = 512,
    num_classes: int = 2,
) -> dict[str, object]:
    import onnx
    import onnxruntime as ort

    if min(warmups, threads) < 1 or runs < 20:
        raise ValueError("provide at least one warmup, one CPU thread and twenty measured runs")
    if num_classes < 2:
        raise ValueError("provide at least two segmentation classes")
    model_data = model.read_bytes()
    graph = onnx.load_model_from_string(model_data)
    if any(tensor.data_location == onnx.TensorProto.EXTERNAL for tensor in graph.graph.initializer):
        raise ValueError("benchmark requires a self-contained ONNX model")
    del graph
    input_data = input_path.read_bytes()
    values = np.load(BytesIO(input_data), allow_pickle=False)
    if (
        not isinstance(values, np.ndarray)
        or values.shape != (1, 3, image_size, image_size)
        or values.dtype != np.float32
        or not np.isfinite(values).all()
    ):
        raise ValueError(f"input must be a finite float32 .npy tensor shaped [1,3,{image_size},{image_size}]")
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = threads
    settings.inter_op_num_threads = 1
    started = perf_counter()
    session = ort.InferenceSession(model_data, settings, providers=["CPUExecutionProvider"])
    load_ms = (perf_counter() - started) * 1000
    if [item.name for item in session.get_inputs()] != ["pixel_values"]:
        raise ValueError("ONNX model must expose only pixel_values")
    names = ["logits", "embedding"]
    feeds = {"pixel_values": values}
    started = perf_counter()
    outputs = session.run(names, feeds)
    first_ms = (perf_counter() - started) * 1000
    logit_size = (image_size + 3) // 4
    if [item.shape for item in outputs] != [(1, num_classes, logit_size, logit_size), (1, 256)]:
        raise ValueError("unexpected logits or embedding shape from the ONNX model")
    if not all(np.isfinite(item).all() for item in outputs):
        raise ValueError("ONNX model outputs contain non-finite values")
    for _ in range(warmups):
        session.run(names, feeds)
    elapsed_ms = []
    for _ in range(runs):
        started = perf_counter()
        session.run(names, feeds)
        elapsed_ms.append((perf_counter() - started) * 1000)
    p50, p95 = (float(value) for value in np.percentile(elapsed_ms, [50, 95]))
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_rss_bytes = peak_rss if sys.platform == "darwin" else peak_rss * 1024
    model_bytes = len(model_data)
    model_sha256 = hashlib.sha256(model_data).hexdigest()
    input_sha256 = hashlib.sha256(input_data).hexdigest()
    return {
        "evidence_class": "fixture" if fixture else "candidate_runtime",
        "scope": "single-image CPU inference and benchmark process RSS",
        "device": f"{platform.system()} {platform.release()} {platform.machine()}",
        "provider": session.get_providers()[0],
        "onnxruntime": ort.__version__,
        "cpu_threads": threads,
        "image_size": image_size,
        "num_classes": num_classes,
        "model_sha256": model_sha256,
        "input_sha256": input_sha256,
        "model_bytes": model_bytes,
        "peak_process_rss_bytes": peak_rss_bytes,
        "warmup_runs": warmups,
        "measured_runs": runs,
        "load_ms": load_ms,
        "first_inference_ms": first_ms,
        "warm_p50_ms": p50,
        "warm_p95_ms": p95,
        "proposed_target_checks": {
            "warm_p95_under_100_ms": p95 < MAX_GRAPH_P95_MS,
            "peak_process_rss_under_450_mb": peak_rss_bytes < MAX_PROCESS_RSS_BYTES,
            "model_under_8_mb": model_bytes < MAX_ONNX_MODEL_BYTES,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run-dir", type=Path, help="Locked and tested candidate directory")
    source.add_argument("--model", type=Path, help="Standalone ONNX artifact")
    parser.add_argument("--input-npy", type=Path)
    parser.add_argument("--variant", choices=ONNX_VARIANTS, default="fp32")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--runs", type=int, default=40)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--num-classes", type=int, default=2, help="class count of a standalone export")
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    settings = {"warmups": args.warmups, "runs": args.runs, "threads": args.threads}
    if args.run_dir is not None:
        if args.input_npy is not None or args.fixture or args.num_classes != 2:
            parser.error("a candidate run supplies its own verified input and locked test evidence")
        result = benchmark_candidate(args.run_dir, variant=args.variant, **settings)
    else:
        if args.input_npy is None:
            parser.error("--model requires --input-npy")
        result = benchmark(
            args.model, args.input_npy, fixture=args.fixture, num_classes=args.num_classes, **settings,
        )
        if not args.fixture:
            result["evidence_class"] = "standalone_runtime"
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
