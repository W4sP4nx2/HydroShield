"""Run the locked edge image with generated vision evidence and no network."""

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx


def check_release(fixtures: Path, label: str) -> dict:
    evidence = fixtures / label
    satellite = fixtures / "public_satellite_context.json"
    state = Path("/tmp") / label
    state.mkdir()
    env = {
        **os.environ,
        "HYDROSHIELD_DATA_ROOT": str(evidence),
        "HYDROSHIELD_QDRANT_PATH": str(state / "qdrant"),
        "HYDROSHIELD_AUDIT_LEDGER_PATH": str(state / "audit.sqlite"),
        "HYDROSHIELD_RELEASE_BUNDLE_PATH": str(evidence / "release_bundle.json"),
        "HYDROSHIELD_ALLOW_SYNTHETIC_VISION": "1",
        "HYDROSHIELD_RELEASE_HMAC_KEY": (fixtures / "fixture-key.txt").read_text(),
        "HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT": str(satellite),
        "HYDROSHIELD_PUBLIC_SATELLITE_SHA256": sha256(
            satellite.read_bytes()
        ).hexdigest(),
    }
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.app.main:app",
        "--port",
        "8000",
        "--log-level",
        "error",
    ]
    server = subprocess.Popen(command, env=env)
    try:
        with httpx.Client(
            base_url="http://127.0.0.1:8000", trust_env=False, timeout=8
        ) as client:
            deadline = monotonic() + 15
            while server.poll() is None and monotonic() < deadline:
                try:
                    health = client.get("/health")
                    break
                except httpx.TransportError:
                    sleep(0.025)
            else:
                raise RuntimeError(f"{label} edge fixture failed startup")
            card = client.get("/.well-known/agent-card.json")
            ready = client.get("/ready")
            vision = client.get("/v1/vision/readiness")
            assert health.status_code == card.status_code == vision.status_code == 200
            assert ready.status_code == (200 if label == "good" else 503), ready.text
            skills = {item["id"] for item in card.json()["skills"]}
            assert skills == {"vision-readiness", "public-satellite-context"}
            for skill in sorted(skills):
                response = client.post(
                    "/a2a/v1/message:send",
                    headers={
                        "A2A-Version": "1.0",
                        "Content-Type": "application/a2a+json",
                    },
                    json={
                        "message": {
                            "messageId": f"{label}-{skill}",
                            "role": "ROLE_USER",
                            "parts": [{"text": skill}],
                        }
                    },
                )
                assert response.status_code == 200, response.text
            result = {
                "health_http": health.status_code,
                "ready_http": ready.status_code,
                "vision_status": vision.json()["service_status"],
                "blockers": vision.json()["blockers"],
                "a2a_skill_calls_http": 200,
            }
            if label == "good":
                result.update(check_frames(client))
            else:
                assert vision.json()["blockers"] == [
                    "RELEASE_BUNDLE_MISSING"
                    if label == "missing"
                    else "VISION_RUNTIME_NOT_READY"
                ]
            return result
    finally:
        if server.poll() is None:
            server.terminate()
        try:
            server.wait(8)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def check_frames(client: httpx.Client) -> dict:
    request = {
        "frame_path": "synthetic_frame.png",
        "basin_id": "basin-1",
        "jurisdiction": "utility-1",
        "case_time_utc": "2024-12-31T00:00:00Z",
        "reference_line_y_px": 90,
        "meters_per_pixel": 0.01,
    }
    usable = client.post("/v1/vision/analyze", json=request)
    degraded = client.post(
        "/v1/vision/analyze", json={**request, "frame_path": "degraded.png"}
    )
    denied = client.post(
        "/v1/vision/analyze", json={**request, "basin_id": "unapproved"}
    )
    wrong_station = client.post(
        "/v1/vision/analyze", json={**request, "station_id": "unapproved"}
    )
    assert usable.status_code == degraded.status_code == 200
    assert denied.status_code == wrong_station.status_code == 403
    frame = usable.json()
    assert (
        frame["status"] == "NEEDS_HUMAN_REVIEW"
        and 0.44 <= frame["vision"]["water_fraction"] <= 0.50
        and frame["capture"]["station_id"] == "station-1"
    )
    assert degraded.json()["status"] == "SENSOR_DEGRADED"
    return {
        "frame_ok": usable.status_code,
        "water_fraction": frame["vision"]["water_fraction"],
        "degraded_status": degraded.json()["status"],
        "wrong_scope": denied.status_code,
        "wrong_station": wrong_station.status_code,
    }


def inside_container() -> dict:
    assert os.getuid() != 0
    assert all(
        importlib.util.find_spec(name) is None
        for name in ("torch", "tensorflow", "transformers")
    )
    dependencies = dict(
        sorted(
            (item.metadata["Name"], item.version)
            for item in importlib.metadata.distributions()
            if item.metadata["Name"].lower() != "pip"
        )
    )
    pip_result = subprocess.check_output(
        [
            sys.executable,
            "-m",
            "pip",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "check",
        ],
        text=True,
    ).strip()
    return {
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "nonroot_uid": os.getuid(),
        "dependencies": dependencies,
        "pip_check": pip_result,
        "cases": {
            name: check_release(Path("/qa"), name)
            for name in ("missing", "good", "bad")
        },
    }


def run_smoke(image: str, target: str) -> dict:
    from run_signed_vision_rehearsal import write_revision

    project = Path(__file__).resolve().parents[1]
    with TemporaryDirectory(prefix="hydroshield-container-smoke-") as temporary:
        fixtures = Path(temporary)
        # Docker mounts the directory under a different user from the host.
        fixtures.chmod(0o755)
        _, key = write_revision(fixtures / "good", "edge-qa-good")
        write_revision(fixtures / "bad", "edge-qa-incompatible", incompatible=True)
        (fixtures / "fixture-key.txt").write_bytes(key)
        shutil.copyfile(
            project / "configs/public_satellite_context.json",
            fixtures / "public_satellite_context.json",
        )
        shutil.copyfile(__file__, fixtures / "probe.py")
        command = [
            "docker",
            "run",
            "--rm",
            "--platform",
            target,
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,mode=1777,size=64m",
            "--mount",
            f"type=bind,source={fixtures},target=/qa,readonly",
            "--entrypoint",
            "python",
            image,
            "/qa/probe.py",
            "--in-container",
        ]
        result = json.loads(subprocess.check_output(command, text=True, timeout=90))
    assert (
        result["architecture"]
        == {"linux/arm64": "aarch64", "linux/amd64": "x86_64"}[target]
    )
    return {"platform": target, "image": image, **result}


def main() -> None:
    if sys.argv[1:] == ["--in-container"]:
        print(json.dumps(inside_container()))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="locally built edge image")
    parser.add_argument(
        "--platform", choices=("linux/arm64", "linux/amd64"), required=True
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run_smoke(args.image, args.platform)
    with args.output.open("x", encoding="utf-8") as file:
        file.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
