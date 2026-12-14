from __future__ import annotations

import asyncio

import httpx
import pytest

from hydroshield.mcp_client import (
    AuditRecordInput,
    EvidenceSearchInput,
    HydroShieldApiClient,
)


def test_mcp_client_is_loopback_only() -> None:
    with pytest.raises(ValueError, match="loopback"):
        HydroShieldApiClient("https://example.com", "secret")


def test_mcp_search_sends_scoped_request_and_server_held_token() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/evidence/search"
        assert request.headers["authorization"] == "Bearer analyst-token"
        payload = __import__("json").loads(request.content)
        assert payload["basin_id"] == "basin-a"
        assert payload["jurisdiction"] == "city-a"
        return httpx.Response(
            200,
            json={"release_id": "r1", "matches": [], "count": 0},
        )

    client = HydroShieldApiClient(
        "http://127.0.0.1:8000",
        "analyst-token",
        transport=httpx.MockTransport(handler),
    )
    result = asyncio.run(
        client.search_evidence(
            EvidenceSearchInput(
                query_text="flood response",
                basin_id="basin-a",
                jurisdiction="city-a",
                case_time_utc="2026-01-01T00:00:00Z",
            )
        )
    )
    assert result["count"] == 0


def test_commit_payload_is_typed_and_does_not_expose_physical_controls() -> None:
    schema = AuditRecordInput.model_json_schema()
    assert set(schema["properties"]) == {
        "record_type",
        "status",
        "note",
        "evidence_ids",
    }
    rendered = str(schema).lower()
    assert "pump" not in rendered
    assert "valve" not in rendered
    assert "scada" not in rendered
