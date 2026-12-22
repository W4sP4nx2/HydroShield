"""Check the saved five-part view on the actual integrated demo route."""

import os
from pathlib import Path

import pytest
from test_intake_demo_browser import intake_url as intake_url


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
def test_queue_walkthrough_is_local_and_read_only(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as pw:
        chrome = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", pw.chromium.executable_path
        )
        if not Path(chrome).is_file():
            pytest.skip("Local Chromium needed")
        browser = pw.chromium.launch(headless=True, executable_path=chrome)
        try:
            page = browser.new_page()
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(intake_url + "/#indicators", wait_until="networkidle")
            tour = page.locator("#pipeline-tour")
            sync.expect(tour).to_be_visible()
            requests = []
            page.on("request", lambda req: requests.append(req.url))
            tour.locator("summary").press("Enter")
            for w in (1360, 390, 320):
                page.set_viewport_size(dict(width=w, height=850))
                for i, case in enumerate(("intake", "match", "fit", "lookup", "human")):
                    step = tour.locator(f'[data-tour-step="{i}"]')
                    step.press("Enter")
                    sync.expect(step).to_have_attribute("aria-pressed", "true")
                    sync.expect(tour.locator("#pt-" + case)).to_be_visible()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                    if case == "fit":
                        sync.expect(tour.locator("meter")).to_have_count(6)
                        sync.expect(tour.locator("#pt-fit")).to_contain_text("17.14%")
                    if case == "lookup":
                        for k, phrase in (
                            ("wrong", "403"),
                            ("early", "No matches"),
                            ("write", "before the API"),
                            ("match", "sop-1"),
                        ):
                            tour.locator("#pt-scenario").select_option(k)
                            sync.expect(tour.locator("#pt-return")).to_contain_text(
                                phrase
                            )
                sync.expect(tour.locator("#pt-human")).to_contain_text(
                    "Pending human review"
                )
                tour.locator("#pt-next").press("Enter")
                sync.expect(tour.locator("#pt-title-1")).to_be_focused()
                sync.expect(tour.locator("#pt-prev")).to_be_disabled()
            assert not errors
            assert not requests
        finally:
            browser.close()
