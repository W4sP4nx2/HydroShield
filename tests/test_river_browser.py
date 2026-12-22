"""Run the bundled Flood review panel against real Rust frames with no remote traffic."""
import asyncio
from pathlib import Path
import os

import pytest

from backend.cluster.river_engine import Engine
from backend.cluster.river import benchmark
from test_intake_demo_browser import intake_url as intake_url
from tests.test_river_monitor import native

sync = pytest.importorskip("playwright.sync_api")


@native
def test_river_controls_and_compact_chart(intake_url):
    async def frames():
        async with Engine() as engine:
            return [(await engine.read(command)).model_dump() for command in
                    ("LOAD 120 -10800:-60 -7200:-40 -3600:-20 0:0", "DEMO 2", "GAP 2")]

    public, demo, gap = asyncio.run(frames())
    public.update(observed=1797771600, quality=130, benchmark=benchmark(),
                  seasons=[{"season":"SON","year":2026,"value":0.65}])
    public["history"] = [[time, 1450 + mm] for time, mm in public["history"]]
    public["forecast"] = [1450 + mm for mm in public["forecast"]]
    data = {"public": public, "demo": demo, "gap": gap}
    errors, requests = [], []

    def local(route):
        url = route.request.url
        if not url.startswith(intake_url + "/"):
            errors.append("Unexpected remote request")
            return route.abort()
        if url == intake_url + "/":
            page = route.fetch()
            return route.fulfill(response=page, body=page.text().replace(
                "<head>", '<head><meta name="hs-cluster" content="local">', 1))
        if url.endswith("/agents/api/satellite"):
            return route.fulfill(status=503, json={})
        if "/demo/cluster/river/" in url:
            mode = url.rsplit("/", 1)[1]
            requests.append(mode)
            return route.fulfill(json={"mode": mode, **data[mode]})
        return route.continue_()

    with sync.sync_playwright() as engine:
        path = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", engine.chromium.executable_path)
        if not Path(path).is_file():
            pytest.skip("Local Chromium required")
        browser = engine.chromium.launch(executable_path=path, headless=True)
        try:
            page = browser.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("http**://**/*", local)
            page.goto(intake_url + "/#flood", wait_until="networkidle")
            expect = sync.expect
            expect(page.locator("#river-height")).to_have_text("1.450 m")
            expect(page.locator("#river-projection")).to_have_text("1.498 m")
            expect(page.locator("#river-band")).to_be_hidden()
            expect(page.locator("#river-plot path")).to_have_count(2)
            expect(page.locator("#river-season")).to_contain_text("Warm · +0.65 °C")
            expect(page.locator("#river-season")).to_contain_text("Sep–Nov 2026")
            page.locator("#river-details summary").click()
            expect(page.locator("#river-results")).to_contain_text("Previous reading")
            expect(page.locator("#river-method")).to_contain_text("Levels only")
            for width in (320,390,768,1366):
                page.set_viewport_size({"width":width,"height":850})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator("#river-details summary").click()
            page.select_option("#river-source", "demo")
            expect(page.locator("#river-state")).to_have_text("Simulated")
            expect(page.locator("#river-climate")).to_be_hidden()
            expect(page.locator("#river-note")).to_have_text("Band reached in ~5 min")
            page.locator("#river-pause").click()
            expect(page.locator("#river-state")).to_have_text("Paused")
            count = len(requests)
            page.wait_for_timeout(3200)
            assert len(requests) == count
            page.locator("#river-pause").click()
            expect(page.locator("#river-state")).to_have_text("Simulated")
            page.select_option("#river-source", "gap")
            expect(page.locator("#river-message")).to_contain_text("Forecast withheld")
            expect(page.locator("#river-projection")).to_have_text("—")
            expect(page.locator("#river-plot path")).to_have_count(1)
            page.locator("#river-details summary").click()
            for width in (320, 390, 768, 1366):
                page.set_viewport_size({"width": width, "height": 850})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            data["public"] = {"status": "unavailable"}
            page.select_option("#river-source", "public")
            expect(page.locator("#river-data")).to_be_hidden()
            expect(page.locator("#river-state")).to_have_text("Unavailable")
            page.goto(intake_url + "/#water")
            expect(page.locator("#water-residual")).to_have_text("Unreported")  # No agent service here, so no reading.
            expect(page.locator(".analytes")).to_contain_text("Fluoride · mg/L")
            expect(page.locator(".analytes dd").get_by_text("Unreported",exact=True)).to_have_count(4)
            page.goto(intake_url + "/#evidence")
            expect(page.locator("#scene-retry")).to_be_visible()
            assert not errors
        finally:
            browser.close()
