"""Measure the approved camera inference workload in a fresh process.

The warm latency includes verified frame reads, decoding, quality checks,
preprocessing, ONNX inference and result construction. Peak RSS is the process
high-water mark through startup, warmup and measurement. HTTP, RAG and overload
behavior are outside this benchmark.
"""

from __future__ import annotations

import argparse
import os
import resource
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Barrier
from time import perf_counter
from typing import TYPE_CHECKING

from backend.app.schemas import resolve_frame_path
from hydroshield.camera_runtime import collect_runtime_identity, device_label
from hydroshield.vision_capture import VisionCapture, VisionCaptureIndex

if TYPE_CHECKING:
    from hydroshield.vision_target_sources import TargetRuntimeEvidence


def read_bound_bytes(path: Path, expected_sha256: str, description: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"{description} differs from its recorded SHA-256")
    return data


def read_capture(
    root: Path, relative_path: str, capture: VisionCapture,
) -> bytes:
    requested = root / relative_path
    resolved = resolve_frame_path(str(requested), root)
    if resolved != requested:
        raise ValueError(f"benchmark capture redirects away from the indexed path: {capture.record_id}")
    with resolved.open("rb") as stream:
        data = stream.read(capture.frame_bytes + 1)
    if len(data) != capture.frame_bytes or sha256(data).hexdigest() != capture.frame_sha256:
        raise ValueError(f"benchmark capture bytes differ from the index: {capture.record_id}")
    return data


def benchmark(
    *,
    acceptance_path: Path,
    acceptance_sha256: str,
    model_path: Path,
    calibration_path: Path,
    capture_index_path: Path,
    data_root: Path,
    inference_requests: int,
    warmups: int,
) -> TargetRuntimeEvidence:
    if inference_requests < 1 or warmups < 1:
        raise ValueError("requests and warmups must be positive")

    from hydroshield.vision_target_sources import (
        FrozenCalibration,
        TargetRuntimeEvidence,
        TargetVisionApproval,
    )

    acceptance = TargetVisionApproval.model_validate_json(
        read_bound_bytes(acceptance_path, acceptance_sha256, "acceptance contract")
    )
    device = device_label()
    if device != acceptance.measured_device:
        raise ValueError("local device differs from the approved benchmark device")

    calibration = FrozenCalibration.model_validate_json(
        read_bound_bytes(calibration_path, acceptance.calibration_sha256, "vision calibration")
    )
    index = VisionCaptureIndex.model_validate_json(
        read_bound_bytes(
            capture_index_path, acceptance.benchmark_capture_index_sha256, "benchmark capture index",
        )
    )
    scope = (acceptance.jurisdiction, acceptance.basin_id, acceptance.station_id)
    captures = sorted(index.frames.items())
    if any(
        (capture.jurisdiction, capture.basin_id, capture.station_id) != scope
        or capture.camera_id not in acceptance.camera_ids
        for _, capture in captures
    ):
        raise ValueError("benchmark capture index includes unapproved camera scope")

    slots = acceptance.max_concurrent_inferences
    if inference_requests < max(len(captures), slots):
        raise ValueError("requests must cover every benchmark frame and every configured inference slot")
    import numpy as np

    from backend.app.vision.onnx_segmenter import OnnxSegmenter
    from backend.app.vision.preprocess import SensorDegradedError

    runtime_identity = collect_runtime_identity()
    root = data_root.resolve(strict=True)
    segmenter = OnnxSegmenter(
        model_path,
        conformal_qhat=calibration.conformal_qhat,
        mask_threshold=calibration.mask_threshold,
        model_sha256=acceptance.model_sha256,
        cpu_threads=acceptance.cpu_threads,
        max_concurrent_inferences=slots,
    )
    segmenter.ensure_ready()

    def inspect_capture(request: int) -> None:
        name, capture = captures[request % len(captures)]
        try:
            segmenter.inspect_frame_bytes(read_capture(root, name, capture))
        except SensorDegradedError as exc:
            raise ValueError(f"benchmark capture is unusable: {capture.record_id}: {exc}") from exc

    for request in range(warmups):
        inspect_capture(request)

    # Each worker starts together, then submits its next request on completion.
    start = Barrier(slots, timeout=30)

    def measure_worker(worker: int) -> list[float]:
        start.wait()
        latencies = []
        for request in range(worker, inference_requests, slots):
            started = perf_counter()
            inspect_capture(request)
            latencies.append((perf_counter() - started) * 1000)
        return latencies

    with ThreadPoolExecutor(max_workers=slots) as workers:
        latencies = [
            latency for batch in workers.map(measure_worker, range(slots))
            for latency in batch
        ]
    p95 = float(np.percentile(latencies, 95))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return TargetRuntimeEvidence(
        schema_version=2,
        evidence_class="target_camera_inference_runtime",
        acceptance_contract_sha256=acceptance_sha256,
        model_sha256=acceptance.model_sha256,
        calibration_sha256=acceptance.calibration_sha256,
        edge_profile=acceptance.edge_profile,
        measured_device=device,
        runtime_identity=runtime_identity,
        cpu_threads=acceptance.cpu_threads,
        max_concurrent_inferences=slots,
        inference_requests=len(latencies),
        p95_ms=p95,
        peak_rss_bytes=rss if sys.platform == "darwin" else rss * 1024,
        capture_index_sha256=acceptance.benchmark_capture_index_sha256,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("device", help="show the actual local device label for the acceptance contract")
    measure = modes.add_parser("measure", help="write a measured runtime receipt from verified inputs")
    measure.add_argument("--acceptance", required=True, type=Path)
    measure.add_argument("--acceptance-sha256", required=True)
    measure.add_argument("--model", required=True, type=Path)
    measure.add_argument("--calibration", required=True, type=Path)
    measure.add_argument("--capture-index", required=True, type=Path)
    measure.add_argument("--data-root", required=True, type=Path)
    measure.add_argument("--requests", type=int, default=100)
    measure.add_argument("--warmups", type=int, default=5)
    measure.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        if args.mode == "device":
            print(device_label())
            return 0
        if os.path.lexists(args.output):
            raise FileExistsError(f"runtime receipt already exists: {args.output}")
        result = benchmark(
            acceptance_path=args.acceptance,
            acceptance_sha256=args.acceptance_sha256,
            model_path=args.model,
            calibration_path=args.calibration,
            capture_index_path=args.capture_index,
            data_root=args.data_root,
            inference_requests=args.requests,
            warmups=args.warmups,
        )
        with NamedTemporaryFile(dir=args.output.parent, mode="w", encoding="utf-8") as staged:
            staged.write(result.model_dump_json(indent=2) + "\n")
            staged.flush()
            os.link(staged.name, args.output)
    except (OSError, ValueError, ImportError, RuntimeError) as exc:
        print(f"Target camera benchmark stopped. {exc}", file=sys.stderr)
        return 2
    print(f"Saved target camera runtime measurements to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
