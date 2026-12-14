import os
from pathlib import Path

import pytest

from test_intake_demo_browser import intake_url


@pytest.mark.parametrize("intake_url", ["signed_vision"], indirect=True)
def test_camera_views_refresh_and_discard_evidence_from_older_checks(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path,
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            readiness_url = f"{intake_url}/edge/v1/vision/readiness"
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            assert page.goto(f"{intake_url}/#settings").status == 200
            page.wait_for_load_state("networkidle")
            assert readiness_url not in requests

            navigation = page.get_by_role("navigation", name="Workspace", exact=True)
            indicators = navigation.get_by_role("button", name="Indicators", exact=True)
            settings = navigation.get_by_role("button", name="Technical settings", exact=True)
            flood = navigation.get_by_role("button", name="Flood review", exact=True)
            overview = page.locator("#summary-model-status")
            release_metrics = page.locator("#flood-release-metrics")
            score = page.locator("#flood-model-score")
            with page.expect_response(lambda response: response.url == readiness_url):
                indicators.press("Enter")
            sync.expect(page.get_by_role("heading", name="Municipal review queue")).to_be_focused()
            sync.expect(overview).to_have_text("Rehearsal ready")
            sync.expect(score).to_contain_text("84.0%")

            page.evaluate("""
                () => {
                  const fetchCurrent = window.fetch;
                  window.fetch = async (url, options) => {
                    if (url !== '/edge/v1/vision/metrics' || window.releaseOlderMetrics) {
                      return fetchCurrent(url, options);
                    }
                    const response = await fetchCurrent(url, options);
                    const data = await response.json();
                    return new Promise(resolve => {
                      window.releaseOlderMetrics = () => resolve({ok: true, json: async () => data});
                      document.getElementById('flood-model-refresh').dataset.testMetricsDeferred = 'true';
                    });
                  };
                }
            """)
            flood.press("Enter")
            sync.expect(page.get_by_role("heading", name="Flood review", exact=True)).to_be_focused()
            sync.expect(page.locator("#flood-model-refresh")).to_have_attribute(
                "data-test-metrics-deferred", "true",
            )
            sync.expect(release_metrics).to_be_hidden()
            sync.expect(score).to_have_text("Unavailable")

            page.route(readiness_url, lambda route: route.fulfill(json={
                "service_status": "NOT_READY",
                "analysis_enabled": False,
                "release_id": None,
                "model_configured": False,
                "blockers": ["RELEASE_BUNDLE_MISSING"],
            }))
            settings.press("Enter")
            with page.expect_response(lambda response: response.url == readiness_url):
                indicators.press("Enter")
            sync.expect(overview).to_have_text("On hold")
            sync.expect(page.locator("#summary-model-detail")).to_have_text("Release bundle pending")
            page.evaluate("""async () => {
                window.releaseOlderMetrics();
                await new Promise(requestAnimationFrame);
            }""")
            sync.expect(release_metrics).to_be_hidden()
            sync.expect(score).to_have_text("Unavailable")

            page.unroute(readiness_url)
            with page.expect_response(lambda response: response.url == readiness_url):
                page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
            sync.expect(overview).to_have_text("Rehearsal ready")
            sync.expect(score).to_contain_text("84.0%")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally:
            browser.close()


@pytest.mark.parametrize("intake_url", ["signed_vision"], indirect=True)
def test_visible_camera_views_poll_and_separate_restart_warnings_from_hold(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path,
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.clock.install()
            readiness_url = f"{intake_url}/edge/v1/vision/readiness"
            readiness_checks = []
            status = "ready"

            def serve_readiness(route):
                readiness_checks.append(status)
                if status == "hold":
                    route.fulfill(json={
                        "service_status": "NOT_READY",
                        "analysis_enabled": False,
                        "release_id": None,
                        "model_configured": False,
                        "blockers": ["RELEASE_BUNDLE_MISSING"],
                    })
                    return
                response = route.fetch()
                payload = response.json()
                if status == "restart warning":
                    payload["restart_blockers"] = ["ARTIFACT_MISSING:vision_model"]
                route.fulfill(response=response, json=payload)

            page.route(readiness_url, serve_readiness)
            assert page.goto(f"{intake_url}/#indicators").status == 200
            overview = page.locator("#summary-model-status")
            detail = page.locator("#summary-model-detail")
            sync.expect(overview).to_have_text("Rehearsal ready")
            sync.expect(page.locator("#flood-model-score")).to_contain_text("84.0%")
            sync.expect(page.locator("#summary-model-refresh")).to_be_enabled()

            status = "hold"
            page.clock.fast_forward(55_000)
            assert readiness_checks == ["ready"]
            with page.expect_response(readiness_url, timeout=5000):
                page.clock.fast_forward(10_000)
            sync.expect(overview).to_have_text("On hold")
            sync.expect(detail).to_have_text("Release bundle pending")
            sync.expect(page.locator("#flood-release-metrics")).to_be_hidden()

            navigation = page.get_by_role("navigation", name="Workspace", exact=True)
            navigation.get_by_role("button", name="Technical settings", exact=True).press("Enter")
            sync.expect(page.get_by_role("heading", name="Technical settings")).to_be_focused()
            page.clock.fast_forward(125_000)
            assert readiness_checks == ["ready", "hold"]

            status = "restart warning"
            with page.expect_response(readiness_url, timeout=5000):
                page.evaluate("location.hash = 'flood'")
            sync.expect(overview).to_have_attribute("data-status", "ready")
            sync.expect(overview).to_have_text("Rehearsal ready")
            sync.expect(detail).to_contain_text("Model file missing for restart")
            sync.expect(page.locator("#flood-service-status")).to_have_text("Synthetic rehearsal ready")
            sync.expect(page.locator("#flood-api-status")).to_contain_text(
                "Restore the signed model file before restarting.",
            )
            sync.expect(page.locator("#flood-model-refresh")).to_be_enabled()

            status = "hold"
            with page.expect_response(readiness_url, timeout=5000):
                page.clock.fast_forward(65_000)
            sync.expect(page.locator("#flood-service-status")).to_have_text("Model service on hold")
            assert readiness_checks == ["ready", "hold", "restart warning", "hold"]
        finally:
            browser.close()
