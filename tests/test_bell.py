"""The bell shows each role its own work: one card for each case, and nothing that asks for no action."""

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("flask")

from backend.agents import monitor  # noqa: E402
from tests.test_agents import acting, make, review  # noqa: E402, F401
from tests.test_roles import EVERY  # noqa: E402


def cards(client):
    return client.get("/api/cards").json["cards"]


def groups(client):
    return {card["case_id"]: card["group"] for card in cards(client) if card["case_id"]}


def reject(client, case_id="INTAKE-02"):
    trace = review(client, case_id).json["review_id"]
    acting(client, "supervisor")
    assert client.post("/api/decision", json={"review_id": trace, "decision": "REJECT", "reviewer": "T"}).status_code == 200


def test_each_role_sees_only_its_own_work(make):  # noqa: F811
    client = make()
    found = groups(client)
    assert set(found.values()) == {"DECIDE"} and {"INTAKE-02", "FLOOD-01", "WATER-01"} <= set(found) and "INTAKE-01" not in found
    assert groups(acting(client, "operator")) == {"INTAKE-01": "DECIDE"}
    assert groups(acting(client, "energy")) == {"INTAKE-02": "REVIEW"}
    assert set(groups(acting(client, "analyst")).values()) == {"REVIEW"} and "INTAKE-02" not in groups(client)
    assert set(groups(acting(client, "everyone")).values()) == {"FYI"}


@EVERY
def test_many_notes_about_a_case_stay_one_card_and_information_is_not_counted(make, role):  # noqa: F811
    client = make()
    for _ in range(3):
        reject(client)
    feed = acting(client, role).get("/api/cards").json
    cases = [card["case_id"] for card in feed["cards"] if card["case_id"]]
    assert len(cases) == len(set(cases))
    assert feed["unread"] == sum(card["group"] != "FYI" for card in feed["cards"])
    service = next(card for card in feed["cards"] if card["case_id"] is None)
    assert service["group"] == "FYI" and (role != "everyone" or feed["unread"] == 0)
    if role == "analyst":
        note = next(card for card in feed["cards"] if card["case_id"] == "INTAKE-02")
        assert note["updates"] == 1  # The monitor already made one note of the three runs.
        after = client.post("/api/cards/ack", json={"card_id": note["id"]}).json  # One click closes it.
        assert "INTAKE-02" not in {card["case_id"] for card in after["cards"]}


def test_a_decision_closes_the_card_and_a_click_cannot(make):  # noqa: F811
    client = make()
    card = next(item for item in cards(client) if item["case_id"] == "INTAKE-02")
    refused = client.post("/api/cards/ack", json={"card_id": card["id"]})
    assert refused.status_code == 409 and "act on the case" in refused.json["error"] and "INTAKE-02" in groups(client)
    reject(client)
    assert "INTAKE-02" not in groups(client)
    case = next(item for item in client.get("/api/state").json["cases"] if item["case_id"] == "INTAKE-02")
    assert case["state"] == "HELD"  # Leaving the bell never ends a hold.


def test_a_case_that_waits_too_long_is_still_one_card_to_decide(make, monkeypatch):  # noqa: F811
    client = make()
    review(client, "INTAKE-02")

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(UTC) + timedelta(hours=1)
    monkeypatch.setattr(monitor, "datetime", Later)
    card = next(item for item in cards(client) if item["case_id"] == "INTAKE-02")
    assert (card["group"], card["updates"], card["hold"]) == ("DECIDE", 3, True) and "waited" in card["title"]


def test_information_can_be_marked_as_read(make):  # noqa: F811
    client = make(role="operator")
    service = [card for card in cards(client) if card["group"] == "FYI"]
    assert service
    for card in service:
        assert client.post("/api/cards/ack", json={"card_id": card["id"]}).status_code == 200
    assert not [card for card in cards(client) if card["group"] == "FYI"]
