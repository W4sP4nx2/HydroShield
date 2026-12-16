"""What each role may do, in every service, and that one tenant never sees another's records."""

import asyncio
import json
import re
from hashlib import sha256
from pathlib import Path

import pytest

pytest.importorskip("flask")
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from backend.agents import flow as graph  # noqa: E402
from backend.agents.app import create_app  # noqa: E402
from backend.agents.contracts import Receipt, checked, record_digest  # noqa: E402
from backend.agents.knowledge import INDEX, Knowledge  # noqa: E402
from backend.intake_demo import create_app as dashboard  # noqa: E402
from hydroshield.roles import COOKIE, ROLES, Permission, RoleCard, RoleId, RoleRefused, role_of, tenant  # noqa: E402
from tests.test_agents import acting, make, review  # noqa: E402, F401

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:8765"
VIEW, LABEL, MCP = Permission.VIEW, Permission.LABEL, Permission.MCP
EXPECTED = {  # Written out in full, so a changed right must also be changed here.
    "everyone": {VIEW},
    "energy": {VIEW, MCP, Permission.LOGS},
    "operator": {VIEW, LABEL, MCP, Permission.ACKNOWLEDGE},
    "analyst": {VIEW, LABEL, MCP},
    "supervisor": {VIEW, LABEL, MCP, Permission.REFER, Permission.APPROVE, Permission.REJECT, Permission.EXPORT, Permission.LOGS},
}
EVERY = pytest.mark.parametrize("role", EXPECTED)


def test_the_table_is_exactly_the_agreed_one():
    assert {role.value: set(card.may) for role, card in ROLES.items()} == EXPECTED
    assert not any(Permission.RELEASE in card.may for card in ROLES.values())


@pytest.mark.parametrize("may", [["view", "release_hold"], ["view", "acknowledge", "approve"], ["approve"], ["view", "fly"]])
def test_a_wrong_table_is_refused(may):
    with pytest.raises(ValidationError):
        RoleCard.model_validate_json(json.dumps({"id": "operator", "name": "n", "does": "d", "may": may}))


@pytest.mark.parametrize("value", [None, "", "admin", "SUPERVISOR", "supervisor "])
def test_a_missing_or_unknown_role_can_only_look(value):
    assert role_of(value) is RoleId.EVERYONE


@EVERY
@pytest.mark.parametrize("decision", ["APPROVE", "REJECT"])
def test_decisions_follow_the_table(make, role, decision):  # noqa: F811
    client = make(role=role)
    sent = {"review_id": review(client, "INTAKE-02").json["review_id"], "decision": decision, "reviewer": "T"}
    reply = client.post("/api/decision", json=sent)
    if Permission(decision.lower()) in EXPECTED[role]:
        assert reply.status_code == 200 and reply.json["hold"] is True
        assert (reply.json["reviewer_role"], reply.json["tenant"]) == (role, "demo")
        return
    assert reply.status_code == 403 and "Supervisor" in reply.json["error"]
    assert client.get(f"/api/runs/{sent['review_id']}").json["decision"] is None
    assert acting(client, "supervisor").post("/api/decision", json=sent).status_code == 200  # A refusal does not end the run.


@EVERY
def test_labels_exports_and_cards_follow_the_table(make, role):  # noqa: F811
    client = make(role=role)
    trace_id = review(client).json["review_id"]
    label = client.post(f"/api/runs/{trace_id}/label", json={"label": "GOOD", "reason": "NONE", "note": ""})
    assert label.status_code != 404 and (label.status_code == 403) == (LABEL not in EXPECTED[role])
    assert (client.get("/api/exports/receipts").status_code == 200) == (Permission.EXPORT in EXPECTED[role])
    for card in client.get("/api/cards").json["cards"]:
        seen = client.post("/api/cards/ack", json={"card_id": card["id"]}).status_code
        assert seen == (200 if role in card["roles"] else 403)


@EVERY
def test_cards_are_for_the_chosen_role(make, role):  # noqa: F811
    cards = make(role=role).get("/api/cards").json["cards"]
    assert cards if role == "everyone" else all(role in card["roles"] for card in cards)


def test_one_role_marking_a_card_does_not_hide_it_from_another(make):  # noqa: F811
    client = make(role="energy")
    held = next(card["id"] for card in client.get("/api/cards").json["cards"] if card["case_id"] == "INTAKE-02")
    ids = lambda: {card["id"] for card in client.get("/api/cards").json["cards"]}  # noqa: E731
    assert client.post("/api/cards/ack", json={"card_id": held}).status_code == 200 and held not in ids()
    acting(client, "supervisor")
    assert held in ids()


@EVERY
def test_the_person_step_checks_the_role_itself(tmp_path, role):
    """Even a caller that skips the web address cannot decide without the right. A refusal leaves the run waiting."""
    app = create_app(state_dir=tmp_path)
    runs = app.config["HYDROSHIELD_RUNS"]
    trace_id = runs.start("INTAKE-02", graph.RunContext("local"))["review_id"]
    choice = {"decision": "APPROVE", "reviewer": "T", "at": "2026-12-01T00:00:00+00:00", "role": role}
    if Permission.APPROVE not in EXPECTED[role]:
        with pytest.raises(RoleRefused):
            runs.decide(trace_id, choice, "local")
        other = runs.start("INTAKE-02", graph.RunContext("local"))["review_id"]
        with pytest.raises(RoleRefused):  # The step itself, without the check in front of it.
            runs._run(graph.Command(resume=choice), other, graph.RunContext("local"))
        assert runs._saved(other, "local").values["receipt"] is None
        choice["role"] = "supervisor"
    assert runs.decide(trace_id, choice, "local")["reviewer_role"] == "supervisor"


@EVERY
def test_intake_steps_follow_the_table(tmp_path, role):
    headers = {"Origin": ORIGIN}
    with TestClient(dashboard(tmp_path / "demo.sqlite3"), base_url=ORIGIN) as client:
        client.get("/intake-rehearsal")
        chosen = client.post("/demo/role", headers=headers, json={"role": role})
        assert chosen.json()["current"] == client.get("/demo/roles").json()["current"] == role
        fresh, stale = client.get("/demo/intake/state").json()["cases"]
        ack = client.post(f"/demo/intake/cases/{fresh['case_id']}/acknowledge", headers=headers, json={
            "reviewer": "T", "confirmed": True, "evidence_sha256": fresh["evidence_sha256"]})
        refer = client.post(f"/demo/intake/cases/{stale['case_id']}/handoff", headers=headers, json={
            "approver_id": "demo-duty-supervisor", "confirmed": True, "evidence_sha256": stale["evidence_sha256"]})
    assert ack.status_code == (200 if Permission.ACKNOWLEDGE in EXPECTED[role] else 403)
    assert refer.status_code == (200 if Permission.REFER in EXPECTED[role] else 403)


def test_the_role_cookie_is_closed_to_scripts_and_other_sites(make, tmp_path):  # noqa: F811
    with TestClient(dashboard(tmp_path / "demo.sqlite3"), base_url=ORIGIN) as client:
        good = client.post("/demo/role", headers={"Origin": ORIGIN}, json={"role": "analyst"}).headers["set-cookie"].lower()
        assert client.post("/demo/role", headers={"Origin": "https://evil.example"}, json={"role": "analyst"}).status_code == 403
        for body in ({"role": "admin"}, {"role": "analyst", "tenant": "other"}, {}):
            assert client.post("/demo/role", headers={"Origin": ORIGIN}, json=body).status_code == 400
    other = make().post("/api/role", json={"role": "analyst"}).headers["Set-Cookie"].lower()
    for cookie in (good, other):
        assert cookie.startswith(COOKIE) and "httponly" in cookie and "samesite=strict" in cookie
    assert make().post("/api/role", json={"role": "admin"}).status_code == 400


@EVERY
def test_mcp_tools_need_a_working_role(tmp_path, monkeypatch, role):
    httpx = pytest.importorskip("httpx")
    agents_mcp = pytest.importorskip("backend.agents_mcp")
    from mcp.client import Client

    monkeypatch.setenv("HYDROSHIELD_MCP_ROLE", role)
    server = agents_mcp.create_server(transport=httpx.WSGITransport(app=create_app(state_dir=tmp_path)))

    async def go():
        async with Client(server) as client:
            return await client.call_tool("list_cases", {})
    assert asyncio.run(go()).is_error == (MCP not in EXPECTED[role])


def site(tmp_path, monkeypatch, name):
    monkeypatch.setenv("HYDROSHIELD_TENANT", name)
    return acting(create_app(state_dir=tmp_path).test_client(), "supervisor")


def test_one_tenant_never_sees_another(tmp_path, monkeypatch):
    first, second = site(tmp_path, monkeypatch, "demo"), site(tmp_path, monkeypatch, "city-b")  # One shared store.
    trace_id = review(first, "INTAKE-02").json["review_id"]
    receipt = first.post("/api/decision", json={"review_id": trace_id, "decision": "APPROVE", "reviewer": "T"}).json
    assert receipt["tenant"] == "demo" and len(first.get("/api/exports/receipts").json["rows"]) == 1
    for kind in ("receipts", "handoffs"):
        assert second.get(f"/api/exports/{kind}").json["rows"] == []
    assert second.get(f"/api/runs/{trace_id}").status_code == 404
    assert trace_id not in second.get("/api/runs").text and trace_id not in second.get("/api/cards").text
    assert second.post(f"/api/runs/{trace_id}/resume", json={}).status_code == 404
    own = review(second, "INTAKE-01").json["review_id"]
    assert second.post("/api/decision", json={"review_id": own, "decision": "REJECT", "reviewer": "T"}).json["tenant"] == "city-b"
    assert len(first.get("/api/exports/receipts").json["rows"]) == 1
    assert first.get("/api/exports/verify").json["status"] == "INTACT"
    rows = first.application.config["HYDROSHIELD_RUNS"].store.rows()
    assert {row.tenant for row in rows} == {"demo", "city-b"}  # Every record names its tenant, in its scope.
    assert {json.loads(row.body)["tenant"] for row in rows if row.kind in ("run", "receipt", "handoff")} == {"demo", "city-b"}


def test_search_reads_only_its_own_tenant(tmp_path):
    text = "The zebra valve belongs to city b and needs a quarterly inspection."
    index = json.loads(INDEX.read_text())
    index["passages"].append({"tenant": "city-b", "source": "city.md", "heading": "Zebra valve", "text": text,
                              "sha256": sha256(text.encode()).hexdigest()})
    (tmp_path / "index.json").write_text(json.dumps(index))
    demo, other = (Knowledge(tmp_path / "index.json", name) for name in ("demo", "city-b"))
    assert [hit["text"] for hit in other.search("zebra valve inspection")] == [text]
    assert demo.search("zebra valve inspection") == [] and demo.status()["passages"] == len(index["passages"]) - 1
    assert demo.search("Why is INTAKE-02 on hold?") and other.search("Why is INTAKE-02 on hold?") == []


@pytest.mark.parametrize("value", ["City B", "a", "../x", "demo:other", "x" * 40])
def test_a_wrong_tenant_name_stops_the_start(monkeypatch, value):
    monkeypatch.setenv("HYDROSHIELD_TENANT", value)
    with pytest.raises(ValueError, match="HYDROSHIELD_TENANT"):
        tenant()


def test_a_receipt_from_before_roles_is_still_valid(make):  # noqa: F811
    client = make()
    sent = {"review_id": review(client).json["review_id"], "decision": "APPROVE", "reviewer": "T"}
    receipt = client.post("/api/decision", json=sent).json
    old = {name: value for name, value in receipt.items() if name not in {"reviewer_role", "tenant", "record_sha256"}}
    assert checked(Receipt, {**old, "record_sha256": record_digest(old)})


def test_the_public_build_copies_every_file_the_intake_page_loads():
    page = (ROOT / "frontend/demo/intake-rehearsal.html").read_text(encoding="utf-8")
    build = (ROOT / "scripts/build_vercel.sh").read_text(encoding="utf-8")
    files = re.findall(r"/intake-assets/([\w.-]+)", page)
    assert "roles.js" in files and all(f"frontend/demo/{name}" in build for name in files)


@pytest.mark.parametrize("case_id", ["INTAKE-01", "INTAKE-02"])
@pytest.mark.parametrize("decision", ["APPROVE", "REJECT"])
def test_a_decision_never_ends_a_hold(make, case_id, decision):  # noqa: F811
    """The evidence sets the hold. The same evidence gives the same hold again after a person has decided."""
    client = make()
    before = review(client, case_id).json
    receipt = client.post("/api/decision", json={"review_id": before["review_id"], "decision": decision, "reviewer": "T"}).json
    after = review(client, case_id).json
    state = {case["case_id"]: case["state"] for case in client.get("/api/state").json["cases"]}[case_id]
    assert receipt["hold"] is before["hold"] is after["hold"] is (case_id == "INTAKE-02")
    assert (state == "HELD") is before["hold"]


def test_no_role_controls_equipment():
    """The plant data is read-only context. No right and no address exists that could change it."""
    assert not any(word in right for right in Permission for word in ("control", "pump", "valve", "setpoint", "command", "shed"))
    assert set(ROLES[RoleId.ENERGY].may) == {VIEW, MCP, Permission.LOGS}
