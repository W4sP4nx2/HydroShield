"""Verify real local performance route rendering and stale/failed evaluation states."""

import json
import os
from pathlib import Path

import pytest

from hydroshield.evaluation import replay_worker, replay_report
from test_intake_demo_browser import intake_url as intake_url
from test_replay_worker import example_report

sync = pytest.importorskip("playwright.sync_api")


def test_system_shows_only_a_matching_local_replay_evaluation(intake_url, monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSHIELD_REPLAY_ENGINE", "auto")
    report = example_report(monkeypatch)
    monkeypatch.setattr(replay_worker, "available", lambda: True)
    monkeypatch.setattr(replay_worker, "pinned_version", lambda: "1.97.1")
    path = tmp_path / "evaluation.json"
    monkeypatch.setattr(replay_report, "LATEST", path)
    path.write_text(json.dumps(report))
    with sync.sync_playwright() as pw:
        chrome = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", pw.chromium.executable_path)
        if not Path(chrome).is_file():
            pytest.skip("Chromium is needed")
        browser = pw.chromium.launch(executable_path=chrome, headless=True)
        try:
            page = browser.new_page()
            page.set_default_timeout(6500)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(intake_url + "/#system", wait_until="networkidle")
            panel = page.locator("#replay-panel")
            sync.expect(panel).to_contain_text("All replay checks passed")
            sync.expect(panel).to_contain_text("Rust 1.97.1")
            sync.expect(panel.get_by_text("Exact match", exact=True)).to_have_count(3)
            panel.locator("summary").click()
            sync.expect(panel).to_contain_text("p95")
            for lang in ("pt-BR", "th", "en"):
                page.locator("#language").select_option(lang)
                for width in (1360, 852, 801, 640, 390, 320):
                    page.set_viewport_size({"width": width, "height": 840})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            report["results"]["windows"]["digests"][0] = "0" * 64
            path.write_text(json.dumps(report))
            page.locator("#system-refresh").click()
            sync.expect(panel).to_contain_text("Review the failed checks")
            sync.expect(panel).to_contain_text("Mismatch")
            sync.expect(panel).to_contain_text("Python fallback")
            path.write_text("{}")
            page.locator("#system-refresh").click()
            sync.expect(panel).to_contain_text("No matching evaluation")
            sync.expect(panel.locator("#replay-evaluation")).to_be_hidden()
            assert not errors
        finally:
            browser.close()
