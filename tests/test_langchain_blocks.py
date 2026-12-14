import asyncio
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from hydroshield.agents.langchain import build_evidence_lookup, build_reviewer
from hydroshield.agents.pretraining import run_pretraining_review
from hydroshield.mcp_client import HydroShieldApiClient

pytest.importorskip("langchain_core")
SCOPE = {
    "query_text": "turbidity response",
    "basin_id": "basin-a",
    "jurisdiction": "city-a",
    "case_time_utc": "2026-01-01T00:00:00Z",
}


def test_reviewer_has_no_independent_decision_authority():
    case = json.loads(Path("configs/pretraining_review.example.json").read_bytes())
    assert build_reviewer().invoke(case) == run_pretraining_review(case).to_dict()


def test_scoped_read_only_runnable():
    calls = []

    def handle(req):
        calls.append((req.method, req.url.path))
        sent = json.loads(req.content)
        assert all(sent[k] == v for k, v in SCOPE.items())
        assert req.headers["authorization"] == "Bearer fixture"
        return httpx.Response(200, json={"release_id": "r1", "count": 0, "matches": []})

    client = HydroShieldApiClient(
        "http://localhost:8000", "fixture", transport=httpx.MockTransport(handle)
    )
    chain = build_evidence_lookup(client)
    assert asyncio.run(chain.ainvoke(SCOPE))["count"] == 0
    with pytest.raises(ValidationError):
        asyncio.run(chain.ainvoke(dict(SCOPE, command="commit")))
    assert calls == [("POST", "/v1/evidence/search")]


@pytest.mark.parametrize("status", [403, 503, 200])
def test_blocked_or_inconsistent_retrieval_fails_closed(status):
    def respond(_):
        return httpx.Response(status, json={"matches": [], "count": 1})

    client = HydroShieldApiClient(
        "http://localhost:8000", None, transport=httpx.MockTransport(respond)
    )
    with pytest.raises((ValueError, RuntimeError)):
        asyncio.run(build_evidence_lookup(client).ainvoke(SCOPE))


def test_reject_cross_basin_matches_and_redirects():
    match = dict(id="m1", score=0.8, basin_id="other", jurisdiction="city-a", payload={})
    body = dict(release_id="r1", count=1, matches=[match])
    for code, reason in ((200, "scope"), (307, "redirect")):

        def mock(_):
            return httpx.Response(code, json=body, headers={"location": "https://example.invalid"})

        client = HydroShieldApiClient(
            "http://localhost:8000", None, transport=httpx.MockTransport(mock)
        )
        with pytest.raises((RuntimeError, ValueError), match=reason):
            asyncio.run(build_evidence_lookup(client).ainvoke(SCOPE))


def test_reject_timezone_free_query_before_transport():
    def unexpected(_):
        raise AssertionError("invalid input must stop before transmission")

    client = HydroShieldApiClient(
        "http://localhost:8000", None, transport=httpx.MockTransport(unexpected)
    )
    with pytest.raises(ValidationError):
        asyncio.run(
            build_evidence_lookup(client).ainvoke(
                dict(SCOPE, case_time_utc="2026-01-01T00:00:00.0")
            )
        )


def test_lookup_cannot_expand_a_requested_policy_subset():
    def respond(_):
        row = dict(id="excluded", score=0.9, basin_id="basin-a", jurisdiction="city-a")
        return httpx.Response(200, json=dict(release_id="r1", count=1, matches=[row]))

    client = HydroShieldApiClient(
        "http://localhost:8000", None, transport=httpx.MockTransport(respond)
    )
    with pytest.raises(ValueError, match="policy IDs"):
        asyncio.run(
            build_evidence_lookup(client).ainvoke(dict(SCOPE, applicable_policy_ids=["allowed"]))
        )
