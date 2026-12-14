"""Exercise the local study packet under controlled in-process ASGI concurrency."""

import argparse
import asyncio
from dataclasses import replace
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import secrets
import statistics
from tempfile import TemporaryDirectory
import time

import httpx

from backend.app.main import build_services, create_app
from backend.app.settings import Settings
from hydroshield.cli.replay_intake import write_receipt
from hydroshield.public_indicator_receipt import read_public_indicators


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "outputs/HydroShield-public-study-v5.json"
PATH = "/a2a/v1/message:send"


async def profile(
    folder: Path, source: Path = SOURCE, *, shared_summary: Path | None = None, seconds: int = 60
) -> dict:
    if not 1 <= seconds <= 86400:
        raise ValueError("Duration must be between one second and one day")
    original = source.read_bytes()
    expected = read_public_indicators(source)
    local = folder / "snapshot.json"
    local.write_bytes(original)
    target = "public-indicators"
    wanted = expected
    summary_copy = None
    supplement = {}
    if shared_summary is not None:
        from hydroshield.shared_receipt import shared_payload

        target = "shared-review"
        wanted = shared_payload(shared_summary, expected)
        summary_copy = folder / "summary.json"
        for name in ("summary.json", "metrics.csv"):
            (folder / name).write_bytes(shared_summary.with_name(name).read_bytes())
        supplement = {"skill": target, "summary_sha256": wanted["summary_sha256"], "changed_metrics_503": 16}
    token = secrets.token_hex(32)
    settings = replace(
        Settings.from_env(),
        qdrant_path=folder / "qdrant",
        token_registry_path=None,
        api_token=token,
        public_indicator_receipt_path=local,
        shared_review_summary_path=summary_copy,
        release_bundle_path=folder / "missing-release",
    )
    app = create_app(build_services(settings))
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 50000))
    seen = set()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            base_url="http://127.0.0.1",
            transport=transport,
            trust_env=False,
        ) as client,
    ):

        async def invoke(status=200) -> float:
            auth = {} if status == 401 else {"Authorization": f"Bearer {token}"}
            start = time.perf_counter()
            response = await client.post(
                PATH,
                headers={"A2A-Version": "1.0", **auth},
                json={
                    "message": {
                        "role": "ROLE_USER",
                        "messageId": secrets.token_hex(12),
                        "parts": [{"text": target}],
                    },
                },
            )
            elapsed = (time.perf_counter() - start) * 1000
            if response.status_code != status or response.headers.get("cache-control") != "no-store":
                raise ValueError(f"Unexpected response or cache behavior for expected status {status}")
            body = response.json()
            if status == 200:
                message = body["message"]
                if message["parts"] != [{"mediaType": "application/json", "data": wanted}]:
                    raise ValueError("Response scope or packet changed")
                if message["messageId"] in seen:
                    raise ValueError("Response message reused")
                seen.add(message["messageId"])
            elif (
                "error" not in body or "message" in body or token in response.text or str(local) in response.text
            ):
                raise ValueError("Unexpected rejection response")
            return elapsed

        async def phase(workers: int, repeats: int, period: float) -> dict:
            timings = []
            begin = time.perf_counter()
            for number in range(repeats):
                if period:
                    await asyncio.sleep(max(0, begin + number * period - time.perf_counter()))
                timings.extend(await asyncio.gather(*(invoke() for _ in range(workers))))
            elapsed = time.perf_counter() - begin
            ordered = sorted(timings)
            return {
                "concurrency": workers,
                "responses": len(ordered),
                "seconds": round(elapsed, 3),
                "p50_ms": round(statistics.median(ordered), 3),
                "p95_ms": round(ordered[ceil(0.95 * len(ordered)) - 1], 3),
                "max_ms": round(ordered[-1], 3),
            }

        card = (await client.get("/.well-known/agent-card.json")).raise_for_status().json()
        tags = next(skill["tags"] for skill in card["skills"] if skill["id"] == "public-indicators")
        if not {
            f"schema_version:{expected['schema_version']}",
            f"evidence_sha256:{expected['evidence_sha256']}",
            f"receipt_sha256:{sha256(original).hexdigest()}",
        }.issubset(tags):
            raise ValueError("Discovery revision differs from active packet")
        if shared_summary is not None:
            tags = next(skill["tags"] for skill in card["skills"] if skill["id"] == target)
            if "summary_sha256:" + wanted["summary_sha256"] not in tags:
                raise ValueError("Shared workload revision mismatch")
        await invoke()
        phases = {
            "sequential": await phase(1, 25, 0),
            "concurrent": await phase(4, 25, 0),
            "burst": await phase(16, 20, 0),
        }
        await asyncio.gather(*(invoke(401 if i % 2 else 200) for i in range(16)))
        local.write_bytes(original + b" ")
        await asyncio.gather(*(invoke(503) for _ in range(16)))
        other_version = 4 if expected["schema_version"] != 4 else 3
        other = ROOT / f"outputs/HydroShield-public-study-v{other_version}.json"
        read_public_indicators(other)
        local.write_bytes(other.read_bytes())
        await asyncio.gather(*(invoke(503) for _ in range(16)))
        if (await client.get("/.well-known/agent-card.json")).raise_for_status().json() != card:
            raise ValueError("Discovery revision changed during replacement")
        local.write_bytes(original)
        await invoke()
        if shared_summary is not None:
            metrics = folder / "metrics.csv"
            data = metrics.read_bytes()
            metrics.write_bytes(data + b" ")
            await asyncio.gather(*(invoke(503) for _ in range(16)))
            metrics.write_bytes(data)
            await invoke()
        phases["sustained"] = await phase(4, seconds + 1, 1)
    return {
        **supplement,
        "scope": "Authenticated FastAPI ASGI in process. Excludes network transport and model inference.",
        "packet_sha256": sha256(original).hexdigest(),
        "phases": phases,
        "valid_unique_responses": len(seen),
        "unauthenticated_401": 8,
        "schema_version": expected["schema_version"],
        "evidence_sha256": expected["evidence_sha256"],
        "other_approved_revision_503": 16,
        "replacement_schema_version": other_version,
        "changed_packet_503": 16,
        "recovered_after_restore": True,
        "incorrect_responses": 0,
        "limits": "This timed local check does not establish long-term stability or operator acceptance.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--shared-summary", type=Path)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="hydroshield-a2a-profile-") as directory:
        result = asyncio.run(
            profile(Path(directory), args.source, shared_summary=args.shared_summary, seconds=args.seconds)
        )
    write_receipt(args.output, result)
    print(json.dumps(result, indent=2))
