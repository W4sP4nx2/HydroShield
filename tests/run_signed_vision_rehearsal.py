"""Exercise the signed synthetic vision route over loopback with disposable state.

Run from the project checkout with PYTHONPATH=src:., for example:
    .venv/bin/python tests/run_signed_vision_rehearsal.py --output /tmp/vision.json
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from itertools import count
import json
import multiprocessing
import os
from pathlib import Path
import platform
import resource
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter

import httpx
import numpy as np

ROUTE = "/v1/vision/analyze"
REQUEST = {
    "frame_path": "synthetic_frame.png",
    "basin_id": "basin-1",
    "jurisdiction": "utility-1",
    "case_time_utc": "2024-12-31T00:00:00Z",
    "reference_line_y_px": 90,
    "meters_per_pixel": 0.01,
}
MIX = ("usable", "usable", "degraded", "usable", "wrong_scope")
SERVING_SOURCES = (
    "backend/app/main.py",
    "backend/app/services.py",
    "backend/app/api/guards.py",
    "backend/app/api/system.py",
    "backend/app/api/cases.py",
    "backend/app/api/evidence.py",
    "backend/app/api/reviews.py",
    "backend/app/api/vision.py",
    "backend/app/rag/retrieval.py",
    "backend/app/rag/grounding_gate.py",
    "backend/app/rag/qdrant_store.py",
    "backend/app/rag/ollama_synthesizer.py",
    "src/hydroshield/case_engine.py",
    "backend/app/release.py",
    "backend/app/schemas.py",
    "backend/app/settings.py",
    "backend/app/vision/onnx_segmenter.py",
    "backend/app/vision/preprocess.py",
    "src/hydroshield/evaluation/vision_preview.py",
    "src/hydroshield/release_bundle.py",
    "src/hydroshield/vision_capture.py",
    "src/hydroshield/vision_target.py",
    "tests/test_readiness.py",
)


def write_revision(
    directory: Path, revision: str, *, incompatible: bool = False, fixture_model: Path | None = None,
) -> tuple[dict, bytes]:
    from PIL import Image

    from hydroshield.evaluation.vision_preview import create_fixture
    from hydroshield.release_bundle import sign_bundle
    from test_readiness import _add_capture_index, _write_test_bundle

    directory.mkdir()
    bundle, bundle_path, key = _write_test_bundle(directory)
    segmenter, frame, _ = create_fixture(directory)
    if incompatible:
        segmenter.model_path.write_bytes(b"Synthetic incompatible ONNX bytes")
    elif fixture_model is not None:
        segmenter.model_path.write_bytes(fixture_model.read_bytes())
    Image.new("RGB", (128, 128)).save(directory / "degraded.png")

    calibration = directory / "vision_calibration.json"
    calibration.write_text(json.dumps({
        "schema_version": 1,
        "status": "frozen",
        "conformal_qhat": 0.15,
        "mask_threshold": 0.5,
    }), encoding="utf-8")
    model_digest = sha256(segmenter.model_path.read_bytes()).hexdigest()
    bundle.update(
        release_id=revision,
        vision_use="synthetic_fixture",
        feature_flags={"vision": True, "rag": True},
    )
    bundle["artifacts"].extend([
        {"role": "vision_model", "path": segmenter.model_path.name, "sha256": model_digest},
        {
            "role": "vision_calibration",
            "path": calibration.name,
            "sha256": sha256(calibration.read_bytes()).hexdigest(),
        },
    ])
    _add_capture_index(bundle, directory, frame, directory / "degraded.png")
    signed = json.dumps(sign_bundle(bundle, key)).encode()
    bundle_path.write_bytes(signed)
    return {
        "release_id": revision,
        "release_bundle_sha256": sha256(signed).hexdigest(),
        "model_sha256": model_digest,
        "model_bytes": segmenter.model_path.stat().st_size,
        "frame_sha256": sha256(frame.read_bytes()).hexdigest(),
    }, key


def serve(
    directory: Path, key: bytes, listener: socket.socket, stopped, stats: Path,
    *, fixture_inference_slots: int | None,
) -> None:
    import uvicorn

    from backend.app.main import build_services, create_app
    from test_readiness import _test_settings

    settings = _test_settings(directory, directory / "release_bundle.json", key)
    if fixture_inference_slots is not None:
        settings = replace(settings, vision_max_inferences=fixture_inference_slots)
    app = create_app(build_services(settings))
    server = uvicorn.Server(uvicorn.Config(
        app, access_log=False, log_level="error", loop="asyncio", proxy_headers=False,
        timeout_graceful_shutdown=5,
    ))

    def stop() -> None:
        stopped.wait()
        server.should_exit = True

    Thread(target=stop, daemon=True).start()
    server.run(sockets=[listener])
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    stats.write_text(json.dumps({
        "peak_server_rss_bytes": rss if sys.platform == "darwin" else rss * 1024,
        "onnx_session_loaded": app.state.services.segmenter.loaded,
        "vision_cpu_threads": settings.vision_cpu_threads,
        "vision_max_inferences": settings.vision_max_inferences,
    }), encoding="utf-8")


@asynccontextmanager
async def running_revision(directory: Path, key: bytes, *, fixture_inference_slots: int | None = None):
    context = multiprocessing.get_context("spawn")
    stopped = context.Event()
    metrics: dict = {}
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        path = directory / "last_server_metrics.json"
        path.unlink(missing_ok=True)
        server = context.Process(
            target=serve, args=(directory, key, listener, stopped, path),
            kwargs={"fixture_inference_slots": fixture_inference_slots},
        )
        started = perf_counter()
        server.start()
        try:
            limits = httpx.Limits(max_keepalive_connections=16, max_connections=16)
            async with httpx.AsyncClient(base_url=origin, limits=limits, timeout=10, trust_env=False) as client:
                while perf_counter() - started < 15 and server.is_alive():
                    try:
                        health = (await client.get("/health", timeout=0.25)).raise_for_status().json()
                        break
                    except httpx.TransportError:
                        await asyncio.sleep(0.025)
                else:
                    raise RuntimeError(f"Could not start signed fixture service for {directory.name}")
                metrics["health_startup_ms"] = round((perf_counter() - started) * 1000, 2)
                metrics["health"] = {key: health[key] for key in (
                    "service_status", "release_id", "analysis_enabled", "model_configured"
                )}
                yield client, metrics
        finally:
            stopped.set()
            server.join(8)
            if server.is_alive():
                server.terminate()
                server.join(4)
                if server.is_alive():
                    server.kill()
                    server.join()
                raise RuntimeError("The fixture server failed to shut down cleanly")
            if server.exitcode != 0 or not path.is_file():
                raise RuntimeError(f"Fixture server exited without metrics: {server.exitcode}")
            metrics.update(json.loads(path.read_text(encoding="utf-8")))


def response_matches(
    kind: str, response: httpx.Response, *, check_toy_geometry: bool = True,
) -> bool:
    expected_code = {"wrong_scope": 403, "busy": 503}.get(kind, 200)
    if response.status_code != expected_code or response.headers.get("cache-control") != "no-store":
        return False
    try:
        result = response.json()
    except ValueError:
        return False
    if not isinstance(result, dict):
        return False
    if kind == "wrong_scope":
        return result.get("detail") == "Vision scope is not approved by the active release"
    if kind == "busy":
        detail = result.get("detail")
        return (
            isinstance(detail, dict)
            and detail.get("code") == "VISION_INFERENCE_BUSY"
            and response.headers.get("retry-after") == "1"
        )
    capture = result.get("capture")
    if (
        not isinstance(capture, dict)
        or capture.get("station_id") != "station-1"
        or capture.get("camera_id") != "camera-1"
        or capture.get("record_id") != ("capture-2" if kind == "degraded" else "capture-1")
        or "alert_card" not in result or result["alert_card"] is not None
    ):
        return False
    if kind == "degraded":
        return result.get("status") == "SENSOR_DEGRADED" and "vision" in result and result["vision"] is None
    vision = result.get("vision")
    return (
        result.get("status") == "NEEDS_HUMAN_REVIEW"
        and isinstance(vision, dict)
        and isinstance(vision.get("water_fraction"), (int, float))
        and 0.0 <= vision["water_fraction"] <= 1.0
        and isinstance(vision.get("water_probability"), (int, float))
        and 0.0 <= vision["water_probability"] <= 1.0
        and isinstance(vision.get("shoreline_points"), list)
        and (
            not check_toy_geometry
            or (0.44 <= vision["water_fraction"] <= 0.50 and bool(vision["shoreline_points"]))
        )
        and "embedding" not in vision
    )


def latency_summary(latencies: list[float]) -> dict:
    if not latencies:
        return {}
    return {
        f"p{percentile}_ms": round(float(np.percentile(latencies, percentile)), 2)
        for percentile in (50, 95)
    }


async def readiness_probe(client: httpx.AsyncClient, *, expected_release: str | None) -> dict:
    started = perf_counter()
    response = await client.get("/ready")
    elapsed_ms = round((perf_counter() - started) * 1000, 2)
    body = response.json()
    detail = body.get("detail")
    code = detail.get("code") if isinstance(detail, dict) else None
    if expected_release is None:
        verified = response.status_code == 503 and code == "VISION_RUNTIME_NOT_READY"
    else:
        verified = (
            response.status_code == 200
            and body.get("status") == "READY"
            and body.get("release_id") == expected_release
        )
    vision_response = await client.get("/v1/vision/readiness")
    vision = vision_response.json()
    vision_verified = (
        vision_response.status_code == 200
        and vision_response.headers.get("cache-control") == "no-store"
        and vision.get("model_configured") is True
    )
    if expected_release is None:
        vision_verified = (
            vision_verified
            and vision.get("service_status") == "NOT_READY"
            and vision.get("analysis_enabled") is False
            and vision.get("blockers") == ["VISION_RUNTIME_NOT_READY"]
        )
    else:
        vision_verified = (
            vision_verified
            and vision.get("service_status") == "READY"
            and vision.get("analysis_enabled") is True
            and vision.get("release_id") == expected_release
            and vision.get("blockers") == []
        )
    return {
        "http_status": response.status_code,
        "elapsed_ms": elapsed_ms,
        "release_id": body.get("release_id"),
        "error_code": code,
        "vision_status": vision,
        "verified": verified and response.headers.get("cache-control") == "no-store" and vision_verified,
    }


async def load_phase(
    client: httpx.AsyncClient, concurrency: int, *, requests: int | None = None,
    duration: int | None = None, check_toy_geometry: bool = True, arrival_rate: int | None = None,
) -> dict:
    if arrival_rate is not None and (arrival_rate < 1 or duration is None or requests is not None):
        raise ValueError("paced load requires a positive arrival rate and a duration")
    payloads = {
        "usable": REQUEST,
        "degraded": REQUEST | {"frame_path": "degraded.png"},
        "wrong_scope": REQUEST | {"basin_id": "not-approved"},
    }
    results = Counter()
    latencies: dict[str, list[float]] = {kind: [] for kind in (*payloads, "busy")}
    failures = Counter()
    indices = count()
    phase_started = perf_counter()

    async def send(index: int) -> None:
        kind = MIX[index % len(MIX)]
        started = perf_counter()
        try:
            response = await client.post(ROUTE, json=payloads[kind])
            if kind == "usable" and concurrency > 1 and response_matches("busy", response):
                kind = "busy"
            results[(kind, response.status_code)] += 1
            if not response_matches(kind, response, check_toy_geometry=check_toy_geometry):
                failures[f"{kind}_unexpected_response"] += 1
        except httpx.TransportError:
            results[(kind, "transport_error")] += 1
            failures[f"{kind}_transport_error"] += 1
        finally:
            latencies[kind].append((perf_counter() - started) * 1000)

    async def worker() -> None:
        for index in indices:
            elapsed = perf_counter() - phase_started
            if (requests is not None and index >= requests) or (duration is not None and elapsed >= duration):
                return
            await send(index)

    pacing = {}
    if arrival_rate is None:
        await asyncio.gather(*(worker() for _ in range(concurrency)))
    else:
        offered = duration * arrival_rate
        scheduler_lag = []
        client_drops = Counter()
        in_flight = 0

        async def paced_send(index: int) -> None:
            nonlocal in_flight
            try:
                await send(index)
            finally:
                in_flight -= 1

        # Launch each arrival against the monotonic clock, independent of earlier responses.
        async with asyncio.TaskGroup() as tasks:
            for index in range(offered):
                scheduled = phase_started + index / arrival_rate
                await asyncio.sleep(max(0.0, scheduled - perf_counter()))
                scheduler_lag.append((perf_counter() - scheduled) * 1000)
                if in_flight == concurrency:
                    client_drops[MIX[index % len(MIX)]] += 1
                    continue
                in_flight += 1
                tasks.create_task(paced_send(index))
            await asyncio.sleep(max(0.0, phase_started + duration - perf_counter()))
        pacing = {
            "arrival_rate_per_second": arrival_rate,
            "offered_requests": offered,
            "offered_eligible_frames": sum(MIX[index % len(MIX)] == "usable" for index in range(offered)),
            "client_drops_by_input": dict(client_drops),
            "dispatch_lag": {**latency_summary(scheduler_lag), "max_ms": round(max(scheduler_lag), 2)},
        }

    elapsed = perf_counter() - phase_started
    total = sum(results.values())
    successful_inferences = results[("usable", 200)]
    busy_responses = results[("busy", 503)]
    return {
        "concurrency": concurrency,
        "target_requests": requests,
        "target_duration_seconds": duration,
        "requests": total,
        "duration_seconds": round(elapsed, 3),
        "requests_per_second": round(total / elapsed, 2),
        "successful_inferences": successful_inferences,
        "successful_inferences_per_second": round(successful_inferences / elapsed, 2),
        "busy_responses": busy_responses,
        "outcomes": [
            {"input": kind, "http_status": status, "count": amount}
            for (kind, status), amount in results.items()
        ],
        "unexpected": dict(failures),
        "latency": latency_summary([value for timings in latencies.values() for value in timings]),
        "latency_by_input": {kind: latency_summary(values) for kind, values in latencies.items()},
        **pacing,
    }


async def run_rehearsal(
    directory: Path, endurance: int, cold_starts: int, *, fixture_model: Path | None = None,
    arrival_rates: tuple[int, ...] = (), fixture_inference_slots: int | None = None,
) -> dict:
    known_good = directory / "known-good"
    other = directory / "signed-incompatible"
    primary, primary_key = write_revision(known_good, "fixture-staging-good", fixture_model=fixture_model)
    toy_geometry = fixture_model is None
    incompatible, incompatible_key = write_revision(other, "fixture-staging-incompatible", incompatible=True)
    cold = []
    for _ in range(cold_starts):
        async with running_revision(known_good, primary_key, fixture_inference_slots=fixture_inference_slots) as (client, cold_metrics):
            cold_metrics["readiness"] = await readiness_probe(
                client, expected_release=primary["release_id"],
            )
            if not cold_metrics["readiness"]["verified"]:
                raise RuntimeError(f"Cold readiness probe failed: {cold_metrics['readiness']}")
            started = perf_counter()
            result = await client.post(ROUTE, json=REQUEST)
            cold_metrics["first_inference_after_ready_ms"] = round(
                (perf_counter() - started) * 1000, 2,
            )
            if (
                not response_matches("usable", result, check_toy_geometry=toy_geometry)
                or cold_metrics["health"]["release_id"] != primary["release_id"]
            ):
                raise RuntimeError("Cold start did not produce the expected signed fixture response")
        cold.append(cold_metrics)

    async with running_revision(known_good, primary_key, fixture_inference_slots=fixture_inference_slots) as (client, load_metrics):
        load_metrics["readiness"] = await readiness_probe(client, expected_release=primary["release_id"])
        if not load_metrics["readiness"]["verified"]:
            raise RuntimeError(f"Load service readiness probe failed: {load_metrics['readiness']}")
        before_bytes = sum(path.stat().st_size for path in known_good.rglob("*") if path.is_file())
        initial = await client.post(ROUTE, json=REQUEST)
        if not response_matches("usable", initial, check_toy_geometry=toy_geometry):
            raise RuntimeError("The loaded fixture did not produce the expected response")
        golden = initial.content
        wrong_station = await client.post(ROUTE, json=REQUEST | {"station_id": "wrong-station"})
        missing_capture = await client.post(ROUTE, json=REQUEST | {"frame_path": "unregistered.png"})
        frame_path = known_good / REQUEST["frame_path"]
        original = frame_path.read_bytes()
        try:
            frame_path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            modified_capture = await client.post(ROUTE, json=REQUEST)
        finally:
            frame_path.write_bytes(original)
        capture_checks = {
            "approved": initial.status_code,
            "wrong_station": wrong_station.status_code,
            "unregistered_frame": missing_capture.status_code,
            "altered_frame": modified_capture.status_code,
        }
        assert capture_checks == {
            "approved": 200, "wrong_station": 403, "unregistered_frame": 403, "altered_frame": 409,
        }
        sweeps = [
            await load_phase(client, width, requests=100, check_toy_geometry=toy_geometry)
            for width in (1, 4, 8, 16)
        ]
        prolonged = await load_phase(client, 4, duration=endurance, check_toy_geometry=toy_geometry)
        paced = [
            await load_phase(client, 16, duration=endurance, check_toy_geometry=toy_geometry, arrival_rate=rate)
            for rate in arrival_rates
        ]
        after_bytes = sum(path.stat().st_size for path in known_good.rglob("*") if path.is_file())
        load_metrics["fixture_storage_change_bytes"] = after_bytes - before_bytes

    async with running_revision(other, incompatible_key, fixture_inference_slots=fixture_inference_slots) as (client, failure_metrics):
        failure_metrics["readiness"] = await readiness_probe(client, expected_release=None)
        result = await client.post(ROUTE, json=REQUEST)
        failure_metrics.update(
            http_status=result.status_code,
            rejected=result.status_code == 503 and
            result.json()["detail"] == "Vision model is unavailable or incompatible",
        )

    rollback_started = perf_counter()
    async with running_revision(known_good, primary_key, fixture_inference_slots=fixture_inference_slots) as (client, recovery_metrics):
        recovery_metrics["readiness"] = await readiness_probe(
            client, expected_release=primary["release_id"],
        )
        recovered = await client.post(ROUTE, json=REQUEST)
        recovery_metrics.update(
            http_status=recovered.status_code,
            restart_to_first_inference_ms=round((perf_counter() - rollback_started) * 1000, 2),
            golden_response_match=recovered.content == golden,
            response_sha256=sha256(recovered.content).hexdigest(),
        )

    passed = (
        all(item["onnx_session_loaded"] for item in cold)
        and load_metrics["onnx_session_loaded"]
        and all(
            phase["requests"] == 100 and phase["successful_inferences"] > 0 and not phase["unexpected"]
            for phase in sweeps
        )
        and prolonged["successful_inferences"] > 0 and not prolonged["unexpected"]
        and prolonged["duration_seconds"] >= endurance
        and all(
            phase["requests"] == phase["offered_requests"] and not phase["client_drops_by_input"]
            and phase["successful_inferences"] > 0 and not phase["unexpected"]
            for phase in paced
        )
        and failure_metrics["readiness"]["verified"]
        and failure_metrics["rejected"] and not failure_metrics["onnx_session_loaded"]
        and failure_metrics["health"]["release_id"] == incompatible["release_id"]
        and recovery_metrics["readiness"]["verified"]
        and recovery_metrics["http_status"] == 200 and recovery_metrics["golden_response_match"]
        and recovery_metrics["health"]["release_id"] == primary["release_id"]
        and recovery_metrics["onnx_session_loaded"]
    )
    return {
        "schema_version": 2,
        "evidence_class": "signed_synthetic_fixture",
        "fixture_model_type": "constant_logits" if toy_geometry else "supplied_fixture_onnx",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if passed else "FAIL",
        "environment": {
            "device_model": device_model(), "macos_version": platform.mac_ver()[0] or None,
            "os": platform.system(), "os_release": platform.release(), "architecture": platform.machine(),
            "python": platform.python_version(), "logical_cpus": os.cpu_count(),
            "onnxruntime": version("onnxruntime"), "provider": "CPUExecutionProvider",
            "uvicorn": version("uvicorn"), "fastapi": version("fastapi"), "httpx": version("httpx"),
            "numpy": version("numpy"), "opencv": version("opencv-python-headless"),
            "server_processes": 1, "transport": "HTTP over IPv4 loopback",
        },
        "harness_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "route": ROUTE,
        "healthy_revision": primary,
        "rejected_revision": incompatible,
        "workload_mix": dict(Counter(MIX)),
        "capture_checks": capture_checks,
        "cold_starts": cold,
        "load_server": load_metrics,
        "load_sweep": sweeps,
        "short_endurance": prolonged,
        "paced_load": paced,
        "incompatible_restart": failure_metrics,
        "rollback": recovery_metrics,
        "claim_limit": (
            "Request rehearsal on generated frames using a disposable test signature. "
            "The signed manifest and API path are real and synthesis is disabled. "
            "Quality, production capacity, target utility readiness and production endurance require "
            "separate evidence. Load-server peak RSS covers the "
            "full load run. Repository fixture imports contribute to process RSS. "
            "Closed-loop load continued to offer new requests after busy responses. Busy latency and "
            "completed inference latency are reported separately. Paced load schedules each arrival "
            "independently of responses and reports client drops and dispatch lag. "
            "Metadata health can report READY for the signed incompatible revision. Its actual "
            "runtime readiness and inference both return 503, and the vision status holds. "
            "The restored fixture must pass readiness, vision status, and inference."
        ),
    }


def device_model() -> str | None:
    if sys.platform != "darwin":
        return None
    model = subprocess.run(
        ["sysctl", "-n", "hw.model"], capture_output=True, text=True, timeout=3, check=False,
    )
    return model.stdout.strip() or None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--endurance-seconds", type=int, default=60)
    parser.add_argument("--cold-starts", type=int, default=3)
    parser.add_argument("--fixture-model", type=Path, help="Full-size generated ONNX graph for isolated fixture QA")
    parser.add_argument("--arrival-rates", type=int, nargs="+", default=(), help="Mixed requests per second for each paced phase")
    parser.add_argument("--fixture-inference-slots", type=int, help="Override the inference limit in the disposable worker")
    args = parser.parse_args()
    if not 1 <= args.endurance_seconds <= 600 or not 1 <= args.cold_starts <= 20:
        parser.error("endurance requires 1–600 seconds and 1–20 cold starts")
    if any(rate < 1 for rate in args.arrival_rates):
        parser.error("arrival rates must be positive")
    if args.fixture_inference_slots is not None and args.fixture_inference_slots < 1:
        parser.error("fixture inference slots must be positive")
    if args.output.exists():
        parser.error("the evidence output already exists")
    if args.fixture_model is not None:
        args.fixture_model = args.fixture_model.resolve(strict=True)
    project = Path(__file__).resolve().parents[1]
    sources = (Path(__file__).resolve().relative_to(project).as_posix(), *SERVING_SOURCES)
    pinned_sources = {
        path: sha256((project / path).read_bytes()).hexdigest() for path in sources
    }

    # Inherited service settings may refer to a controlled runtime. This
    # process and its children use only settings for their generated fixture.
    for variable in list(os.environ):
        if variable.startswith("HYDROSHIELD_"):
            del os.environ[variable]
    with TemporaryDirectory(prefix="hydroshield-signed-fixture-") as temporary:
        root = Path(temporary)
        os.environ["HYDROSHIELD_RELEASE_BUNDLE_PATH"] = str(root / "unconfigured-release.json")
        os.environ["HYDROSHIELD_DATA_ROOT"] = str(root)
        os.environ["HYDROSHIELD_QDRANT_PATH"] = str(root / "unconfigured-qdrant")
        report = asyncio.run(run_rehearsal(
            root, args.endurance_seconds, args.cold_starts, fixture_model=args.fixture_model,
            arrival_rates=tuple(args.arrival_rates), fixture_inference_slots=args.fixture_inference_slots,
        ))
    if any(
        sha256((project / path).read_bytes()).hexdigest() != digest
        for path, digest in pinned_sources.items()
    ):
        raise RuntimeError("Serving or fixture sources changed during rehearsal")
    report["serving_source_sha256_checked_during_and_after_run"] = pinned_sources
    report["source_verified_at_utc"] = datetime.now(timezone.utc).isoformat()
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    print(f"{report['status']} {args.output}")
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
