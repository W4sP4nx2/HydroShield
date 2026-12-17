"""The Account page: no personal data, one browser never sees another one's settings, and the server takes the role from the token."""

import pytest

pytest.importorskip("flask")
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from backend.intake_demo import create_app  # noqa: E402
from hydroshield.accounts import AccountSettings, AccountView  # noqa: E402
from hydroshield.sessions import ACCOUNTS  # noqa: E402

ORIGIN = "http://127.0.0.1:8765"
OWN = {"Origin": ORIGIN}
GOOD = {"display_name": "River Fox", "language": "th", "notifications": False}


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "intake.sqlite3")


def browser(app, account="demo-operator"):
    client = TestClient(app, base_url=ORIGIN)
    client.get("/intake-rehearsal")
    if account:
        assert client.post("/demo/session", headers=OWN, json={"account": account}).status_code == 200
    return client


def test_no_personal_field_exists():
    assert set(AccountSettings.model_fields) == {"display_name", "language", "notifications"}
    for name in ("email", "password", "birth_year", "gender", "role", "tenant", "account"):
        with pytest.raises(ValidationError):
            AccountSettings.model_validate({**GOOD, name: "x"})
        assert name in ("role", "tenant", "account") or name not in AccountView.model_fields


@pytest.mark.parametrize("wrong", [
    {"display_name": "fox@example.com"}, {"display_name": "a‮b"}, {"display_name": "a\nb"}, {"display_name": "x" * 41}, {"display_name": None},
    {"language": "fr"}, {"notifications": "yes"}, {"notifications": 1}])
def test_a_wrong_value_is_refused(app, wrong):
    client = browser(app)
    reply = client.put("/demo/account", headers=OWN, json={**GOOD, **wrong})
    assert reply.status_code == 400 and "alias" in reply.json()["detail"]
    assert client.get("/demo/account").json()["saved"] is False


@pytest.mark.parametrize("account", ACCOUNTS)
def test_settings_are_kept_for_one_account_in_one_browser(app, account):
    first, second = browser(app, account), browser(app, account)
    assert first.put("/demo/account", headers=OWN, json={**GOOD, "display_name": "  River Fox "}).json()["settings"] == GOOD
    found = first.get("/demo/account")
    assert found.json() == {"account": account, "role": ACCOUNTS[account].value, "tenant": "demo", "settings": GOOD, "saved": True, "linked_accounts": []}
    assert found.headers["cache-control"] == "no-store"
    assert second.get("/demo/account").json()["settings"]["display_name"] == ""  # The same demo account, another person.
    other = next(name for name in ACCOUNTS if name != account)
    first.post("/demo/session", headers=OWN, json={"account": other})
    assert first.get("/demo/account").json()["saved"] is False
    first.post("/demo/session", headers=OWN, json={"account": account})
    assert first.get("/demo/account").json()["settings"] == GOOD  # Still there after signing in again.
    assert first.delete("/demo/account", headers=OWN).json()["saved"] is False and first.get("/demo/account").json()["saved"] is False


def test_another_tenant_does_not_see_the_settings(app, tmp_path, monkeypatch):
    first = browser(app)
    first.put("/demo/account", headers=OWN, json=GOOD)
    keys = app.state.sessions._keys
    assert any(name.startswith("hydroshield:demo:account:demo-operator:") for name in keys._items)
    assert not any("River Fox" in name for name in keys._items)
    monkeypatch.setenv("HYDROSHIELD_TENANT", "city-b")
    other = create_app(tmp_path / "b.sqlite3")
    other.state.sessions._keys = keys  # One shared store for both.
    client = browser(other)
    client.cookies.set("hydroshield_intake_run", first.cookies["hydroshield_intake_run"])
    assert client.get("/demo/account").json()["saved"] is False


def test_only_a_signed_in_person_on_the_own_page_may_change_settings(app):
    visitor, client = browser(app, None), browser(app)
    assert [visitor.request(method, "/demo/account", headers=OWN, json=GOOD).status_code for method in ("GET", "PUT", "DELETE")] == [401] * 3
    for headers in ({}, {"Origin": "https://evil.example"}):
        assert client.put("/demo/account", headers=headers, json=GOOD).status_code == 403
        assert client.delete("/demo/account", headers=headers).status_code == 403
    assert client.put("/demo/account", headers=OWN, content=b"x" * 5000).status_code == 400
