"""Test the standalone review with no network and count rendered map classes."""
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "outputs"

# Both checks require locally rendered imagery, excluded from the source distribution.
# A partial or broken local replay still fails the original assertions.
pytestmark = pytest.mark.skipif(
    not (ROOT / "Local-review").exists(),
    reason="Requires local offline review imagery. See docs/LOCAL_REPLAY.md",
)


def test_masks_and_pending_review():
    sync = pytest.importorskip("playwright.sync_api")
    report = json.loads((ROOT / "Sentinel-test/scores.json").read_text())
    with sync.sync_playwright() as pw:
        binary = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", pw.chromium.executable_path)
        if not Path(binary).is_file():
            pytest.skip("Local Chromium needed")
        browser = pw.chromium.launch(executable_path=binary, headless=True)
        page = browser.new_page(offline=True)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.set_default_timeout(6000)
        try:
            page.goto((ROOT / "Local-review/open.html").as_uri())
            sync.expect(page.locator("#review")).to_contain_text("3.1 NTU")
            page.locator("summary").click()
            assert page.inner_text("#excerpt") == page.inner_text("#proposal")
            capture = os.environ.get("HYDROSHIELD_VIEW_QA_DIR")
            if capture:
                page.screenshot(path=str(Path(capture) / "pending.png"), full_page=True)
            for width in (1280, 390, 320):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.get_by_text("Satellite comparison", exact=True).click()
            sync.expect(page.locator("#water h1")).to_be_focused()
            assert page.locator("#tile option").count() == 10
            for index, row in enumerate(r for r in report["chips"] if r["status"] == "SCORED"):
                page.select_option("#tile", str(index))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                for mode, field in (("all", "true_positive"), ("miss", "false_negative"), ("extra", "false_positive")):
                    page.select_option("#view", mode)
                    counts = page.locator("canvas").evaluate_all("""(nodes) => nodes.map(c=>{
                        const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                        let sum=0;
                        for(let i=0;i<d.length;i+=4) if(d[i]===6||d[i]===188) sum++;
                        return sum;
                    })""")
                    m = row["metrics"]["MNDWI"]
                    assert counts[0] == m["true_positive"] + m["false_negative"]
                    for idx, method in enumerate(("MNDWI", "OmniWaterMask_v2_network"), 1):
                        metric = row["metrics"][method]
                        assert counts[idx] == metric[field] + (metric["false_positive"] if mode == "all" else 0)
            page.select_option("#index", "2")
            sync.expect(page.locator("#panels h2").nth(1)).to_have_text("NDWI")
            page.set_viewport_size({"width": 1320, "height": 950})
            page.select_option("#index", "0")
            page.select_option("#tile", "4")
            page.select_option("#view", "miss")
            if capture:
                page.screenshot(path=str(Path(capture) / "masks.png"), full_page=True)
            page.get_by_text("Human review", exact=True).click()
            sync.expect(page.locator("#review h1")).to_be_focused()
            assert not errors
        finally:
            browser.close()


def test_public_handoff_is_pending_and_self_contained():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as pw:
        binary = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", pw.chromium.executable_path)
        if not Path(binary).is_file():
            pytest.skip("Local Chromium needed")
        browser = pw.chromium.launch(executable_path=binary, headless=True)
        page = browser.new_page(offline=True)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto((ROOT / "Local-review/public/review.html").as_uri())
            sync.expect(page.locator("blockquote")).to_contain_text("check the original sensor times")
            assert page.locator("img").count() >= 4
            assert page.locator("img").evaluate_all("imgs=>imgs.every(i=>i.complete && i.naturalWidth>0)")
            assert page.locator("form").evaluate("form=>!form.checkValidity()")
            assert page.locator("#choice").input_value() == ""
            for width in (1440, 768, 390, 320):
                page.set_viewport_size({"width": width, "height": 980})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not errors
        finally:
            browser.close()
