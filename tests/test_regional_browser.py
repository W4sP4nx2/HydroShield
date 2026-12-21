"""Test the built dashboard against disposable services and signed exercises."""

import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import pytest
from backend.cluster.region import ROOT
from test_intake_demo_browser import intake_url as intake_url
from tests.test_agents import make as make, provider

sync = pytest.importorskip("playwright.sync_api")


@pytest.mark.skipif(
    not all((ROOT / f"{key}.json").is_file() for key in ("br", "th", "bkk")),
    reason="Build the local atlas first",
)
def test_regional_map_and_held_review(intake_url, make, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_AGENT_KEY_MODE", "header")
    writes, external, errors, provider_calls = [], [], [], []
    agent = make(provider(seen=provider_calls), role="operator")
    flags = {"blocked": False}

    def local(route):
        req = route.request
        if not req.url.startswith(intake_url + "/"):
            external.append(req.url.split("?")[0])
            return route.abort()
        path = urlsplit(req.url).path
        if path == "/":
            original = route.fetch(url=intake_url + "/")
            return route.fulfill(
                response=original,
                body=original.text().replace(
                    "<head>", '<head><meta name="hs-cluster" content="local">', 1
                ),
            )
        if path in (
            "/demo/cluster/region/br",
            "/demo/cluster/region/th",
            "/demo/cluster/region/bkk",
            "/demo/cluster/region/globe",
        ):
            return route.fulfill(
                path=ROOT / (path.split("/")[-1] + ".json"),
                content_type="application/json",
            )
        if path == "/demo/roles":
            return route.fulfill(json=agent.get("/api/roles").json)
        if path.startswith("/agents/api/"):
            if path == "/agents/api/review":
                assert "x-ai-key" not in req.headers
                writes.append(req.post_data_json)
            params = {"json": req.post_data_json} if req.post_data else {}
            response = agent.open(path[7:], method=req.method, **params)
            if path == "/agents/api/state" and flags["blocked"]:
                return route.fulfill(json={**response.json, "key_source": "server"})
            return route.fulfill(
                status=response.status_code,
                body=response.data,
                content_type="application/json",
            )
        if "/demo/cluster/river/" in path:
            return route.fulfill(json={"mode": "demo", "status": "loading"})
        if path == "/demo/cluster/city":
            return route.fulfill(
                json={
                    "exercise": True,
                    "signal": {
                        "at": 1,
                        "shifts": {},
                        "river": {"mm": 2296, "action": "review", "lead": 15},
                    },
                }
            )
        return route.continue_()

    with sync.sync_playwright() as runner:
        path = os.getenv("HYDROSHIELD_CHROMIUM_PATH", runner.chromium.executable_path)
        if not Path(path).is_file():
            pytest.skip("Local Chromium required")
        browser = runner.chromium.launch(executable_path=path, headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 900})
            page.set_default_timeout(18000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("http**://**/*", local)
            page.goto(
                intake_url + "/#indicators",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            expect = sync.expect

            def at(key):
                return page.locator("#reg-" + key)

            expect(at("country")).to_have_value("br", timeout=20000)
            expect(at("base").locator("option:checked")).to_have_text("Blumenau")
            expect(at("signal")).to_contain_text("15 min")
            expect(at("source")).to_contain_text("2026")
            expect(at("google-btn")).to_be_hidden()
            expect(at("pin")).to_have_attribute(
                "href",
                re.compile(
                    r"https://www.google.com/maps/search/.*-26.922319%2C-49.059672"
                ),
            )
            expect(at("terrain")).to_have_attribute("data-selected", "4")
            page.wait_for_timeout(400)
            area = at("terrain").bounding_box()
            at("terrain").click(
                position={"x": area["width"] / 2 - 18, "y": area["height"] / 2 - 10}
            )
            expect(at("site")).to_have_value("14")
            at("terrain").press("Enter")
            expect(at("file-id")).to_contain_text("BR-0-14")
            at("info").click()
            at("plus").click()
            expect(at("terrain")).to_have_attribute("data-zoom", "1.73")
            at("home").click()
            at("globe-btn").click()
            expect(at("world")).to_be_visible()
            at("world").click(position={"x": 201, "y": 73})
            expect(at("locked")).to_have_text("Not yet unlocked")
            page.set_viewport_size({"width": 320, "height": 840})
            assert page.locator(".reg-world-list").evaluate(
                "e=>e.getBoundingClientRect().top>document.querySelector('.reg-zoom').getBoundingClientRect().bottom"
            )
            at("th").click()
            page.set_viewport_size({"width": 1366, "height": 900})
            expect(at("country")).to_have_value("th")
            expect(at("city")).to_have_value("th")
            expect(at("base").locator("option:checked")).to_have_text("Chiang Mai")

            # At the shared north-up Thailand view the two pins are about
            # 21 CSS pixels apart. Exercise the actual globe, not just its menu.
            def thai_pin(south):
                at("globe-btn").click()
                expect(at("world")).to_be_visible()
                page.wait_for_timeout(420)
                box = at("world").bounding_box()
                radius = min(box["width"], box["height"]) * 0.435 * 1.42
                at("world").click(
                    position={
                        "x": box["width"] / 2 + radius * (0.008 if south else -0.017),
                        "y": box["height"] / 2 + radius * (0.045 if south else -0.043),
                    }
                )
                expect(at("terrain")).to_be_visible()

            thai_pin(True)
            expect(at("city")).to_have_value("bkk")
            expect(at("source")).to_contain_text("Krung Thep Maha Nakhon")
            expect(at("base").locator("option:checked")).to_have_text("Bangkok")
            expect(at("pin")).to_have_attribute(
                "href", re.compile(r"query=13\.7\d+%2C100\.\d+")
            )
            at("layers").locator("summary").click()
            expect(at("grid")).to_be_checked()
            expect(at("waterlines")).to_be_checked()
            at("grid").uncheck()
            at("waterlines").uncheck()
            assert "grid=off" in page.url and "waterlines=off" in page.url
            at("coast").click()
            expect(at("terrain")).to_have_attribute("data-extent", "gulf")
            assert "view=gulf" in page.url and "waterlines=off" not in page.url
            page.reload(wait_until="domcontentloaded")
            expect(at("terrain")).to_have_attribute(
                "data-extent", "gulf", timeout=20000
            )
            expect(at("grid")).not_to_be_checked()
            at("home").click()
            expect(at("terrain")).to_have_attribute("data-extent", "city")
            at("base").select_option("2")
            at("site").select_option("4")
            at("file").click()
            expect(at("file-id")).to_contain_text("BKK-2-04")
            assert "region=th&city=bangkok" in page.url
            page.reload(wait_until="domcontentloaded")
            expect(at("city")).to_have_value("bkk", timeout=20000)
            expect(at("base")).to_have_value("2")
            expect(at("site")).to_have_value("4")
            expect(at("file-id")).to_contain_text("BKK-2-04")
            at("info").click()
            thai_pin(False)
            expect(at("city")).to_have_value("th")
            expect(at("base").locator("option:checked")).to_have_text("Chiang Mai")
            at("city").select_option("bkk")
            expect(at("base").locator("option:checked")).to_have_text("Bangkok")
            at("globe-btn").click()
            assert "view=globe" in page.url
            page.reload(wait_until="domcontentloaded")
            expect(at("world")).to_be_visible(timeout=20000)
            at("bkk").click()
            expect(at("terrain")).to_be_visible()
            at("city").select_option("th")
            expect(at("values")).to_contain_text("—")
            expect(at("coverage")).to_contain_text("No municipal readings")
            at("base").select_option("2")
            at("site").select_option("4")
            expect(at("distance")).to_contain_text("15.5 km")
            page.reload(wait_until="domcontentloaded")
            expect(at("base")).to_have_value("2", timeout=20000)
            expect(at("site")).to_have_value("4")
            for width in (320, 390, 768, 1024, 1366):
                page.set_viewport_size({"width": width, "height": 840})
                assert page.locator("#regional-board").evaluate(
                    "e=>e.scrollWidth<=e.clientWidth"
                )
                assert page.locator(".reg-head").evaluate(
                    "e=>e.scrollWidth<=e.clientWidth"
                )
            expect(page.locator(".reg-queue span")).to_have_text("Demo queue")
            flags["blocked"] = True
            at("cases").click()
            expect(at("findings")).to_contain_text("unavailable")
            expect(at("review")).to_be_disabled()
            flags["blocked"] = False
            at("info").click()
            at("file").click()
            expect(at("review")).to_be_enabled()
            at("ask").click()
            expect(page.locator("#hydro-panel")).to_be_visible()
            expect(page.locator("#hydro-log")).to_contain_text("FLOOD-01")
            page.locator("#hydro-close").click()
            assert not writes
            at("review").click()
            expect(at("decision")).to_be_visible(timeout=30000)
            expect(at("filed")).to_be_visible()
            page.reload(wait_until="domcontentloaded")
            expect(at("decision")).to_be_visible(timeout=20000)
            assert writes == [
                {
                    "case_id": "FLOOD-01",
                    "engine": "langgraph",
                    "question": "Which evidence still needs review?",
                }
            ]
            at("site").select_option("2")
            expect(at("review")).to_be_enabled()
            expect(at("decision")).to_be_hidden()
            at("site").select_option("4")
            expect(at("decision")).to_be_visible()
            at("decision").click()
            expect(page.locator("#duty-person")).to_be_visible()
            expect(page.locator("#team-case")).to_contain_text("FLOOD-01")
            page.locator("#duty-alias").fill("test-operator")
            page.locator("#duty-choices").get_by_role(
                "button", name="Acknowledge"
            ).click()
            expect(page.locator("#duty-choices")).to_contain_text("Acknowledged")
            assert not external and not provider_calls and not errors
        finally:
            browser.close()
