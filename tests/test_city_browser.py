"""Exercise the local-only controls in the original HydroShield bundle."""
import asyncio
from pathlib import Path
import os

import pytest

from backend.cluster.city_monitor import SHIFTS, pump_step
from backend.cluster.river_engine import Engine
from test_intake_demo_browser import intake_url as intake_url
from tests.test_river_monitor import native

sync = pytest.importorskip("playwright.sync_api")


@native
def test_review_meter_states_and_responsive_controls(intake_url):
    async def readings():
        async with Engine() as engine:
            return {name: pump_step(await engine.energy(hours)) for name, hours in SHIFTS.items()}

    signal = {"at": 100, "river": {"mm": 2296, "action": "review", "lead": 15}, "shifts": asyncio.run(readings())}
    receipt = {"wave": 1, "last_wave": 2, "waves": 2, "level_mm": 2296, "lead_min": 15,
               "opened": 20, "due": 80, "escalated_at": 81, "ack_at": None}
    snapshot = {"signal": signal, "exercise": True, "now": 100, "review": receipt,
                "totals": {"opened": 1, "on_time": 0, "seen": 0}}
    errors, writes = [], []

    def local(route):
        url = route.request.url
        if not url.startswith(intake_url + "/"):
            errors.append("Unexpected external traffic")
            return route.abort()
        if url == intake_url + "/":
            page = route.fetch()
            return route.fulfill(response=page, body=page.text().replace(
                "<head>", '<head><meta name="hs-cluster" content="local">', 1))
        if url.endswith("/demo/cluster/city"):
            if route.request.method == "POST":
                writes.append(route.request.post_data_json)
                receipt["ack_at"] = 101
                return route.fulfill(json=receipt)
            return route.fulfill(json=snapshot)
        if url.endswith("/demo/roles"):
            response = route.fetch()
            table = response.json()
            table["current"] = "operator"
            return route.fulfill(json=table)
        if "/demo/cluster/river/" in url:
            return route.fulfill(json={"mode": "demo", "status": "loading"})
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
            page.goto(intake_url + "/#indicators", wait_until="domcontentloaded", timeout=60000)
            expect = sync.expect
            expect(page.locator("#city-state")).to_have_text("Supervisor review", timeout=20000)
            expect(page.locator("#city-ratio")).to_have_text("0.50 kWh/m³")
            page.locator("#city-history").click()
            page.locator("#city-compare").click()
            expect(page.locator("#city-log")).to_contain_text("2 waves")
            expect(page.locator("#city-plan")).to_contain_text("30 kWh above")
            expect(page.locator("#city-trigger")).to_contain_text("2.40 m in ~15 min")
            expect(page.locator("#city-budget")).to_contain_text("20 kWh above")
            page.select_option("#city-target", "45")
            expect(page.locator("#city-budget")).to_contain_text("135 kWh budget by 15 kWh")
            page.select_option("#city-target", "70")
            expect(page.locator("#city-budget")).to_contain_text("All three hours")
            for width in (320, 390, 768, 1366):
                page.set_viewport_size({"width": width, "height": 850})
                assert page.locator("#city-ops").evaluate("(e) => e.scrollWidth <= e.clientWidth")
            for value, label in (("load", "Different load"), ("idle", "No delivery"), ("gap", "Missing hour")):
                page.select_option("#city-shift", value)
                expect(page.locator("#city-change")).to_have_text(label)
                expect(page.locator("#city-target")).to_be_hidden()
                expect(page.locator("#city-plan")).not_to_contain_text("kWh above")
            expect(page.locator("#city-ratio")).to_have_text("Intensity unreported")
            expect(page.locator("#city-meters")).to_contain_text("—")
            page.select_option("#city-shift", "reference")
            expect(page.locator("#city-ratio")).to_have_text("0.40 kWh/m³")
            page.locator("#city-ack").click()
            expect(page.locator("#city-state")).to_have_text("Acknowledged")
            expect(page.locator("#city-ack")).to_be_hidden()
            assert writes == [{"action": "acknowledge", "wave": 1, "last_wave": 2}]
            page.locator("#city-wave").click()
            expect(page.locator("#river-source")).to_have_value("demo")
            expect(page.locator("#river-panel")).to_be_visible()
            snapshot["signal"] = None
            page.goto(intake_url + "/#indicators")
            expect(page.locator("#city-owner")).to_contain_text("monitor offline")
            expect(page.locator("#city-ratio")).to_have_text("Meter report unavailable")
            assert not errors
        finally:
            browser.close()
