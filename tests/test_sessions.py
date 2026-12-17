"""Demo sign-in: short-lived access tokens, sessions on the server, and the role from the token only."""

import json
import os
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest

pytest.importorskip("flask")
from fastapi.testclient import TestClient  # noqa: E402

from backend.agents.app import create_app  # noqa: E402
from backend.intake_demo import create_app as dashboard  # noqa: E402
from hydroshield import sessions as module  # noqa: E402
from hydroshield.roles import RoleId  # noqa: E402
from hydroshield.sessions import (  # noqa: E402
    ACCESS, ACCESS_SECONDS, ACCOUNTS, GRACE_SECONDS, IDLE_SECONDS, MAX_SECONDS, REFRESH, REFRESH_PATH, MemoryKeys, RedisKeys,
    SessionEnded, Sessions, Signer, SignInOff, signing_secret)

SECRET, ORIGIN = "s" * 48, "http://127.0.0.1:8765"
HEADERS = {"Origin": ORIGIN}


class Clock:
    def __init__(self):
        self.at = 1_700_000_000.0

    def __call__(self):
        return self.at


class Shared:
    """As much of Redis as the sessions use."""

    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def transaction(self, work, name, value_from_callable):
        waiting = []

        class Pipe:
            get = staticmethod(lambda key: self.values.get(key))
            multi = staticmethod(lambda: None)
            delete = staticmethod(lambda key: waiting.append((key, None)))
            set = staticmethod(lambda key, value, ex: waiting.append((key, value.encode())))
        answer = work(Pipe)
        for key, value in waiting:
            self.values.update({key: value}) if value is not None else self.values.pop(key, None)
        return answer


@pytest.fixture(params=["memory", "redis"])
def made(request):
    clock = Clock()
    keys = MemoryKeys(clock) if request.param == "memory" else RedisKeys(Shared(), ())
    return Sessions(Signer("demo", SECRET, clock), keys, clock), clock


@pytest.mark.parametrize("account", ACCOUNTS)
def test_an_access_token_carries_the_role_and_the_tenant_for_ten_minutes(made, account):
    sessions, clock = made
    grant = sessions.sign_in(account)
    assert (grant.claims.role, grant.claims.tenant) == (ACCOUNTS[account], "demo") and ACCESS_SECONDS == 600
    clock.at += ACCESS_SECONDS - 1
    assert sessions.signer.role(grant.access) is ACCOUNTS[account]
    clock.at += 1
    assert sessions.signer.read(grant.access) is None and sessions.signer.role(grant.access) is RoleId.EVERYONE


def test_a_changed_or_foreign_token_counts_as_signed_out(made):
    sessions, _ = made
    signer, good = sessions.signer, sessions.sign_in("demo-operator")
    body = good.claims.model_dump(mode="json")
    assert signer.role(jwt.encode(body, SECRET, algorithm="HS256")) is RoleId.OPERATOR
    for wrong in ({**body, "role": "supervisor"}, {**body, "sub": "demo-supervisor"}, {**body, "tenant": "city-b"}, {**body, "extra": 1},
                  {**body, "exp": body["exp"] + 1}, {**body, "iss": "other"}, {name: body[name] for name in body if name != "sid"}):
        assert signer.read(jwt.encode(wrong, SECRET, algorithm="HS256")) is None, wrong
    head, _, mark = good.access.split(".")
    payload = jwt.utils.base64url_encode(json.dumps({**body, "role": "supervisor", "sub": "demo-supervisor"}).encode()).decode()
    for token in (None, "", "x", f"{head}.{payload}.{mark}", jwt.encode(body, "t" * 48, algorithm="HS256"), jwt.encode(body, None, algorithm="none"),
                  jwt.encode(body, SECRET, algorithm="HS512")):
        assert signer.read(token) is None


def test_renewal_replaces_the_refresh_token_and_an_old_one_ends_the_session(made):
    sessions, clock = made
    first = sessions.sign_in("demo-analyst")
    second = sessions.renew(first.refresh)
    assert second.refresh != first.refresh and second.claims.role is RoleId.ANALYST
    assert sessions.renew(first.refresh).refresh is None  # A second tab that asked at the same moment.
    clock.at += GRACE_SECONDS + 1
    with pytest.raises(SessionEnded):
        sessions.renew(first.refresh)
    with pytest.raises(SessionEnded):  # The newest token has ended too, because one of the two holders is not the owner.
        sessions.renew(second.refresh)


def test_a_session_ends_when_idle_after_eight_hours_and_at_sign_out(made):
    sessions, clock = made
    grant = sessions.sign_in("demo-operator")
    sessions.sign_out(f"{grant.claims.sid}.{'A' * 43}")  # Knowing the session's name is not enough to end it.
    grant = sessions.renew(grant.refresh)
    sessions.sign_out(grant.refresh)
    with pytest.raises(SessionEnded):
        sessions.renew(grant.refresh)
    refresh, start = sessions.sign_in("demo-operator").refresh, clock.at
    while clock.at - start + 1800 < MAX_SECONDS:
        clock.at += 1800
        refresh = sessions.renew(refresh).refresh
    clock.at += 1800
    with pytest.raises(SessionEnded):
        sessions.renew(refresh)
    if isinstance(sessions._keys, MemoryKeys):  # Redis removes an idle value by itself.
        idle = sessions.sign_in("demo-operator").refresh
        clock.at += IDLE_SECONDS
        with pytest.raises(SessionEnded):
            sessions.renew(idle)


def test_signing_everyone_out_ends_every_session_of_one_tenant(made):
    sessions, clock = made
    other = Sessions(Signer("city-b", SECRET, clock), sessions._keys, clock)
    mine, theirs = [sessions.sign_in(name).refresh for name in ACCOUNTS], other.sign_in("demo-analyst").refresh
    sessions.sign_out_all()
    for refresh in mine:
        with pytest.raises(SessionEnded):
            sessions.renew(refresh)
    assert other.renew(theirs) and sessions.renew(sessions.sign_in("demo-analyst").refresh)


def test_two_renewals_at_once_keep_one_session(made):
    sessions, _ = made
    refresh = sessions.sign_in("demo-analyst").refresh
    with ThreadPoolExecutor(4) as pool:
        grants = list(pool.map(sessions.renew, [refresh] * 4))
    kept = [grant.refresh for grant in grants if grant.refresh]
    assert len(kept) == 1 and sessions.renew(kept[0])


def test_the_server_keeps_no_token(made):
    sessions, _ = made
    grant = sessions.sign_in("demo-supervisor")
    kept = str(getattr(sessions._keys, "_items", None) or sessions._keys._client.values)
    assert grant.claims.sid in kept and grant.refresh.split(".")[1] not in kept and grant.access not in kept


def test_a_public_site_needs_its_own_secret(monkeypatch, tmp_path):
    monkeypatch.delenv("HYDROSHIELD_JWT_SECRET", raising=False)
    assert signing_secret() == module._LOCAL_SECRET
    monkeypatch.setenv("VERCEL", "1")
    assert signing_secret() is None
    for value, ready in (("short", False), ("x" * 32, True)):
        monkeypatch.setenv("HYDROSHIELD_JWT_SECRET", value)
        assert (signing_secret() is not None) is ready
    monkeypatch.delenv("HYDROSHIELD_JWT_SECRET")
    with pytest.raises(SignInOff):
        Sessions(Signer("demo", signing_secret())).sign_in("demo-operator")
    with TestClient(dashboard(tmp_path / "demo.sqlite3"), base_url=ORIGIN) as page:
        table = page.get("/demo/roles").json()
        assert table["sign_in"] is False and table["current"] == "everyone"
        reply = page.post("/demo/session", headers=HEADERS, json={"account": "demo-supervisor"})
        assert reply.status_code == 503 and "set-cookie" not in reply.headers


@pytest.fixture
def page(tmp_path):
    with TestClient(dashboard(tmp_path / "demo.sqlite3"), base_url=ORIGIN) as client:
        yield client


def test_the_cookies_are_closed_to_scripts_and_other_sites(page):
    reply = page.post("/demo/session", headers=HEADERS, json={"account": "demo-analyst"})
    cookies = {line.split("=")[0]: line.lower() for line in reply.headers.get_list("set-cookie")}
    for name in (ACCESS, REFRESH):
        assert "httponly" in cookies[name] and "samesite=strict" in cookies[name]
    assert f"path={REFRESH_PATH}" in cookies[REFRESH] and "path=/;" in cookies[ACCESS]
    assert not any(secret.split("=")[1].split(";")[0] in reply.text.lower() for secret in cookies.values())  # No token in the page's answer.
    for headers in ({}, {"Origin": "https://evil.example"}, {"Origin": "null"}):
        for method, path in (("POST", "/demo/session"), ("DELETE", "/demo/session"), ("POST", "/demo/session/renew"), ("POST", "/demo/session/end-all")):
            assert page.request(method, path, headers=headers, json={"account": "demo-supervisor"}).status_code == 403
    for body in ({"account": "demo-admin"}, {"account": "demo-everyone"}, {"role": "supervisor"}, {}, {"account": "demo-analyst", "tenant": "city-b"},
                 {"account": "demo-analyst", "role": "supervisor"}):
        assert page.post("/demo/session", headers=HEADERS, json=body).status_code == 400
    assert page.get("/demo/roles").json()["current"] == "analyst"


def test_a_browser_signs_in_renews_and_signs_out(page):
    assert page.post("/demo/session/renew", headers=HEADERS).json()["current"] == "everyone"  # No session is not an error.
    assert page.post("/demo/session", headers=HEADERS, json={"account": "demo-operator"}).json()["current"] == "operator"
    operator = page.cookies.get(REFRESH)
    page.cookies.delete(ACCESS)  # As after ten minutes.
    assert page.get("/demo/roles").json()["current"] == "everyone"
    assert page.post("/demo/session/renew", headers=HEADERS).json()["current"] == "operator"
    assert page.post("/demo/session/end-all", headers=HEADERS).status_code == 403
    assert page.post("/demo/session", headers=HEADERS, json={"account": "demo-supervisor"}).json()["ends_others"] is True
    with pytest.raises(SessionEnded):  # Another account in the same browser ends the earlier session.
        page.app.state.sessions.renew(operator)
    assert page.post("/demo/session/end-all", headers=HEADERS).json()["current"] == "everyone"
    page.post("/demo/session", headers=HEADERS, json={"account": "demo-analyst"})
    assert page.delete("/demo/session", headers=HEADERS).json()["current"] == "everyone" and ACCESS not in page.cookies


def test_a_revoked_session_gets_a_clear_answer(page):
    page.post("/demo/session", headers=HEADERS, json={"account": "demo-supervisor"})
    page.app.state.sessions.sign_out_all()
    reply = page.post("/demo/session/renew", headers=HEADERS)
    assert reply.status_code == 401 and "Sign in again" in reply.json()["detail"] and ACCESS not in page.cookies


def test_nobody_signs_everyone_out_on_a_public_site(monkeypatch, page):
    page.post("/demo/session", headers=HEADERS, json={"account": "demo-supervisor"})
    monkeypatch.setenv("VERCEL", "1")
    assert page.get("/demo/roles").json()["ends_others"] is False
    assert page.post("/demo/session/end-all", headers=HEADERS).status_code == 403


def test_both_services_read_the_same_token_and_no_other_source(tmp_path, page):
    page.post("/demo/session", headers=HEADERS, json={"account": "demo-supervisor"})
    agents = create_app(state_dir=tmp_path).test_client()
    for name, value in (("hydroshield_role", "supervisor"), (ACCESS, "supervisor")):  # The older cookie, and a made-up token.
        agents.set_cookie(name, value)
    asked = agents.get("/api/roles?role=supervisor&tenant=city-b", headers={"X-Role": "supervisor", "X-Tenant": "city-b"}).json
    assert (asked["current"], asked["tenant"]) == ("everyone", "demo")
    agents.set_cookie(ACCESS, page.cookies.get(ACCESS))
    assert agents.get("/api/roles").json["current"] == "supervisor" and agents.get("/api/exports/receipts").status_code == 200
    agents.set_cookie(ACCESS, Signer("city-b", os.environ["HYDROSHIELD_JWT_SECRET"]).write("demo-supervisor", "a" * 32)[1])
    assert agents.get("/api/exports/receipts").status_code == 401


def test_a_signed_in_write_must_name_its_page(tmp_path):
    agents = create_app(state_dir=tmp_path).test_client()
    own = {"Origin": "http://localhost"}
    assert agents.post("/api/session", json={"account": "demo-supervisor"}, headers=own).status_code == 200
    body = {"review_id": "f" * 32, "decision": "APPROVE", "reviewer": "T"}
    for headers, status in (({}, 403), ({"Origin": "https://evil.example"}, 403), ({"Origin": "null"}, 403), (own, 404)):
        assert agents.post("/api/decision", json=body, headers=headers).status_code == status


def test_the_public_agent_service_signs_nobody_in(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    agents = create_app(state_dir=tmp_path).test_client()
    assert agents.post("/api/session", json={"account": "demo-supervisor"}).status_code in (404, 405)
