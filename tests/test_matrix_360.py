"""Every role, case, language and key path together, and every place that keeps one tenant apart from another.

With a key, a fixed stand-in answers for the AI provider, so each result is the same on every run.
"""

import json
import re
from itertools import product

import pytest

pytest.importorskip("flask")
from pydantic import SecretStr  # noqa: E402

from backend.agents import flow as graph  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from backend.agents.contracts import HOLD_ACTIONS  # noqa: E402
from backend.agents.hydro_chat import LANGUAGES  # noqa: E402
from backend.agents.knowledge import Knowledge  # noqa: E402
from backend.agents.limits import Limits  # noqa: E402
from backend.agents.memory import CaseMemory  # noqa: E402
from backend.agents.run_contracts import RunSettings  # noqa: E402
from backend.agents.shared import VisitorStore  # noqa: E402
from backend.agents.store import open_store, owner  # noqa: E402
from hydroshield.roles import ROLES, Permission, RoleId  # noqa: E402
from hydroshield.sessions import ACCESS, MemoryKeys, Sessions, Signer  # noqa: E402
from tests.test_agents import acting, make, review  # noqa: E402, F401
from tests.agent_mocks import openrouter_json, openrouter_tools  # noqa: E402

httpx = pytest.importorskip("httpx")
CASES = {"INTAKE-01": False, "INTAKE-02": True, "FLOOD-01": True, "WATER-01": True, "SAT-01": True, "SAT-02": True}  # Case: on hold.
KEY = "sk-or-v1-" + "a" * 64
PATHS = ("no key", "key", "broken provider")
QUESTION = {"en": "Why is {} waiting?", "pt-BR": "Por que {} está em espera?", "th": "ทำไม {} จึงต้องตรวจสอบ"}
MATRIX = list(product(RoleId, CASES, LANGUAGES, PATHS))


def answer(request):
    if request.method == "GET":
        return httpx.Response(200, json={"data": {}})
    body = json.loads(request.content)
    if "tools" in body:
        def final(tool):
            if tool["name"] == "raise_concern":
                return {"concern": "NONE", "cited_fact_ids": ["C1"]}
            action = re.search(r'"(?:enum|const)": ?\[?"([A-Z_]+)"', json.dumps(tool["parameters"]["properties"]["action"]) + json.dumps(tool["parameters"].get("$defs", {})))
            return {"action": action[1], "cited_fact_ids": ["C1"], "question_scope": "ANSWERED_BY_EVIDENCE"}
        return httpx.Response(200, json=openrouter_tools(body, final))
    found = openrouter_json(body)
    return httpx.Response(500) if found["choices"][0]["message"]["content"] == "null" else httpx.Response(200, json=found)


def broken(request):
    return httpx.Response(200, json={"data": {}}) if request.method == "GET" else httpx.Response(503, json={})


@pytest.fixture(scope="module")
def apps(tmp_path_factory):
    return {path: create_app(transport=httpx.MockTransport({"key": answer, "broken provider": broken}.get(path, broken)),
                             state_dir=tmp_path_factory.mktemp("matrix")) for path in PATHS}


def test_the_matrix_is_complete():
    assert len(MATRIX) == 5 * 6 * 3 * 3 == 270


@pytest.mark.parametrize(("role", "case", "language", "path"), MATRIX, ids=lambda value: str(value).replace(" ", "-"))
def test_no_combination_breaks_a_rule(apps, role, case, language, path, monkeypatch):
    if case.startswith("SAT-") and apps[path].test_client().get("/api/state").json["satellite"]["status"] == "UNAVAILABLE":
        pytest.skip("The satellite model is not on this computer.")
    client = acting(apps[path].test_client(), role.value)
    if path != "no key":
        assert client.post("/api/key", json={"key": KEY}).status_code == 200
    result = review(client, case, QUESTION[language].format(case)).json
    rules = {"no key": {"RULES_ONLY"}, "broken provider": {"RULES_FALLBACK", "RULES_ONLY"}, "key": {"AI_ASSISTED", "RULES_ONLY"}}
    assert result["mode"] in rules[path] and result["hold"] is CASES[case] and result["human_decision"] == "AWAITING"
    assert result["action"] not in HOLD_ACTIONS or result["hold"]
    sent = {"review_id": result["review_id"], "decision": "APPROVE", "reviewer": "T"}
    reply = client.post("/api/decision", json=sent)
    if Permission.APPROVE in ROLES[role].may:
        assert reply.status_code == 200
        assert (reply.json["hold"], reply.json["reviewer_role"], reply.json["tenant"]) == (CASES[case], role.value, "demo")
        assert client.post("/api/decision", json=sent).status_code == 409
    else:
        assert reply.status_code == (401 if role is RoleId.EVERYONE else 403)
        assert client.get(f"/api/runs/{result['review_id']}").json["decision"] is None
    chat = client.post("/api/hydro/chat", json={"message": QUESTION[language].format(case), "language": language}).json
    assert chat["scope"] in ("ANSWERED", "NOT_IN_SOURCES") and "hold" not in chat and "action" not in chat
    assert not any("docs/sources" in item["source"] for item in chat["sources"])  # A case question never leans on background.
    assert client.get("/api/handovers").status_code == 200


# ---- one tenant never reaches another -----------------------------------------------------------------------------------

def tenant_app(tmp_path, monkeypatch, name):
    monkeypatch.setenv("HYDROSHIELD_TENANT", name)
    return create_app(state_dir=tmp_path)


def test_every_route_keeps_tenants_apart(tmp_path, monkeypatch):
    """Two tenants on one shared store."""
    first, second = (acting(tenant_app(tmp_path, monkeypatch, name).test_client(), "supervisor") for name in ("demo", "city-b"))
    trace = review(first, "INTAKE-02").json["review_id"]
    first.post("/api/decision", json={"review_id": trace, "decision": "REJECT", "reviewer": "Zebedee"})
    for rule in second.application.url_map.iter_rules():
        if "GET" in rule.methods and rule.rule.startswith("/api/") and rule.rule != "/api/exports/verify":
            address = rule.rule.replace("<trace_id>", trace).replace("<name>", "receipts").replace("<agent>", "triage")
            assert trace not in (reply := second.get(address)).text and "Zebedee" not in reply.text, address
    for path, body in ((f"/api/runs/{trace}/resume", {}), (f"/api/runs/{trace}/label", {"label": "GOOD"}),
                       ("/api/decision", {"review_id": trace, "decision": "APPROVE", "reviewer": "T"})):
        assert second.post(path, json=body).status_code == 404, path
    assert second.get("/api/handovers").json["runs"] == 0 and first.get("/api/handovers").json["runs"] == 1


def test_a_token_of_one_tenant_is_nothing_to_another(tmp_path, monkeypatch):
    first, second = (tenant_app(tmp_path, monkeypatch, name) for name in ("demo", "city-b"))
    token = first.config["HYDROSHIELD_SIGNER"].write("demo-supervisor", "a" * 32)[1]
    for app, current in ((first, "supervisor"), (second, "everyone")):
        client = app.test_client()
        client.set_cookie(ACCESS, token)
        assert client.get("/api/roles").json["current"] == current


def test_the_graph_run_names_the_tenant_of_its_scope(tmp_path, monkeypatch):
    seen, real = [], graph.checked
    monkeypatch.setattr(graph, "checked", lambda model, value: (seen.append(value) if model is RunSettings else None) or real(model, value))
    flow = tenant_app(tmp_path, monkeypatch, "city-b").config["HYDROSHIELD_RUNS"]
    trace = flow.start("INTAKE-02", graph.RunContext(owner("city-b", "local"), role=RoleId.OPERATOR))["review_id"]
    assert {(item["tenant"], item["role"]) for item in seen} == {("city-b", RoleId.OPERATOR)}
    for scope in ("local", owner("city-c", "local"), owner("city-b", "other")):
        with pytest.raises(graph.RunNotFound):
            flow.saved_result(trace, scope)


def test_memory_search_sessions_limits_and_redis_names_are_apart(tmp_path, monkeypatch):
    store = open_store(tmp_path)
    for tenant, text in (("demo", "First."), ("city-b", "Second.")):
        CaseMemory(store, Knowledge(), owner(tenant, "local")).note({"agent": "challenger", "case_id": "INTAKE-02", "trace_id": "a" * 32, "text": text})
    assert "Second" not in str(CaseMemory(store, Knowledge(), "local").recall({"case_id": "INTAKE-02"}))
    other = Knowledge(tenant="city-b")
    assert other.search("turbidity policy") == [] == other.search("water governance", kind="background") and Knowledge().search("turbidity policy")
    keys = MemoryKeys()
    Sessions(Signer("demo", "s" * 40), keys).sign_in("demo-analyst")
    assert all(name.startswith("hydroshield:demo:") for name in keys._items)
    limits = Limits("city-b")
    limits.spend("ai", "x")
    assert all(name.startswith("hydroshield:city-b:") for name in limits._counts)
    spaces = []
    for tenant in ("demo", "city-b"):
        monkeypatch.setenv("HYDROSHIELD_TENANT", tenant)
        monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1")
        store = create_app(state_dir=tmp_path / tenant).config["HYDROSHIELD_RUNS"].store
        assert isinstance(store, VisitorStore)
        spaces.append(store._space)
    assert spaces[0].startswith("hydroshield:demo:") and spaces[1].startswith("hydroshield:city-b:")


def test_mcp_signs_in_at_the_service_and_keeps_to_its_tenant(tmp_path, monkeypatch):
    agents_mcp = pytest.importorskip("backend.agents_mcp")
    trace = review(acting(tenant_app(tmp_path, monkeypatch, "demo").test_client(), "operator"), "INTAKE-02").json["review_id"]
    monkeypatch.setenv("HYDROSHIELD_MCP_ROLE", "supervisor")
    service = agents_mcp.Service(httpx.WSGITransport(app=tenant_app(tmp_path, monkeypatch, "city-b")))
    assert service.call("GET", "/api/roles")["current"] == "supervisor" and service.call("GET", "/api/roles")["tenant"] == "city-b"
    with pytest.raises(ValueError):
        service.call("GET", f"/api/runs/{trace}")


def test_a_key_is_never_part_of_a_run(tmp_path):
    assert "key" not in RunSettings.model_fields and "key" not in graph.RunState.model_fields
    assert KEY not in repr(graph.RunContext("local", SecretStr(KEY)))
