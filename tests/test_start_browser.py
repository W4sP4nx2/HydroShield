"""Get started: one chat that moves between the page and the bubble, a model switcher and a context meter."""

import os
from pathlib import Path

import pytest

from test_intake_demo_browser import intake_url as intake_url

sync = pytest.importorskip("playwright.sync_api")
MODELS = [{"id": "a/one", "name": "Model One", "provider": "OpenRouter", "context": 1000},
          {"id": "a/two", "name": "Model Two", "provider": "OpenRouter", "context": 1000},
          {"id": "three", "name": "Model Three", "provider": "Groq", "context": 1000}]


def test_the_start_page_chat_model_and_context(intake_url):
    asked, errors, key = [], [], {"set": False}

    def agents(route):
        path, request = route.request.url.split("/agents/api/")[1], route.request
        if path == "key":
            key["set"] = True
            return route.fulfill(json={"key_source": "browser", "provider": "OpenRouter", "model": "a/one"})
        if path == "hydro/status":
            return route.fulfill(json={"role_questions": {}, "models": MODELS})
        if path == "state":
            return route.fulfill(json={"key_source": None, "provider": "OpenRouter" if key["set"] else None, "model": "a/one" if key["set"] else None,
                                       "cases": [], "satellite": {"status": "UNAVAILABLE", "scenes": []}, "engines": {"adk": False}})
        if path == "hydro/chat":
            asked.append((request.post_data_json, request.headers.get("x-ai-key")))
            return route.fulfill(json={"answer": "A stand-in answer.", "scope": "ANSWERED", "mode": "AI_ASSISTED", "label": "Demo", "notice": "", "suggestions": [],
                                       "sources": [{"source": "demo", "heading": "Demo"}], "usage": {"provider": "OpenRouter", "model": "a/two", "latency_ms": 5, "cached": False, "tokens": 250}})
        return route.fulfill(status=503, json={})

    with sync.sync_playwright() as playwright:
        chromium = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path)
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(6000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/agents/api/**", agents)
            page.goto(intake_url)
            expect = sync.expect
            expect(page.locator("#start h1")).to_be_visible()
            expect(page.locator("#hydro-bubble")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.locator("#hydro-model").click()
            page.get_by_role("button", name="Model Two").click()
            expect(page.locator("#hydro-key-status")).to_have_text("Model Two needs a key from OpenRouter.")
            page.locator("#hydro-key").fill("sk-or-v1-" + "a" * 32)
            page.get_by_role("button", name="Check and use").last.click()
            expect(page.locator("#hydro-key-form")).to_be_hidden()
            expect(page.locator("#hydro-model-name")).to_have_text("Model Two")

            page.locator("#hydro-input").fill("Why is INTAKE-02 on hold?")
            page.locator("#hydro-input").press("Enter")
            expect(page.locator("#hydro-log")).to_contain_text("A stand-in answer.")
            assert asked[0][0]["model"] == "a/two" and asked[0][1]
            page.locator("#hydro-context").click()
            expect(page.locator("#hydro-context-info")).to_contain_text("25.0%")
            assert "sk-or" not in page.evaluate("JSON.stringify(localStorage)")

            page.locator('.navigation [data-nav="plugins"]').click()
            expect(page.locator("#hydro-panel")).to_be_hidden()
            page.locator("#hydro-bubble").click()
            expect(page.locator("#hydro-log")).to_contain_text("A stand-in answer.")  # The same conversation.
            page.locator("#hydro-new").click()
            expect(page.locator("#hydro-log")).not_to_contain_text("A stand-in answer.")
            page.goto(intake_url + "/#no-such-page")
            page.reload()
            expect(page.locator("#start h1")).to_be_visible()
            assert not errors
        finally:
            browser.close()


def test_the_last_language_picked_wins(intake_url):
    """A slow Thai file must not replace the English that was picked after it."""
    waiting = []
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path)
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(6000)
            page.route("**/i18n/th.json", waiting.append)
            page.goto(intake_url)
            with page.expect_request("**/i18n/th.json"):
                page.locator("#language").select_option("th")
            page.locator("#language").select_option("en")
            with page.expect_response("**/i18n/th.json"):
                waiting[0].continue_()
            page.wait_for_timeout(300)
            assert page.evaluate("document.documentElement.lang") == "en"
            sync.expect(page.locator("#start h1")).to_have_text("How can I help you get started?")
        finally:
            browser.close()
