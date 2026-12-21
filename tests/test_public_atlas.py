"""Exercise the public release boundary without any live service or private data."""

from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from threading import Thread
from urllib.parse import urlsplit

import pytest

from scripts import public_atlas, static_pages
from scripts.regional_pack import pack


def test_only_pinned_geography_can_enter_build(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "snapshot"
    source.mkdir()
    target.mkdir()
    names = public_atlas.inputs()
    assert len(names) == 160 and all(Path(name).name == name for name in names)
    assert not any("campaign" in name or "station" in name for name in names)
    monkeypatch.setattr(public_atlas, "inputs", lambda: ["osm.json"])
    (source / "br.json").write_text("private station data")
    with pytest.raises(ValueError, match="Missing"):
        public_atlas.verify(source, target)
    (source / "osm.json").write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        public_atlas.verify(source, target)
    digest = sha256(b"osm.json" + sha256(b"{}").digest()).hexdigest()
    monkeypatch.setattr(public_atlas, "INPUT_DIGEST", digest)
    public_atlas.verify(source, target)
    assert list(target.iterdir()) == [target / "osm.json"]
    with pytest.raises(ValueError, match="mix"):
        pack(source, "br", None, source / "br.json", public_places=public_atlas.PLACES["br"])


def test_public_places_have_four_bases_and_separate_ids():
    for region, count in {"br": 21, "th": 13, "bkk": 13}.items():
        ids = public_atlas.PLACES[region]
        assert len(ids) == len(set(ids)) == count
        assert len(public_atlas.BASES[region]) == 4
        assert set(public_atlas.BASES[region]) <= set(ids)


@pytest.fixture(scope="module")
def public(tmp_path_factory):
    inputs = Path(os.environ.get("HYDROSHIELD_ATLAS_INPUTS", "tmp/regional-inputs"))
    if not inputs.is_dir() or not (static_pages.DEMO / static_pages.PAGE).is_file():
        pytest.skip("Requires reviewed public basemap inputs and prepared dashboard")
    folder = tmp_path_factory.mktemp("atlas") / "public"
    static_pages.build(folder, inputs)
    return folder


def test_packaged_map_has_no_station_or_review_records(public):
    page = (public / "index.html").read_text()
    assert 'name="hs-cluster"' not in page and 'name="hs-maps"' not in page
    manifest = re.search(r'name="hs-atlas" content="(/assets/public-atlas\.[0-9a-f]{16}\.json)"', page)[1]
    regions = json.loads((public / manifest[1:]).read_text())["regions"]
    assert set(regions) == {"br", "th", "bkk"}
    for key, data in regions.items():
        assert all(set(site) == {"name", "address", "ll", "xy", "id"} for site in data["sites"])
        for base in data["bases"]:
            assert len(base["legs"]) == len(data["sites"])
            assert base["legs"][base["home"]][0] == 0
        file = public / data["asset"][1:]
        assert file.name == f"terrain-{key}.{sha256(file.read_bytes()).hexdigest()[:16]}.json"
        terrain = json.loads(file.read_text())
        assert terrain["region"] == key and terrain["terrain"].startswith("data:image/webp;base64,")
        assert terrain["vectors"]["main"] and "sites" not in terrain


@pytest.fixture
def public_url(public):
    # Stream the actual static bytes over loopback, like the public asset server.
    # Passing multi-megabyte terrain through the Playwright control pipe can stall reloads.
    handler = partial(SimpleHTTPRequestHandler, directory=str(public))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_public_board_navigation_and_isolation(public_url):
    sync = pytest.importorskip("playwright.sync_api")
    errors, paths = [], []
    blocked = set()

    def serve(route):
        request = route.request
        path = urlsplit(request.url).path
        paths.append(path)
        if not request.url.startswith(public_url + "/"):
            errors.append("unexpected external request")
            return route.abort()
        if any(token in path for token in blocked):
            return route.fulfill(status=503, body="unavailable")
        if path == "/" or path.startswith("/assets/"):
            return route.continue_()
        return route.fulfill(status=503, json={})

    with sync.sync_playwright() as runner:
        exe = os.getenv("HYDROSHIELD_CHROMIUM_PATH", runner.chromium.executable_path)
        if not Path(exe).is_file():
            pytest.skip("Chromium required")
        browser = runner.chromium.launch(executable_path=exe, headless=True)
        try:
            page = browser.new_page(viewport={"width": 1390, "height": 940})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", serve)
            page.set_default_timeout(30000)
            expect = sync.expect

            def at(key):
                return page.locator("#reg-" + key)

            page.goto(public_url + "/#indicators")
            expect(at("terrain")).to_have_attribute("data-selected", "4", timeout=12000)
            expect(at("base").locator("option:checked")).to_have_text("Blumenau")
            expect(at("site").locator("option")).to_have_count(21)
            assert not any("terrain-th." in p or "terrain-bkk." in p for p in paths)
            for key in ["file", "live", "gauge", "google-btn", "review", "wave"]:
                expect(at(key)).to_be_hidden()
            at("country").select_option("th")
            expect(at("base").locator("option:checked")).to_have_text("Chiang Mai")
            expect(at("terrain")).to_be_visible()
            at("city").select_option("bkk")
            at("base").select_option("1")
            at("site").select_option("2")
            expect(at("terrain")).to_have_attribute("data-selected", "2")
            expect(at("route")).to_be_visible()
            assert "city=bangkok&base=1&site=2" in page.url
            page.set_viewport_size({"width": 375, "height": 850})
            page.reload(wait_until="domcontentloaded")
            expect(at("terrain")).to_have_attribute("data-selected", "2", timeout=20000)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            at("replay").click()
            expect(at("benchmark")).to_be_visible()
            expect(at("bench-cities").locator('[aria-pressed="true"]')).to_have_text("Bangkok")
            at("exit-replay").click()
            at("globe-btn").click()
            expect(at("world")).to_be_visible()
            at("br").click()
            expect(at("terrain")).to_have_attribute("data-selected", "4")
            blocked.add("terrain-th.")
            page.goto(public_url + "/?region=th&city=chiang-mai&base=2&site=3#indicators")
            expect(at("map-status")).to_contain_text("unavailable")
            expect(at("terrain")).to_be_hidden()
            blocked.clear()
            at("map-status").get_by_role("button").click()
            expect(at("terrain")).to_have_attribute("data-selected", "3")
            blocked.add("public-atlas.")
            page.goto(public_url + "/?replay=1#indicators")
            expect(at("benchmark")).to_be_visible()
            assert not any(p.startswith(("/demo/plugins", "/demo/cluster")) for p in paths)
            assert not errors
        finally:
            browser.close()
