"""The MCP server reads and reviews. It cannot decide. No test contacts arXiv or an AI provider."""

import asyncio
import json
import os

import httpx
import pytest

pytest.importorskip("mcp.server.mcpserver")
pytest.importorskip("langgraph")
from mcp import Client  # noqa: E402

from backend import agents_mcp, research_arxiv  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from backend.agents.contracts import CONTRACTS  # noqa: E402

FEED = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>http://arxiv.org/abs/2401.00001v2</id><published>2024-01-02T00:00:00Z</published>
<title>Flood  mapping
 with radar</title><author><name>A. Author</name></author></entry>
<entry><id>http://arxiv.org/api/errors#x</id><title>Error</title></entry></feed>"""


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("HYDROSHIELD_AGENTS_URL", raising=False)
    monkeypatch.setenv("HYDROSHIELD_MCP_ROLE", "supervisor")
    down = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    return create_app(vision=down, state_dir=tmp_path)


def library(tmp_path, seen, content=FEED, status=200, **clock):
    def handle(request):
        seen.append(request)
        return httpx.Response(status, content=content)
    return research_arxiv.Arxiv(tmp_path / "research", httpx.MockTransport(handle), **clock)


def use(service, tmp_path, *calls):
    server = agents_mcp.create_server(transport=httpx.WSGITransport(app=service), arxiv=library(tmp_path, []))

    async def go():
        async with Client(server) as client:
            return [await call(client) for call in calls]
    return asyncio.run(go())


def tool(name, **arguments):
    return lambda client: client.call_tool(name, arguments)


def test_no_tool_can_decide_or_clear_a_hold(service, tmp_path):
    (listed,) = use(service, tmp_path, lambda client: client.list_tools())
    names = {item.name for item in listed.tools}
    assert names == {"list_cases", "get_case", "run_review", "get_run", "search_scenarios", "list_cards", "get_receipt",
                     "propose_handoff", "search_research", "get_river_discharge", "count_turbidity_results"}
    for item in listed.tools:
        assert item.input_schema["additionalProperties"] is False and item.output_schema["additionalProperties"] is False
        assert not {"decision", "hold", "reviewer", "key"} & item.input_schema["properties"].keys()
    source = open(agents_mcp.__file__, encoding="utf-8").read()
    assert "/api/decision" not in source and "/api/key" not in source and "/api/cards/ack" not in source


def test_review_returns_the_plan_and_waits_for_a_person(service, tmp_path):
    (run,) = use(service, tmp_path, tool("run_review", case_id="INTAKE-02"))
    data = run.structured_content
    trace_id = data["result"]["review_id"]
    assert data["result"]["hold"] and data["trace"]["decision"] is None and data["trace"]["run"]["plan"]["trace_id"] == trace_id
    proposal, receipt, again = use(service, tmp_path, tool("propose_handoff", trace_id=trace_id),
                                   tool("get_receipt", trace_id=trace_id), tool("get_run", trace_id=trace_id))
    assert proposal.structured_content["status"] == "NEEDS_A_PERSON" and proposal.structured_content["proposed_role"] == "OT lead"
    assert receipt.is_error and again.structured_content["decision"] is None


def test_extra_and_wrong_arguments_are_refused(service, tmp_path):
    for reply in use(service, tmp_path, tool("run_review", case_id="INTAKE-02", hold=False), tool("get_case", case_id="../x"),
                     tool("get_case", case_id="INTAKE-99"), tool("search_research", query="flood", limit=500)):
        assert reply.is_error


def test_resources_and_prompt(service, tmp_path):
    text, cards, names, schema, prompt = use(
        service, tmp_path, lambda c: c.read_resource("hydroshield://scenarios"), lambda c: c.read_resource("hydroshield://agents/triage"),
        lambda c: c.read_resource("hydroshield://contracts"), lambda c: c.read_resource("hydroshield://contracts/receipt"),
        lambda c: c.get_prompt("review_case", {"case_id": "INTAKE-02"}))
    assert "Turbidity policy" in text.contents[0].text and json.loads(cards.contents[0].text)["never"]
    assert json.loads(names.contents[0].text) == list(CONTRACTS) and "schema" in json.loads(schema.contents[0].text)
    assert "INTAKE-02" in prompt.messages[0].content.text


def test_only_a_loopback_service_is_used(monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_AGENTS_URL", "https://example.com")
    with pytest.raises(ValueError):
        agents_mcp.Service()


def test_research_is_labelled_cached_and_spaced(tmp_path):
    seen, slept, now = [], [], [os.stat(tmp_path).st_mtime]
    reader = library(tmp_path, seen, clock=lambda: now[0], sleep=slept.append)
    first = reader.search('flood" OR all:secret) AND radar', 3)
    assert first["label"] == "EXTERNAL_RESEARCH" and not first["from_cache"]
    assert first["papers"] == [{"title": "Flood mapping with radar", "authors": ["A. Author"], "more_authors": 0,
                                "published": "2024-01-02", "link": "https://arxiv.org/abs/2401.00001v2"}]
    sent = seen[0].url.params["search_query"]
    assert seen[0].url.scheme == "https" and '"' not in sent and sent.endswith("AND all:flood AND all:all AND all:secret AND all:radar")
    assert reader.search("radar secret all flood", 3)["from_cache"] and len(seen) == 1
    now[0] += 1
    reader.search("drought", 3)
    assert len(seen) == 2 and slept == [2.0]
    now[0] += research_arxiv.CACHE_SECONDS + 60
    assert not reader.search("drought", 3)["from_cache"]


@pytest.mark.parametrize(("content", "status"), [(b"<!DOCTYPE x [<!ENTITY a 'b'>]><feed/>", 200), (b"nope", 200), (FEED, 503)])
def test_bad_research_answers_are_refused(tmp_path, content, status):
    with pytest.raises(research_arxiv.ArxivUnavailable):
        library(tmp_path, [], content, status).search("flood")


def test_research_never_feeds_a_case_and_hydro_needs_a_setting(tmp_path, monkeypatch):
    """Only the tool router knows arXiv, and it offers it to the chat when the owner turns it on. No step of a review can reach it."""
    from backend.agents.knowledge import Knowledge
    from backend.agents.sources import Tools
    from backend.agents.store import open_store
    from hydroshield.roles import RoleId

    folder = os.path.join(os.path.dirname(agents_mcp.__file__), "agents")
    knows = {name for name in os.listdir(folder) if name.endswith(".py") and "research_arxiv" in open(os.path.join(folder, name), encoding="utf-8").read()}
    assert knows == {"sources.py"}
    for name in ("flow.py", "crew.py", "adk_engine.py", "memory.py", "guardrail.py"):
        assert "sources" not in [word for line in open(os.path.join(folder, name), encoding="utf-8") if line.startswith("from .") for word in line.replace(",", " ").split()]
    router = Tools(open_store(tmp_path), Knowledge())
    monkeypatch.delenv("HYDROSHIELD_OUTSIDE_SEARCH", raising=False)
    assert "papers" not in router.offered("Any papers on turbidity?", "demo:local", RoleId.SUPERVISOR)
    monkeypatch.setenv("HYDROSHIELD_OUTSIDE_SEARCH", "1")
    assert "papers" in router.offered("Any papers on turbidity?", "demo:local", RoleId.SUPERVISOR)
