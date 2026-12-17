"""Compare every selectable shared-workload chart to the released CSV."""
import csv
import os
from pathlib import Path

import pytest
from test_intake_demo_browser import intake_url as intake_url

OUT = Path(__file__).resolve().parents[1] / "outputs"
STUDY = OUT / "Station-replay/shared"


@pytest.fixture
def shared_server(request, monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(OUT / "HydroShield-public-study-v5.json"))
    monkeypatch.setenv("HYDROSHIELD_SHARED_REVIEW_SUMMARY", str(STUDY / "summary.json"))
    monkeypatch.setenv("HYDROSHIELD_QDRANT_PATH", str(tmp_path / "isolated"))
    monkeypatch.delenv("HYDROSHIELD_API_TOKEN", raising=False)
    monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    return request.getfixturevalue("intake_url")


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
def test_shared_charts(shared_server, intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with (STUDY / "metrics.csv").open() as f:
        rows = list(csv.DictReader(f))
    with sync.sync_playwright() as p:
        chrome = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", p.chromium.executable_path)
        if not Path(chrome).is_file():
            pytest.skip("Local Chromium needed")
        browser = p.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(shared_server + "/#agent-contract")
            sync.expect(page.locator("#agent-contract-interface")).to_contain_text("Matches shared study")
            page.goto(shared_server + "/#capacity")
            sync.expect(page.locator("#capacity-workload")).to_contain_text("205 review times")
            sync.expect(page.locator("#capacity-cost")).to_contain_text("9 fewer timely warnings")
            page.locator("#capacity-context > summary").click()
            page.locator("#capacity-signals summary").click()
            sync.expect(page.locator("#capacity-screen")).to_contain_text("0 of 48")
            sync.expect(page.locator("#capacity-hydro")).to_contain_text("14 jumps, 75 false")
            for width in (1420, 768, 390, 320):
                page.set_viewport_size({"width": width, "height": 980})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            for site in ("hackberry_2025", "empire_2025", "hackberry_2026"):
                page.select_option("#capacity-site", site)
                assert page.is_visible("#capacity-gap") == site.endswith("2026")
                for mode in ("monthly", "native"):
                    page.select_option("#capacity-mode", mode)
                    assert page.is_visible("#capacity-single") == (mode == "native")
                    for delay in ("0", "15", "30", "60", "120"):
                        page.select_option("#capacity-delay", delay)
                        assert page.is_visible("#capacity-signals") == (
                            (site, mode, delay) == ("hackberry_2025", "monthly", "0"))
                        cards = page.locator("#capacity-cards [data-method]").evaluate_all(
                            """nodes=>nodes.map(n=>[n.closest('article').dataset.window,
                            n.dataset.method, n.querySelector('strong').textContent, n.querySelector('p').textContent])"""
                        )
                        assert len(cards) == 6
                        for window, key, hit, details in cards:
                            r, = [r for r in rows if (r["cohort"], r["policy"], r["delay_min"],
                                                    r["horizon_min"], r["method"]) == (site, mode, delay, window, key)]
                            assert hit == r["useful"] + " timely"
                            for metric in ("reviews", "false", "unknown", "late"):
                                assert r[metric] + " " + metric in details
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.locator('#capacity [data-nav="timing"]').click()
            sync.expect(page.locator("#timing h1")).to_be_focused()
            page.select_option("#timing-site", "1")
            page.get_by_role("button", name="30 min delay", exact=True).click()
            page.get_by_text("Method, more results and source", exact=True).click()
            page.locator("#timing-cap").focus()
            page.keyboard.press("Enter")
            sync.expect(page.locator("#capacity h1")).to_be_focused()
            sync.expect(page.locator("#capacity-site")).to_have_value("empire_2025")
            sync.expect(page.locator("#capacity-delay")).to_have_value("30")
            assert not errors
        finally:
            browser.close()
