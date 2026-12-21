import os
from pathlib import Path

import pytest

from test_intake_demo_browser import intake_url


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
def test_agent_cards_revalidate_and_recover_independently(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            assert page.goto(f"{intake_url}/#agent-contract").status == 200
            public_card_path = "/.well-known/agent-card.json"
            routing_card_path = "/demo/routing-review/a2a/.well-known/agent-card.json"
            public_card_url = intake_url + public_card_path
            public_status = page.locator("#agent-contract-state")
            routing_status = page.locator("#routing-contract-state")
            public_link = page.get_by_role("link", name="Open agent card JSON", exact=True)
            routing_link = page.get_by_role("link", name="Open routing card JSON", exact=True)
            public_skills = page.locator("#agent-contract-skills")
            routing_skills = page.locator("#routing-contract-skills")

            sync.expect(public_status).to_have_text("Published")
            sync.expect(routing_status).to_have_text("Published")
            page.locator("#agent-contract > .dev-details > summary").click()
            sync.expect(public_link).to_be_visible()
            sync.expect(public_link).to_have_attribute("href", public_card_path)
            sync.expect(routing_link).to_be_visible()
            sync.expect(routing_link).to_have_attribute("href", routing_card_path)
            sync.expect(public_skills.get_by_text("Vision release readiness")).to_be_visible()
            sync.expect(routing_skills.get_by_text("Reconcile a missed route")).to_be_visible()
            sync.expect(page.locator("#routing-contract-interface")).to_contain_text("Demo browser session")
            sync.expect(page.locator("#agent-contract-checked")).to_contain_text("UTC")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.route(public_card_url, lambda route: route.fulfill(status=503))
            navigation = page.get_by_role("navigation", name="Workspace", exact=True)
            settings = navigation.get_by_role("group", name="Technical settings sections")
            settings.get_by_role("button", name="API key and runtime", exact=True).click()
            with page.expect_response(lambda response: response.url == public_card_url) as check:
                settings.get_by_role("button", name="Agentic actions", exact=True).click()
            assert check.value.status == 503

            sync.expect(public_status).to_have_text("Unavailable")
            sync.expect(page.locator("#agent-contract-interface")).to_be_hidden()
            sync.expect(public_skills).to_be_hidden()
            sync.expect(public_link).to_be_hidden()
            sync.expect(page.locator("#agent-contract-checked")).to_be_hidden()
            sync.expect(routing_status).to_have_text("Published")
            sync.expect(routing_link).to_be_visible()
            sync.expect(routing_skills.get_by_text("Reconcile a missed route")).to_be_visible()

            page.unroute(public_card_url)
            with page.expect_response(lambda response: response.url == public_card_url) as check:
                page.get_by_role("button", name="Check agent cards", exact=True).click()
            assert check.value.status == 200

            sync.expect(public_status).to_have_text("Published")
            sync.expect(page.locator("#agent-contract-interface")).to_be_visible()
            sync.expect(public_skills.get_by_text("Vision release readiness")).to_be_visible()
            sync.expect(public_link).to_be_visible()
            sync.expect(routing_status).to_have_text("Published")
            sync.expect(routing_link).to_be_visible()
        finally:
            browser.close()
