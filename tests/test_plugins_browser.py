"""Exercise the bundled catalog against the local intake application."""

import json
import os
from pathlib import Path

import httpx
import pytest

from backend.plugin_routes import PluginHub
from test_intake_demo_browser import intake_url as intake_url
from test_plugin_connections import Provider

sync = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def dashboard(intake_url):
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path)
        if not Path(chromium).is_file():
            pytest.skip("Local Chromium required")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        errors = []
        outbound = []
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 870})
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: errors.append(str(error)))

            def local_only(route):
                if route.request.url.startswith(intake_url + "/"):
                    route.continue_()
                else:
                    outbound.append(route.request.url)
                    route.abort()

            page.route("http**://**/*", local_only)
            page.goto(intake_url + "/#plugins", wait_until="networkidle")
            yield page
            assert not errors and not outbound
        finally:
            browser.close()


def test_plugins_navigation_filters_sort_and_languages(dashboard):
    page = dashboard
    nav = page.locator(".navigation")
    sync.expect(nav.locator(".nav-primary")).to_have_count(4)
    sync.expect(nav.get_by_role("button", name="Plugins")).to_have_attribute("aria-current", "page")
    nav.get_by_role("button", name="Human controls").click()
    sync.expect(page.locator("#plugins")).to_be_hidden()
    nav.get_by_role("button", name="Plugins").press("Enter")
    sync.expect(page.locator("#plugins h1")).to_be_focused()
    sync.expect(nav.locator(".nav-pages:visible")).to_have_count(0)
    page.locator("#plugin-sort").select_option("recent")
    sync.expect(page.locator("#plugin-order")).to_have_text("By release date")
    page.locator("#plugin-topics [data-topic=flood]").click()
    sync.expect(page.locator(".plugin-card")).to_have_count(2)
    page.locator("#plugin-query").fill("NASA")
    sync.expect(page.locator("#plugin-empty")).to_be_visible()
    page.locator("#plugin-clear").click()
    sync.expect(page.locator("#plugin-query")).to_be_focused()
    sync.expect(page.locator(".plugin-card")).to_have_count(6)
    for name, title in [("pt-BR", "Plugins"), ("th", "ปลั๊กอิน"), ("en", "Plugins")]:
        page.locator("#language").select_option(name)
        sync.expect(page.locator("html")).to_have_attribute("lang", name)
        sync.expect(page.locator("#plugins h1")).to_have_text(title)
        for width in (1440, 1024, 851, 768, 640, 390, 320):
            page.set_viewport_size({"width": width, "height": 880})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
    page.locator("#plugin-query").fill("nasa")
    sync.expect(page.locator(".plugin-card")).to_have_count(1)
    page.locator(".plugin-card").click()
    sync.expect(page.get_by_role("dialog")).to_contain_text("https://cmr.earthdata.nasa.gov/mcp/v1")
    assert page.locator("#plugin-detail a").first.get_attribute("href").endswith("io.github.nasa%2Fearthdata-mcp")
    page.keyboard.press("Escape")
    sync.expect(page.locator(".plugin-card")).to_be_focused()


def test_api_preview_is_read_only_and_handles_retry(dashboard, intake_url):
    page = dashboard
    requests = []
    page.on("request", lambda r: requests.append((r.method, r.url)))
    page.get_by_role("button", name="Intake turbidity").click()
    dialog = page.get_by_role("dialog")
    sync.expect(dialog).to_contain_text("36 NTU → Missing · Evidence hold")
    sync.expect(dialog).to_contain_text("34 NTU → 38 NTU · Review required")
    sync.expect(dialog).not_to_contain_text("18 NTU")
    assert ("GET", intake_url + "/demo/intake/state") in requests
    page.locator("#plugin-close").click()
    url = intake_url + "/agents/api/duty/FLOOD-01"
    page.route(url, lambda r: r.fulfill(status=503))
    page.get_by_role("button", name="River levels").click()
    sync.expect(dialog).to_contain_text("Preview unavailable")
    reading = {"measure": "River level", "at": "2026-12-07T02:20:00Z", "value": 2.62, "quality": "VALID", "unit": "m"}
    page.route(url, lambda r: r.fulfill(json={"case_id": "FLOOD-01", "view": {"readings": [reading]}}))
    dialog.get_by_role("button", name="Retry", exact=True).click()
    sync.expect(dialog).to_contain_text("2.62 m")
    page.keyboard.press("Escape")
    page.route(intake_url + "/agents/api/state", lambda r: r.fulfill(json={
        "satellite": {"status": "RESEARCH_ONLY", "scenes": ["SAT-01"]}, "other": "PRIVATE_FIELD",
    }))
    page.get_by_role("button", name="Satellite scenes").click()
    sync.expect(dialog).to_contain_text("SAT-01")
    sync.expect(dialog).not_to_contain_text("PRIVATE_FIELD")
    assert all(method == "GET" for method, _ in requests)
    dialog.get_by_text("Open satellite research").click()
    sync.expect(page.locator("#evidence h1")).to_be_focused()
    sync.expect(dialog).to_have_count(0)


def test_copy_returns_exact_setup_and_mcp_endpoint(dashboard):
    page = dashboard
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
        value: {writeText: async value => {window.copied = value}}
    })""")
    page.locator("#plugin-setup").click()
    page.get_by_text("Copy configuration", exact=True).click()
    sync.expect(page.locator("#plugin-feedback")).to_have_text("Copied to clipboard")
    assert page.evaluate("window.copied") == page.locator("#plugin-dialog pre").inner_text()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Earthdata").click()
    page.get_by_text("Copy MCP URL", exact=True).click()
    sync.expect(page.locator("#plugin-feedback")).to_have_text("Copied to clipboard")
    assert page.evaluate("window.copied") == "https://cmr.earthdata.nasa.gov/mcp/v1"


def test_configuration_and_clipboard_fallback(dashboard):
    page = dashboard
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
    page.locator("#plugin-setup").click()
    config = json.loads(page.locator("#plugin-dialog pre").inner_text())
    assert config["mcpServers"]["hydroshield"]["env"] == {"HYDROSHIELD_MCP_ROLE": "analyst"}
    page.get_by_text("Copy configuration", exact=True).click()
    sync.expect(page.locator("#plugin-feedback")).to_contain_text("manually")
    page.keyboard.press("Escape")
    page.locator("#plugin-setup").focus()
    page.keyboard.press("Enter")
    sync.expect(page.locator("#plugin-feedback")).to_be_empty()


def test_signed_in_plugin_controls_and_recovery(dashboard, monkeypatch):
    page = dashboard
    provider = Provider()
    monkeypatch.setattr(PluginHub, "client", lambda self: httpx.AsyncClient(transport=httpx.MockTransport(provider)))
    cards = page.locator("#plugin-list")
    sync.expect(cards.locator(".plugin-state.online")).to_have_count(0)
    sync.expect(cards.get_by_text("Disconnected", exact=True)).to_have_count(3)
    nasa = cards.locator("[data-connection=earthdata]")
    nasa.get_by_text("Connect", exact=True).click()
    page.locator('[data-account="demo-analyst"]').click()
    sync.expect(page.locator("#plugin-hint")).to_contain_text("Case data stays local")
    assert not provider.calls
    provider.failure = ("initialize", lambda: httpx.Response(429))
    nasa.locator(".plugin-main").click()
    sync.expect(nasa).to_contain_text("Provider limit reached")
    provider.failure = None
    for key, expected in [("earthdata", "27 collections"), ("discharge", "1.5 m³/s"), ("samples", "2 results")]:
        card = cards.locator(f"[data-connection={key}]")
        card.get_by_text("Connect", exact=True).click()
        sync.expect(card.locator(".plugin-state")).to_have_text("Connected")
        card.get_by_text("Test", exact=True).click()
        sync.expect(card).to_contain_text("Test passed")
        sync.expect(card).to_contain_text(expected)
        sync.expect(card).not_to_contain_text("untrusted")
    page.reload(wait_until="networkidle")
    sync.expect(cards.get_by_text("Test passed", exact=True)).to_have_count(3)
    page.locator("#plugin-query").fill("NASA")
    page.locator("#plugin-info-earthdata").click()
    modal = page.get_by_role("dialog")
    sync.expect(modal).to_contain_text("27 collections")
    modal.get_by_text("Disconnect", exact=True).click()
    sync.expect(modal.get_by_text("Connect", exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    sync.expect(nasa.locator(".plugin-result")).to_be_hidden()
    sync.expect(nasa.locator(".plugin-state")).to_have_text("Disconnected")
    sync.expect(nasa.locator(".online")).to_have_count(0)
    page.locator("#plugin-query").fill("")
    for lang in ("pt-BR", "th", "en"):
        page.locator("#language").select_option(lang)
        page.set_viewport_size({"width": 320, "height": 720})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if lang != "en":
            sync.expect(cards.get_by_text("Disconnect", exact=True)).to_have_count(0)
    cards.locator("[data-connection=samples] .plugin-remove").click()
    sync.expect(cards.locator("[data-connection=samples] .plugin-main")).to_have_text("Connect")
    page.locator("#role-button").click()
    page.locator("#role-sign-out").click()
    sync.expect(cards.get_by_text("Connect", exact=True)).to_have_count(3)
    sync.expect(cards.locator(".plugin-result:visible")).to_have_count(0)
    assert provider.calls.count(("earthdata", "DELETE")) == 1


def test_reopen_after_five_minutes_remembers_only_selected_plugins(dashboard, monkeypatch, intake_url):
    page = dashboard
    clock = [1000.0]
    provider = Provider()
    monkeypatch.setattr("backend.plugin_routes.monotonic", lambda: clock[0])
    monkeypatch.setattr(PluginHub, "client", lambda self: httpx.AsyncClient(transport=httpx.MockTransport(provider)))
    page.locator("#role-button").click()
    page.locator('[data-account="demo-analyst"]').click()
    cards = page.locator("#plugin-list")
    sync.expect(page.locator("#plugin-hint")).to_contain_text("5 idle minutes")
    for name in ("earthdata", "discharge", "samples"):
        card = cards.locator(f"[data-connection={name}]")
        card.locator(".plugin-main").click()
        sync.expect(card.locator(".plugin-state")).to_have_text("Connected")
    page.reload(wait_until="networkidle")
    sync.expect(cards.locator(".online")).to_have_count(3)
    assert len([m for _, m in provider.calls if m == "initialize"]) == 3
    provider.calls.clear()
    clock[0] += 300
    page.goto("about:blank")
    page.goto(intake_url + "/#system", wait_until="networkidle")
    assert sorted(name for name, method in provider.calls if method == "initialize") == ["discharge", "earthdata", "samples"]
    assert not any(method == "tools/call" for _, method in provider.calls)
    page.get_by_role("button", name="Plugins", exact=True).first.click()
    sync.expect(cards.locator(".online")).to_have_count(3)
    cards.locator("[data-connection=samples] .plugin-remove").click()
    sync.expect(cards.locator("[data-connection=samples] .plugin-state")).to_have_text("Disconnected")

    provider.calls.clear()
    clock[0] += 301
    provider.failure = ("initialize", lambda: httpx.Response(429))
    page.reload(wait_until="networkidle")
    sync.expect(cards.get_by_text("Provider limit reached. Try later.", exact=True)).to_have_count(2)
    assert sorted(name for name, method in provider.calls if method == "initialize") == ["discharge", "earthdata"]
    cards.locator("[data-connection=earthdata] .plugin-remove").click()
    sync.expect(cards.locator("[data-connection=earthdata] .plugin-state")).to_have_text("Disconnected")
    provider.calls.clear()
    provider.failure = None
    page.reload(wait_until="networkidle")
    # A failed reconnect pauses the automatic ones for a minute, so a reload reaches no provider.
    sync.expect(cards.get_by_text("Reconnect paused for a minute after a failed try.", exact=True)).to_have_count(1)
    assert not provider.calls
    cards.locator("[data-connection=discharge] .plugin-main").click()  # A click still connects.
    sync.expect(cards.locator(".online")).to_have_count(1)
    assert [name for name, method in provider.calls if method == "initialize"] == ["discharge"]
    assert not page.evaluate("Object.keys(localStorage).some(k => k.includes('mcp'))")


def test_waking_tab_renews_before_reconnecting(dashboard, monkeypatch, intake_url):
    page = dashboard
    clock = [1000.0]
    provider = Provider()
    monkeypatch.setattr("backend.plugin_routes.monotonic", lambda: clock[0])
    monkeypatch.setattr(PluginHub, "client", lambda self: httpx.AsyncClient(transport=httpx.MockTransport(provider)))
    page.locator("#role-button").click()
    page.locator('[data-account="demo-analyst"]').click()
    sync.expect(page.locator("#plugin-hint")).to_contain_text("5 idle minutes")
    card = page.locator("#plugin-list [data-connection=earthdata]")
    card.locator(".plugin-main").click()
    sync.expect(card.locator(".plugin-state")).to_have_text("Connected")
    provider.calls.clear()
    clock[0] += 610
    page.context.clear_cookies(name="hydroshield_access")
    # Simulate the expired access cookie reaching the API before the slow renewal response.
    waiting = []
    page.route(intake_url + "/demo/session/renew", lambda route: waiting.append(route))
    with page.expect_response(lambda r: r.url.endswith("/demo/plugins") and r.status == 401):
        page.evaluate("""() => {
            const now = Date.now();
            Date.now = () => now + 610000;
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
    assert len(waiting) == 1 and not provider.calls
    with page.expect_response(lambda r: r.url.endswith("/earthdata/reconnect") and r.status == 200):
        waiting[0].continue_()
    sync.expect(card.locator(".plugin-state")).to_have_text("Connected")
    assert provider.calls.count(("earthdata", "initialize")) == 1
