"""Local UI tests on a disposable origin. The agent and store integration runs separately."""

import os
from pathlib import Path

import pytest

from test_intake_demo_browser import intake_url as intake_url

sync = pytest.importorskip("playwright.sync_api")


def test_operator_source_and_review_guards(intake_url):
    errors, writes, traffic = [], [], []
    evidence = {
        "case_id": "FLOOD-01",
        "state": "HELD",
        "data_class": "SYNTHETIC",
        "evidence_sha256": "a" * 64,
        "facts": {"R3": "2.62 m"},
    }
    state = {
        "key_mode": "header",
        "key_source": None,
        "cases": [evidence],
        "satellite": {"status": "UNAVAILABLE", "scenes": []},
        "engines": {"langgraph": True, "adk": True},
        "agents": [],
    }

    def local(route):
        req = route.request
        if not req.url.startswith(intake_url + "/"):
            errors.append("External request")
            return route.abort()
        path = req.url[len(intake_url) :]
        if path == "/":
            src = route.fetch()
            return route.fulfill(
                response=src,
                body=src.text().replace(
                    "<head>", '<head><meta name="hs-cluster" content="local">', 1
                ),
            )
        if path == "/agents/api/state":
            return route.fulfill(json=state)
        if path in ("/agents/api/hydro/chat", "/agents/api/review"):
            assert "x-ai-key" not in req.headers
            data = req.post_data_json
            traffic.append(path)
            if path.endswith("review"):
                writes.append(data)
                return route.fulfill(status=503, json={})
            reply = {
                "answer": "Demo case with a <script> tag",
                "label": "Demo rule",
                "mode": "SOURCES_ONLY",
                "scope": "ANSWERED",
                "sources": [{"source": "demo", "heading": "Cases > FLOOD-01: source"}],
                "suggestions": [],
                "notice": "",
            }
            return route.fulfill(json=reply)
        if "/demo/cluster/river" in path:
            return route.fulfill(json={"mode": "public", "status": "loading"})
        return route.continue_()

    with sync.sync_playwright() as playwright:
        path = os.getenv(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(path).is_file():
            pytest.skip("Local Chromium required")
        browser = playwright.chromium.launch(executable_path=path, headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(25000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("http**://**/*", local)
            page.goto(
                intake_url + "/#indicators",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            page.locator("#city-bench summary").click()
            expect = sync.expect
            expect(page.locator("#city-methods")).to_contain_text("3/3")
            page.select_option("#city-threshold", "sensitivity")
            expect(page.locator("#city-methods")).to_contain_text("10/10")
            for width in (320, 390, 768, 1366):
                page.set_viewport_size({"width": width, "height": 840})
                assert page.locator("#city-ops").evaluate(
                    "e=>e.scrollWidth<=e.clientWidth"
                )
            page.locator("#open-training").click()
            expect(page.locator("#optical-methods")).to_contain_text("57.28%")
            expect(page.locator("#scene-note")).not_to_be_empty(timeout=18000)
            expect(page.locator("#optical-methods")).to_contain_text("60.36%")
            for width in (320, 390, 768, 1366):
                page.set_viewport_size({"width": width, "height": 840})
                assert page.locator("#optical-history").evaluate(
                    "e=>e.scrollWidth<=e.clientWidth"
                )
            page.goto(intake_url + "/#indicators")
            page.locator("#open-blumenau").click()
            expect(page.locator("#case-blumenau .case-facts")).to_be_visible()
            expect(page.locator("#case-blumenau")).to_contain_text("24 neighbourhoods")
            assert not traffic
            page.goto(intake_url + "/#flood")
            page.locator("#support-camera").click()
            card = page.locator(".support-draft").last
            expect(card).to_contain_text("2.62 m")
            expect(card).to_contain_text("38 of 88")
            assert page.locator(".support-source script").count() == 0
            assert not writes
            page.locator("#hydro-close").click()
            page.locator("details").filter(has=page.locator("#flood-scenario")).locator(
                "summary"
            ).click()
            page.select_option("#flood-scenario", "stale")
            expect(page.locator("#support-camera")).to_be_disabled()
            page.locator("#hydro-bubble").click()
            card.locator("button").click()
            expect(card).to_contain_text("Review withheld")
            assert not writes
            page.select_option("#support-engine", "adk")
            page.locator("#hydro-input").fill("River rising fast")
            page.locator("#hydro-form button").click()
            expect(card).to_contain_text("Drawing excluded")
            card.locator("button").click()
            expect(card).to_contain_text("Unconfirmed")
            expect(card.locator("button")).to_be_disabled()
            assert (
                len(writes) == 1
                and writes[0]["engine"] == "adk"
                and writes[0]["case_id"] == "FLOOD-01"
            )
            state["key_source"] = "server"
            before = len(traffic)
            page.locator("#hydro-input").fill("River rising fast")
            page.locator("#hydro-form button").click()
            expect(page.locator("#hydro-log")).to_contain_text("Free mode unavailable")
            assert len(traffic) == before
            assert not errors
        finally:
            browser.close()
