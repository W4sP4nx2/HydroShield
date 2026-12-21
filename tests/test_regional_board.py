"""Request boundaries, pinned inputs, native geometry and offline agent contracts."""

import json
import shutil
import subprocess
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.cluster import local, region
from scripts.atlas_water import ocean
from scripts.regional_pack import chart, stations, vectors
from scripts.regional_inputs import pixel
from tests.test_agents import make as make, provider


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    monkeypatch.setattr(region, "ROOT", tmp_path)
    monkeypatch.delenv("HYDROSHIELD_STAGING_ORIGIN", raising=False)
    monkeypatch.delenv(region.PUBLIC_KEY, raising=False)
    for name in ("br", "th", "bkk"):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"region": name, "sites": [{"id": "4", "ll": [-49.1, -26.9]}]})
        )
    app = FastAPI()
    region.register(app)
    with TestClient(app, base_url="http://localhost:8870") as client:
        yield client


@pytest.mark.parametrize("code", ["br", "th", "bkk"])
def test_fixed_region_only(atlas, code):
    path = "/demo/cluster/region/" + code
    response = atlas.get(path)
    assert response.json()["region"] == code
    assert response.headers["cache-control"] == "no-store"
    assert atlas.get(path, headers={"host": "localhost:8871"}).status_code == 403
    assert atlas.post(path).status_code == 405
    assert atlas.get(path + "?url=https://example.org").status_code == 404


def test_reject_locked_region_and_staging(atlas, monkeypatch):
    assert atlas.get("/demo/cluster/region/au").status_code == 404
    monkeypatch.setenv("HYDROSHIELD_STAGING_ORIGIN", "https://example.org")
    assert atlas.get("/demo/cluster/region/br").status_code == 403


def test_no_map_key_in_bundles_or_ordinary_response(atlas, monkeypatch):
    path = "/demo/cluster/region/br/embed/4"
    assert atlas.get(path).status_code == 404
    sample = "example" * 6
    monkeypatch.setenv(region.PUBLIC_KEY, sample)
    assert local.child_env("gateway", {}, {})[region.PUBLIC_KEY] == sample
    for name in ["web-1", "agent-1", "storage", "rust"]:
        assert region.PUBLIC_KEY not in local.child_env(
            name, {region.PUBLIC_KEY: sample}, {}
        )
    assert sample not in atlas.get("/demo/cluster/region/br").text
    assert atlas.get(path + "0").status_code == 404
    res = atlas.get(path, follow_redirects=False)
    assert res.status_code == 307
    url = urlsplit(res.headers["location"])
    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "www.google.com",
        "/maps/embed/v1/place",
    )
    assert parse_qs(url.query)["q"] == ["-26.900000,-49.100000"]


def test_projection_and_extract_omit_other_tags():
    assert pixel(0, 0) == [524288, 524288]
    doc = {
        "elements": [
            {
                "type": "way",
                "tags": {
                    "name": "Rio Itajaí-Açu",
                    "waterway": "river",
                    "extra": "omit",
                },
                "geometry": [
                    {"lat": 0, "lon": 0},
                    {"lat": 0, "lon": 0},
                    {"lat": 0, "lon": 1},
                ],
            }
        ]
    }
    result = vectors(doc, pixel(0, 0))
    assert result["main"] == [[0.0, 0.0, 2912.7, 0.0]]
    assert "omit" not in json.dumps(result)


def test_changed_municipal_file_is_rejected(tmp_path):
    source = tmp_path / "source.json"
    source.write_text("{}")
    with pytest.raises(ValueError, match="Re-audit"):
        stations(source)


@pytest.mark.skipif(not shutil.which("rustc"), reason="Needs Rust")
def test_distance_table(tmp_path):
    binary = tmp_path / "region"
    subprocess.run(
        ["rustc", "--edition=2024", "scripts/region.rs", "-o", binary], check=True
    )
    bases = [dict(ll=[0, 0]), dict(ll=[1, 0])]
    chart(binary, bases, [dict(ll=[1, 0]), dict(ll=[0, 0])])
    assert bases[0]["home"] == 1 and bases[1]["home"] == 0
    assert bases[0]["legs"] == [[111195, 90], [0, 0]]
    assert bases[1]["legs"][1] == [111195, 270]


@pytest.mark.parametrize("code,count", [("br", 21), ("th", 13), ("bkk", 13)])
def test_local_packs_when_installed(code, count):
    path = region.ROOT / f"{code}.json"
    if not path.is_file():
        pytest.skip("Local map extract required")
    doc = json.loads(path.read_bytes())
    assert doc["region"] == code and len(doc["sites"]) == count
    assert len(doc["bases"]) == 4 and doc["vectors"]["main"] and doc["boundary"]
    assert doc["terrain"].startswith("data:image/webp;base64,")
    assert all(doc["vectors"][name] for name in ("river", "main", "canal", "water"))
    if code == "bkk":
        assert doc["vectors"]["coast"] and doc["vectors"]["ocean"]
        assert any(row[0] == "Chao Phraya River" for row in doc["waterways"])
        assert any(row[3] == "canal" for row in doc["waterways"])
    if code == "th":
        assert any(row[0] == "Ping River" for row in doc["waterways"])
    if code in {"th", "bkk"}:
        chiang = code == "th"
        assert (
            doc["sites"][0]["name"]
            == doc["bases"][0]["name"]
            == ("Chiang Mai" if chiang else "Bangkok")
        )
        assert all(
            (18.6 < s["ll"][1] < 19 if chiang else 13.6 < s["ll"][1] < 13.9)
            for s in doc["sites"]
        )
        assert doc["bases"][0]["legs"][0][0] == 0
    assert all(("measures" in p) == (code == "br") for p in doc["sites"])
    for base in doc["bases"]:
        assert len(base["legs"]) == count
        assert min(d for d, _ in base["legs"]) == base["legs"][base["home"]][0]


@pytest.mark.parametrize("engine", ["langgraph", "adk"])
def test_dry_review_records_only_fixed_case(engine, make, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    seen = []
    agent = make(provider(seen=seen), role="operator")
    state = agent.get("/api/state").json
    if not state["engines"][engine]:
        pytest.skip("Engine not installed")
    evidence = next(row for row in state["cases"] if row["case_id"] == "FLOOD-01")
    assert state["key_mode"] == "header" and state["key_source"] is None
    result = agent.post(
        "/api/review",
        json={
            "case_id": "FLOOD-01",
            "engine": engine,
            "question": "Which evidence still needs review?",
        },
    ).json
    assert result["mode"] == "RULES_ONLY" and result["hold"] and not seen
    assert result["evidence_sha256"] == evidence["evidence_sha256"]
    trace = result["review_id"]
    assert agent.get(f"/api/runs/{trace}").json["run"]["tokens"] == 0
    assert agent.get(f"/api/runs/{trace}/conversation").json["run_id"] == trace


def test_coast_must_join_and_have_water_on_the_south_side():
    assert ocean([[2, 1, 3, 2], [1, 1, 2, 1]], 4) == [
        [1, 1, 2, 1, 3, 2, 3, 4, 1, 4, 1, 1]
    ]
    for coast in ([], [[1, 1, 2, 1], [3, 1, 4, 1]], [[4, 1, 1, 1]], [[0, 1, 1, 6]]):
        with pytest.raises(ValueError):
            ocean(coast, 4)


def test_globe_layers_cannot_resolve_google_locations(atlas, monkeypatch):
    (region.ROOT / "globe.json").write_text('{"coast":[]}')
    monkeypatch.setenv(region.PUBLIC_KEY, "example" * 6)
    assert atlas.get("/demo/cluster/region/globe").json() == {"coast": []}
    assert (
        atlas.get(
            "/demo/cluster/region/globe/embed/1", follow_redirects=False
        ).status_code
        == 404
    )
