"""The research runner stays local and has no OpenRouter option."""

import pytest
from fastapi.testclient import TestClient

from backend.intake_demo import create_app

BODY = {"query_text": "turbidity", "sample_excerpts": [{"chunk_id": "SOP@1#chunk-0001", "text": "Tell the supervisor."}]}


def browser(tmp_path, edge_api):
    return TestClient(create_app(tmp_path / "state.sqlite3", edge_api=edge_api), base_url="http://localhost")


def test_public_demo_has_no_research_runner(tmp_path):
    assert browser(tmp_path, False).post("/demo/rag/agent-brief", json=BODY).status_code in (404, 405)


@pytest.mark.parametrize("edge_api", [False, True])
def test_product_page_is_served_and_source_files_are_not(tmp_path, edge_api):
    client = browser(tmp_path, edge_api)
    page = client.get("/")
    assert "byok-panel" in page.text and "hydro-panel" in page.text and page.headers["cache-control"]
    assert client.get("/intake-rehearsal").headers["content-security-policy"]
    assert client.get("/app.js").status_code == 404


def test_runner_refuses_a_server_side_openrouter_key(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "not-a-real-key")
    reply = browser(tmp_path, True).post("/demo/rag/agent-brief", json={**BODY, "llm_provider": "openrouter"})
    assert reply.status_code == 422
