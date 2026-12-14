"""Shared review discovery, authenticated parity and failure isolation."""

import json
from pathlib import Path
from secrets import token_hex
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
import pytest

from backend.intake_demo import create_app
from hydroshield.shared_receipt import SUMMARY_SHA256, shared_payload
from test_a2a import DISCOVERY, HEADERS, ORIGIN, message

OUT = Path(__file__).resolve().parents[1] / "outputs"
SHARED = OUT / "Station-replay/shared"
PARENT = OUT / "HydroShield-public-study-v5.json"
OLDER = OUT / "HydroShield-public-study-v4.json"
SKILL = "shared-review"


@pytest.fixture
def startup(tmp_path, monkeypatch):
    token = token_hex(16)
    monkeypatch.setenv("HYDROSHIELD_QDRANT_PATH", str(tmp_path / "isolated"))
    monkeypatch.setenv("HYDROSHIELD_RELEASE_BUNDLE_PATH", str(tmp_path / "absent"))
    monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    monkeypatch.setenv("HYDROSHIELD_API_TOKEN", token)
    for source in (PARENT, SHARED / "summary.json", SHARED / "metrics.csv"):
        (tmp_path / source.name).write_bytes(source.read_bytes())
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(tmp_path / PARENT.name))
    monkeypatch.setenv("HYDROSHIELD_SHARED_REVIEW_SUMMARY", str(tmp_path / "summary.json"))

    def start():
        app = create_app(tmp_path / "demo.sqlite3", edge_api=True)
        return TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000))

    return start, {**HEADERS, "Authorization": f"Bearer {token}"}


def discovery(client):
    card = client.get(DISCOVERY).raise_for_status().json()
    assert client.get("/edge" + DISCOVERY).raise_for_status().json() == card
    endpoint = urlsplit(card["supportedInterfaces"][0]["url"]).path + "/message:send"
    return card, endpoint


def test_shared_review_identity_and_no_stale_metrics(startup, tmp_path):
    start, auth = startup
    with start() as client:
        card, url = discovery(client)
        assert card["version"] == "1.2.0"
        assert str(tmp_path) not in json.dumps(card)
        assert auth["Authorization"].split()[1] not in json.dumps(card)
        (shared,) = [s for s in card["skills"] if s["id"] == SKILL]
        assert shared["tags"] == ["research", "read-only", f"summary_sha256:{SUMMARY_SHA256}"]
        assert shared["examples"] == [SKILL]
        for headers in (HEADERS, {**HEADERS, "Authorization": "Bearer bad"}):
            assert client.post(url, headers=headers, json=message(SKILL)).status_code == 401

        def invoke(skill=SKILL):
            result = client.post(url, headers=auth, json=message(skill))
            assert result.headers["cache-control"] == "no-store"
            assert str(tmp_path) not in result.text
            return result

        parent = json.loads(PARENT.read_bytes())
        expected = shared_payload(SHARED / "summary.json", parent)
        assert len(expected["metrics"]) == 240
        assert expected["deployment_authorized"] is False
        assert expected["decision"] == "REQUEST_INDEPENDENT_REVIEW"
        assert invoke().json()["message"]["parts"][0]["data"] == expected
        for target in (tmp_path / "metrics.csv", tmp_path / "summary.json", tmp_path / PARENT.name):
            valid = target.read_bytes()
            target.write_bytes(OLDER.read_bytes() if target.name == PARENT.name else valid + b" ")
            denied = invoke()
            assert denied.status_code == 503 and denied.json()["error"]["status"] == "UNAVAILABLE"
            assert client.get(DISCOVERY).json() == card
            if target.name != PARENT.name:
                assert invoke("public-indicators").json()["message"]["parts"][0]["data"] == parent
            target.unlink()
            assert invoke().status_code == 503
            target.write_bytes(valid)
            assert invoke().json()["message"]["parts"][0]["data"] == expected


@pytest.mark.parametrize("source", ["summary.json", "metrics.csv", PARENT.name])
def test_no_late_activation_without_restart(startup, tmp_path, source):
    start, auth = startup
    target = tmp_path / source
    valid = target.read_bytes()
    target.write_bytes(OLDER.read_bytes() if source == PARENT.name else b"invalid")
    with start() as client:
        card, url = discovery(client)
        (shared,) = [s for s in card["skills"] if s["id"] == SKILL]
        assert shared["tags"] == ["research", "read-only", "summary_unavailable"]
        assert client.post(url, headers=auth, json=message(SKILL)).status_code == 503
        assert client.post(url, headers=auth, json=message("public-indicators")).status_code == 200
        target.write_bytes(valid)
        assert client.post(url, headers=auth, json=message(SKILL)).status_code == 503
    with start() as client:
        assert client.post(url, headers=auth, json=message(SKILL)).status_code == 200


@pytest.mark.parametrize(
    "missing,version",
    [
        ("HYDROSHIELD_SHARED_REVIEW_SUMMARY", "1.1.0"),
        ("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", "1.0.0"),
    ],
)
def test_unconfigured_shared_review_is_absent(startup, monkeypatch, missing, version):
    start, auth = startup
    monkeypatch.delenv(missing)
    with start() as client:
        card, url = discovery(client)
        assert card["version"] == version
        assert not any(s["id"] == SKILL for s in card["skills"])
        assert client.post(url, headers=auth, json=message(SKILL)).status_code == 503
