"""Cross-replica signed observations on a disposable local cluster with no provider calls."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

from hydroshield import cluster
from backend.cluster import regional_monitor as monitor, regional_api as api
from tests.test_cluster import dashboard, isolated, isolated_stores as isolated_stores


@isolated
def test_signed_case_receipt_bound_to_observation(tmp_path, monkeypatch):
    assert monitor.verified()
    path = api.PATH
    store = cluster.cache()
    with dashboard(tmp_path / "a") as a, dashboard(tmp_path / "b") as b:
        assert a.get(path).json()["cases"] == {}
        assert store.exists(monitor.prefix() + "view")
        assert a.get(path + "?station=other").status_code == 400
        now = int(time.time())

        def publish(stage):
            data = dict(
                level=dict(at=now, mm=stage, ref=4000), rain=dict(at=now, centi_mm=0)
            )
            case = monitor.assemble("br", data, {}, now, True)
            store.set(monitor.prefix() + "cases", json.dumps(dict(br=case)))

        publish(4010)
        response = b.get(path)
        assert response.headers["cache-control"] == "no-store"
        case = response.json()["cases"]["br"]
        assert case["level"]["signal"] == "reached" and case["native"]
        body = {"id": case["id"], "key": "br"}
        assert a.post(path, json=body).status_code in (401, 403)
        assert (
            a.post("/demo/session", json={"account": "demo-energy"}).status_code == 200
        )
        assert a.post(path, json=body).status_code == 403
        for client in (a, b):
            assert (
                client.post(
                    "/demo/session", json={"account": "demo-operator"}
                ).status_code
                == 200
            )
        assert (
            a.post(
                path, json=body, headers={"Origin": "https://other.invalid"}
            ).status_code
            == 403
        )
        assert b.post(path, json={**body, "release": True}).status_code == 422
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(
                    lambda client: client.post(path, json=body).status_code, (a, b)
                )
            )
        assert 200 in results and set(results) <= {200, 409}
        receipt = b.get(path).json()["cases"]["br"]["review"]
        assert receipt["actor"] == "operator" and receipt["id"] == body["id"]
        assert a.post(path, json=body).json() == receipt
        assert b.get(path).json()["cases"]["br"]["level"]["signal"] == "reached"
        publish(4050)
        assert a.post(path, json=body).status_code == 409
        assert not b.get(path).json()["cases"]["br"]["review"]
        monkeypatch.setenv("HYDROSHIELD_STAGING_ORIGIN", "https://example.invalid")
        assert a.get(path).status_code in (400, 403)
