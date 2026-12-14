"""Offline evidence search through LangChain, a real fixture API and embedded Qdrant."""

import argparse
import asyncio
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from pydantic import ValidationError

import run_signed_local_handoff as h
from hydroshield.agents.langchain import build_evidence_lookup, build_reviewer
from hydroshield.agents.pretraining import run_pretraining_review
from hydroshield.mcp_client import HydroShieldApiClient


async def exercise(app, auth):
    paths = []

    class Track(httpx.ASGITransport):
        async def handle_async_request(self, request):
            if request.url.path != "/v1/evidence/search" or request.method != "POST":
                raise ValueError("Unexpected route")
            result = await super().handle_async_request(request)
            paths.append(result.status_code)
            return result

    client = HydroShieldApiClient(
        "http://127.0.0.1:8000",
        auth[h.Role.ANALYST]["Authorization"].split()[1],
        transport=Track(app=app),
    )
    chain = build_evidence_lookup(client)
    query = dict(
        **h.SCOPE,
        query_text="Review synthetic turbidity and camera context",
        case_time_utc=h.CASE["case_time_utc"],
        applicable_policy_ids=["sop-1"],
    )
    result = await chain.ainvoke(query)
    (entry,) = result["matches"]
    h.check(
        entry["payload"]["text"] == h.POLICY and entry["payload"]["sop_id"] == "sop-1",
        "Unexpected source",
    )
    early = await chain.ainvoke(dict(query, case_time_utc="2024-01-01T00:00:00Z"))
    h.check(early["count"] == 0, "Future policy used")
    try:
        await chain.ainvoke(dict(query, basin_id="elsewhere"))
    except RuntimeError as exc:
        h.check("403" in str(exc), "Wrong error")
    else:
        raise ValueError("Out-of-scope request allowed")
    try:
        await chain.ainvoke(dict(query, command="commit"))
    except ValidationError:
        pass
    else:
        raise ValueError("Unexpected field passed validation")
    h.check(paths == [200, 200, 403], "Unexpected read path")
    return dict(
        route="/v1/evidence/search",
        status_codes=paths,
        correct_scope=result["count"],
        before_effective=early["count"],
        wrong_basin=paths[-1],
        invalid_field_blocked_before_api=True,
        policy_id=entry["payload"]["sop_id"],
        policy_sha256=sha256(h.POLICY.encode()).hexdigest(),
        distance_metric="cosine",
        similarity=entry["score"],
    )


def run():
    import onnxruntime

    onnxruntime.disable_telemetry_events()
    example = json.loads(Path("configs/pretraining_review.example.json").read_bytes())
    control = run_pretraining_review(example).to_dict()
    h.check(
        build_reviewer().invoke(example) == control,
        "Reviewer did not match direct checks",
    )
    with TemporaryDirectory() as directory:
        services, auth = h.fixture(
            Path(directory) / "fixture", h.local_encoder(), h.EMBEDDER
        )
        app = h.create_app(services)
        with h.TestClient(app) as browser:
            (policy,) = services.release.policies
            sop = {
                k: v
                for k, v in policy.items()
                if k not in {"content_sha256", "policy_id"}
            }
            sop.update(sop_id=policy["policy_id"], text=h.POLICY)
            browser.post(
                "/v1/evidence/sops", json=sop, headers=auth[h.Role.DATA_STEWARD]
            ).raise_for_status()
            result = asyncio.run(exercise(app, auth))
    return dict(
        scope="Temporary signed fixture",
        transport="in-process ASGI",
        lookup=result,
        reviewer_matches_python=True,
        langchain_core=version("langchain-core"),
        pretraining_example=control["status"],
        model_calls=0,
        external_action=False,
        authority="Read only",
        runner_sha256=h.file_hash(Path(__file__)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    path = parser.parse_args().out
    if path.exists():
        raise FileExistsError(path)
    output = run()
    with path.open("x") as stream:
        json.dump(output, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    print(output["lookup"])
