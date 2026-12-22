"""Every copy of the public site shows the same intake decisions."""

from threading import Lock

import pytest
from fastapi.testclient import TestClient

from backend import intake_demo
from backend.shared_ledger import SECONDS
from hydroshield.sessions import RedisKeys

ORIGIN = "https://localhost"


class SharedKeys(RedisKeys):
    """The values that all copies see. `down` makes every call fail."""

    def __init__(self):
        self.errors, self.items, self.seconds, self.down, self._lock = (OSError,), {}, {}, False, Lock()

    def get(self, name):
        if self.down:
            raise OSError
        return self.items.get(name)

    def change(self, name, work):
        with self._lock:
            value, self.seconds[name], answer = work(self.get(name))
            self.items[name] = value
            return answer


@pytest.fixture
def copies(tmp_path, monkeypatch):
    """Two copies of the public site, each with its own disk, and one browser that may reach either."""
    keys = SharedKeys()
    monkeypatch.setattr(intake_demo, "open_keys", lambda: keys)
    sites = [TestClient(intake_demo.create_app(tmp_path / name / "demo.sqlite3", public_demo=True), base_url=ORIGIN) for name in ("one", "two")]
    sites[1]._cookies = sites[0]._cookies  # The setter would copy them.
    return keys, *sites


def sign_in(client, role):
    assert client.post("/demo/session", headers={"Origin": ORIGIN}, json={"account": f"demo-{role}"}).status_code == 200


def digest(client, case_id):
    return next(case["evidence_sha256"] for case in client.get("/demo/intake/state").json()["cases"] if case["case_id"] == case_id)


def decide(client, case_id, step, sha, **who):
    return client.post(f"/demo/intake/cases/{case_id}/{step}", headers={"Origin": ORIGIN}, json={"evidence_sha256": sha, "confirmed": True, **who})


def test_a_decision_made_on_one_copy_is_seen_and_used_on_the_other(copies):
    keys, one, two = copies
    sha = digest(one, "INTAKE-01")
    sign_in(one, "operator")
    assert decide(one, "INTAKE-01", "acknowledge", sha, reviewer="op-demo").status_code == 200
    assert two.get("/demo/intake/state").json()["acknowledgements"]["INTAKE-01"]["reviewer"] == "op-demo"
    assert decide(two, "INTAKE-01", "acknowledge", sha, reviewer="someone-else").status_code == 409  # The first one stays.

    sign_in(two, "supervisor")
    assert decide(two, "INTAKE-01", "handoff", sha, approver_id="demo-duty-supervisor").status_code == 200
    state = one.get("/demo/intake/state").json()
    assert state["handoffs"].keys() == {"INTAKE-01"} and state["acknowledgements"].keys() == {"INTAKE-01"}
    ours = [name for name in keys.items if ":intake:" in name]
    assert len(ours) == 1 and keys.seconds[ours[0]] == SECONDS
    assert one.cookies["hydroshield_intake_run"] not in ours[0]


def test_another_visitor_sees_nothing(copies):
    _, one, two = copies
    sha = digest(one, "INTAKE-01")
    sign_in(one, "operator")
    decide(one, "INTAKE-01", "acknowledge", sha, reviewer="op-demo")
    two.cookies = {}
    assert two.get("/demo/intake/state").json()["acknowledgements"] == {}


def test_the_page_says_so_when_the_shared_store_is_down(copies):
    keys, one, _ = copies
    keys.down = True
    reply = one.get("/demo/intake/state")
    assert reply.status_code == 503 and "Try again" in reply.json()["detail"]
    assert one.get("/").status_code == 200


def test_a_local_start_keeps_its_file(tmp_path, monkeypatch):
    monkeypatch.setattr(intake_demo, "open_keys", SharedKeys)
    path = tmp_path / "demo.sqlite3"
    client = TestClient(intake_demo.create_app(path), base_url=ORIGIN)
    sha = digest(client, "INTAKE-01")
    sign_in(client, "operator")
    assert decide(client, "INTAKE-01", "acknowledge", sha, reviewer="op-demo").status_code == 200
    assert intake_demo.DemoLedger(path).read_acknowledgements(client.cookies["hydroshield_intake_run"])
