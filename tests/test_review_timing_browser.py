"""Browser checks of simulated delay, coverage, station isolation and contract revision."""

import os
from pathlib import Path
import pytest
from test_intake_demo_browser import intake_url as intake_url

OUT = Path(__file__).resolve().parents[1] / "outputs"


@pytest.fixture
def versioned_server(request, monkeypatch, tmp_path):
    study = OUT / ("HydroShield-public-study-v%d.json" % request.param)
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(study))
    monkeypatch.setenv("HYDROSHIELD_QDRANT_PATH", str(tmp_path / "isolated"))
    monkeypatch.delenv("HYDROSHIELD_API_TOKEN", raising=False)
    monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    return request.getfixturevalue("intake_url"), request.param


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
@pytest.mark.parametrize("versioned_server", [5, 4], indirect=True)
def test_indicator_contract_and_timing(versioned_server, intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    origin, version = versioned_server
    with sync.sync_playwright() as p:
        chrome = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", p.chromium.executable_path)
        if not Path(chrome).is_file():
            pytest.skip("Local Chromium needed")
        browser = p.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        try:
            page.goto(origin + "/#agent-contract")
            sync.expect(page.locator("#agent-contract-interface")).to_contain_text(
                "Matches dashboard v5" if version == 5 else "Revision mismatch"
            )
            if version != 5:
                return
            page.locator(".nav-primary[data-group=indicators]").click()
            # A hash change transfers focus after the click. Wait for that navigation
            # to finish before tabbing into the newly visible overview.
            sync.expect(page.locator("#indicators h1")).to_be_focused()
            action = page.locator(".study-focus button")
            page.locator("#overview-research > summary").press("Enter")
            page.keyboard.press("Tab")
            sync.expect(action).to_be_focused()
            page.keyboard.press("Enter")
            sync.expect(page.locator("#timing")).to_be_visible()
            sync.expect(page.locator("#timing h1")).to_be_focused()
            assert page.locator("#timing-rule").input_value() == "monthly"
            sync.expect(page.locator("#timing-joint")).to_contain_text("205 distinct")
            for width in (1440, 768, 390, 320):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

            def counts():
                return [s.split()[0] for s in page.locator("#timing-cards strong").all_text_contents()]

            assert counts() == ["36", "41", "68", "70"]
            page.get_by_role("button", name="30 min delay", exact=True).click()
            assert counts() == ["0", "0", "35", "31"]
            for mode, long in [("fixed", ["35", "32"]), ("receipt_day", ["35", "35"]), ("matched", ["35", "29"])]:
                page.select_option("#timing-rule", mode)
                assert counts() == ["0", "0", *long]
            page.get_by_text("Method, more results and source", exact=True).click()
            page.locator("#timing-upstream > details > summary").click()
            sync.expect(page.locator("#timing-findings")).to_contain_text("0 of 96 comparisons")
            sync.expect(page.locator("#timing-findings")).to_contain_text("11 jumps · 38 rises overall · 107 false")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.select_option("#timing-site", "1")
            sync.expect(page.locator("#timing-upstream")).to_be_hidden()
            sync.expect(page.locator("#timing-joint")).to_contain_text("46 distinct")
            page.locator("#timing-open").click()
            sync.expect(page.locator("#turbidity h1")).to_be_focused()
            sync.expect(page.locator("#ts-station")).to_have_value("1")
            page.select_option("#ts-station", "0")
            page.get_by_text("Would the models have flagged a rise?", exact=True).click()
            page.locator("#ts-reveal").click()
            sync.expect(page.locator("#ts-outcome")).to_be_visible()
            page.locator("#ts-next").click()
            sync.expect(page.locator("#ts-outcome")).to_be_hidden()
            page.locator('#turbidity [data-nav="timing"]').click()
            sync.expect(page.locator("#timing h1")).to_be_focused()
            sync.expect(page.locator("#timing-site")).to_have_value("0")
            assert not errors
        finally:
            browser.close()
