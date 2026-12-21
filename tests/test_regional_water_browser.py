"""Exercise native signals, terrain, narrow displays, stale states and role-scoped receipts."""

import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from backend.cluster import regional_monitor as monitor, regional_feeds as feeds
from backend.cluster.region import ROOT
from hydroshield.roles import RoleId, matrix
from test_intake_demo_browser import intake_url as intake_url
from tests.test_regional_water import NOW, documents

sync = pytest.importorskip("playwright.sync_api")


@pytest.mark.skipif(
    not monitor.verified()
    or not all((ROOT / f"{k}.json").is_file() for k in feeds.STATIONS),
    reason="Build local atlas and Rust rules first",
)
def test_station_pin_case_and_new_observation(intake_url):
    raw = feeds.parse(documents(), NOW)
    cases = {
        k: monitor.present(monitor.assemble(k, v, {}, NOW, True), NOW)
        for k, v in raw.items()
    }
    writes, external, errors = [], [], []

    def local(route):
        request = route.request
        if not request.url.startswith(intake_url + "/"):
            external.append(urlsplit(request.url).hostname)
            return route.abort()
        path = urlsplit(request.url).path
        if path == "/":
            original = route.fetch(url=intake_url + "/")
            return route.fulfill(
                response=original,
                body=original.text().replace(
                    "<head>", '<head><meta name="hs-cluster" content="local">', 1
                ),
            )
        if path == "/demo/roles":
            roles = matrix(
                RoleId.OPERATOR,
                "region",
                sign_in=True,
                ends_at=int(time.time()) + 600,
                ends_others=False,
            )
            return route.fulfill(json=roles.model_dump(mode="json"))
        if path.startswith("/demo/cluster/region/") and path.split("/")[-1] in (
            "br",
            "th",
            "bkk",
            "globe",
        ):
            return route.fulfill(
                path=ROOT / (path.split("/")[-1] + ".json"),
                content_type="application/json",
            )
        if path == "/demo/cluster/regional-water":
            if request.method == "POST":
                writes.append(request.post_data_json)
                return route.fulfill(
                    json={"id": writes[-1]["id"], "actor": "operator", "at": NOW}
                )
            return route.fulfill(json=dict(now=NOW, cases=cases))
        if path == "/agents/api/review":
            writes.append("exercise")
            return route.abort()
        return route.continue_()

    with sync.sync_playwright() as runner:
        executable = os.getenv(
            "HYDROSHIELD_CHROMIUM_PATH", runner.chromium.executable_path
        )
        if not Path(executable).is_file():
            pytest.skip("Local Chromium required")
        browser = runner.chromium.launch(executable_path=executable, headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("http**://**/*", local)
            page.goto(
                intake_url + "/?replay=1#indicators",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            expect = sync.expect

            def at(key):
                return page.locator("#reg-" + key)

            expect(at("gauge")).to_contain_text("Rising fast", timeout=20000)
            expect(at("benchmark")).to_be_visible()
            at("exit-replay").click()
            expect(page).to_have_url(intake_url + "/?region=br&base=0&site=4#indicators")
            at("replay").click()
            expect(at("bench-stats")).to_contain_text("2 / 2")
            expect(at("bench-stats")).to_contain_text("1 / 1")
            at("bench-cities").get_by_text("Chiang Mai").click()
            expect(at("bench-stats")).to_contain_text("8h")
            expect(at("bench-rows")).to_contain_text("12h")
            at("bench-cities").get_by_text("Bangkok").click()
            expect(at("bench-rows")).to_contain_text("Missed")
            expect(at("bench-rows")).to_contain_text("2h 29m")
            at("bench-details").locator("summary").click()
            expect(at("bench-rises")).to_contain_text("15 stayed below")
            expect(at("bench-control")).to_contain_text("unknown")
            page.set_viewport_size({"width": 320, "height": 840})
            assert at("benchmark").evaluate("e=>e.scrollWidth<=e.clientWidth")
            page.keyboard.press("Escape")
            expect(at("country")).to_have_value("br")
            at("gauge").click()
            at("case-replay").click()
            expect(at("bench-stats")).to_contain_text("1 / 1")
            at("exit-replay").click()
            expect(at("evidence")).to_be_visible()
            assert not writes
            page.set_viewport_size({"width": 1366, "height": 900})
            expect(at("gauge-title")).to_contain_text("Blumenau")
            expect(at("history")).to_be_visible()
            expect(at("criteria")).to_contain_text("4.00 m")
            expect(at("confirm")).to_be_visible()
            at("confirm").click()
            expect(at("case-note")).to_contain_text("Reviewed by operator")
            assert writes == [dict(id=cases["br"]["id"], key="br")]
            at("dismiss").click()
            at("country").select_option("th")
            expect(at("gauge")).to_contain_text("Level reached")
            at("live").click()
            expect(at("criteria")).to_contain_text("Critical gauge level 3.70 m")
            expect(at("rain-read")).to_have_text("20.25 mm")
            cases["th"] = monitor.present(
                monitor.assemble("th", {"rain": raw["th"]["rain"]}, {}, NOW, True), NOW
            )
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(at("case-note")).to_contain_text("New evidence")
            expect(at("confirm")).to_be_hidden()
            expect(at("trigger")).to_contain_text("Heavy rain")
            expect(at("level-read")).to_have_text("—")
            at("dismiss").click()
            at("city").select_option("bkk")
            expect(at("cue")).to_contain_text("Data gap")
            for width in (390, 320, 768, 1366):
                page.set_viewport_size({"width": width, "height": 840})
                page.wait_for_timeout(200)
                expect(at("gauge")).to_be_visible()
                assert page.locator("#regional-board").evaluate(
                    "e=>e.scrollWidth<=e.clientWidth"
                )
                at("gauge").click()
                expect(at("level-read")).to_have_text("-0.11 m MSL")
                expect(at("rain-time")).to_contain_text("stale")
                assert at("evidence").evaluate("e=>e.scrollWidth<=e.clientWidth")
                at("show-station").click()
            at("globe-btn").click()
            expect(at("gauge")).to_be_hidden()
            at("locate").click()
            expect(at("terrain")).to_be_visible()
            expect(at("gauge")).to_be_visible()
            assert len(writes) == 1 and not external and not errors
        finally:
            browser.close()
