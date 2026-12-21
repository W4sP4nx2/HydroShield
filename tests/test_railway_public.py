"""Local Railway rehearsal. No host or external database required."""

from secrets import token_urlsafe
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.intake_demo import create_app
from deploy.railway.public_server import MinuteLimits, create_app as railway, origin_for, protect

ORIGIN = "https://map.example.org"


@pytest.mark.parametrize("bad", ["", "*", "https://*.example.org", "https://map.example.org/",
                                 "https://name@map.example.org", "http://map.example.org",
                                 "http://localhost:99999", "https://localhost"])
def test_no_public_wildcard_or_insecure_origins(bad):
    with pytest.raises(ValueError):
        origin_for(bad)
    assert origin_for(ORIGIN) == ORIGIN
    assert origin_for("http://127.0.0.1:18876") == "http://127.0.0.1:18876"


def test_limited_read_and_write_budgets_reset():
    rates = MinuteLimits()
    assert all(rates.allow("peer", True, 0) for _ in range(30))
    assert not rates.allow("peer", True, 1)
    assert all(rates.allow("peer", False, 1) for _ in range(600))
    assert not rates.allow("peer", False, 2)
    assert rates.allow("second", True, 3)
    assert rates.allow("peer", True, 61)


def test_reject_private_environment(monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.delenv("HYDROSHIELD_JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="secret"):
        railway()
    monkeypatch.setenv("HYDROSHIELD_JWT_SECRET", token_urlsafe(48))
    monkeypatch.setenv("DATABASE_URL", "postgresql://invalid.example")
    with pytest.raises(RuntimeError, match="Private services"):
        railway()


def test_public_reads_and_signed_same_origin_writes(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSHIELD_JWT_SECRET", token_urlsafe(48))
    monkeypatch.delenv("HYDROSHIELD_CLUSTER", raising=False)
    demo = create_app(tmp_path / "demo.sqlite3", public_demo=True)
    app = FastAPI()
    protect(app, ORIGIN, demo.state.sessions)

    @app.post("/example")
    def submit():
        return {"accepted": True}

    app.include_router(demo.router)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get("/demo/roles").status_code == 200
        for path in ("/demo/plugins", "/demo/cluster/region/br", "/demo/cluster/regional-water"):
            assert client.get(path).status_code == 404
        assert client.get("/demo/roles", headers={"Host": "other.example.org"}).status_code == 403
        assert client.get("/demo/roles", headers={"Origin": "https://other.example.org"}).status_code == 403
        headers = {"Origin": ORIGIN}
        assert client.post("/example", headers=headers, json={}).status_code == 401
        client.cookies.set("hydroshield_access", "operator")
        assert client.post("/example", headers=headers, json={}).status_code == 401
        client.cookies.clear()
        assert client.post("/demo/session", json={"account": "demo-operator"}).status_code == 403
        assert client.post("/demo/session", headers=headers, json={"account": "demo-operator"}).status_code == 200
        access = client.cookies["hydroshield_access"]
        assert client.post("/example", headers=headers, json={}).status_code == 200
        assert client.post("/example", headers=headers, content=b"x" * 16385).status_code == 413
        assert client.delete("/demo/session", headers=headers).status_code == 200
        client.cookies.set("hydroshield_access", access)
        assert client.post("/example", headers=headers, json={}).status_code == 401
        for _ in range(31):
            last = client.post("/example", headers=headers, json={})
        assert last.status_code == 429
