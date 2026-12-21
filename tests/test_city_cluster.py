"""Exercise the actual queue and signed HTTP sessions on isolated PostgreSQL/Redis."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import time

from hydroshield import cluster
from backend.cluster import city, city_monitor
from backend.cluster.river_engine import Engine
from tests.test_cluster import dashboard, isolated, isolated_stores as isolated_stores
from tests.test_river_monitor import native


@isolated
@native
def test_missed_review_restart_races_and_roles(tmp_path):
    # A restarted consumer sees the same clock, then a second crest.
    base = (int(time.time()) // 144 - 3) * 144
    wave = base // 144

    async def tick(when):
        async with Engine() as engine:
            await city_monitor.Monitor(engine, cluster.cache()).update(when)

    asyncio.run(tick(base + 3))
    asyncio.run(tick(base + 6))
    city.escalate(base + 62)
    path = city.PATH
    body = {"action": "acknowledge", "wave": wave, "last_wave": wave}
    with dashboard(tmp_path / "a") as a, dashboard(tmp_path / "b") as b:
        resp = a.get(path)
        assert resp.status_code == 200 and resp.headers["cache-control"] == "no-store"
        first = resp.json()
        assert first["signal"] is None  # expired sample
        review = first["review"]
        assert review["waves"] == 1 and review["lead_min"] == 15
        assert review["due"] == base + 63 and review["escalated_at"] is None
        assert a.post(path, json=body).status_code in (401, 403)
        assert b.get(path + "?source=public").status_code == 400
        assert b.post("/demo/session", json={"account": "demo-energy"}).status_code == 200
        assert b.post(path, json=body).status_code == 403
        assert a.post("/demo/session", json={"account": "demo-operator"}).status_code == 200
        assert a.post(path, json=body, headers={"Origin": "https://example.invalid"}).status_code == 403
        assert a.post(path, json={**body, "release": True}).status_code == 422

    # Escalation is independent of the viewer, and later observations cannot reset the clock.
    city.escalate(base + 63)
    city.escalate(base + 70)
    asyncio.run(tick(base + 150))
    with dashboard(tmp_path / "c") as c, dashboard(tmp_path / "d") as d:
        for client in (c, d):
            assert client.post("/demo/session", json={"account": "demo-operator"}).status_code == 200
        assert c.post(path, json=body).status_code == 409
        record = d.get(path).json()["review"]
        assert record["escalated_at"] == base + 63 and record["waves"] == 2
        assert record["due"] == review["due"]
        body["last_wave"] += 1
        with ThreadPoolExecutor(2) as pool:
            receipts = list(pool.map(lambda client: client.post(path, json=body).json(), (c, d)))
        assert receipts[0] == receipts[1] and receipts[0]["actor"] == "operator"
        asyncio.run(tick(base + 153))
        assert d.get(path).json()["totals"] == {"opened": 1, "seen": 1, "on_time": 0}
        # A new crest gets its own receipt, and old retries cannot acknowledge it.
        city.enqueue(wave + 2, int(time.time()), 2296, 15)
        assert c.post(path, json=body).json() == receipts[0]
        current = d.get(path).json()["review"]
        assert current["ack_at"] is None and current["wave"] == wave + 2
        ack = c.post(path, json=dict(action="acknowledge", wave=wave + 2, last_wave=wave + 2))
        assert ack.status_code == 200 and ack.json()["escalated_at"] is None
        assert d.get(path).json()["totals"]["on_time"] == 1
