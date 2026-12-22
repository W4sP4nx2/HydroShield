"""The hosted pages are plain files that a browser may keep. Nothing about a person or a case may be in them."""

import json
import re
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.intake_demo import COOKIE, create_app

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import static_pages  # noqa: E402

CONFIG = json.loads((ROOT / "deploy/vercel/vercel.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def public(tmp_path_factory):
    if not (static_pages.DEMO / static_pages.PAGE).is_file():
        pytest.skip("Build the one-file page first")
    folder = tmp_path_factory.mktemp("bundle") / "public"
    static_pages.build(folder)
    return folder


def test_each_file_name_follows_its_content_and_every_link_works(public):
    for path in (public / "assets").iterdir():
        assert path.name.split(".")[-2] == sha256(path.read_bytes()).hexdigest()[:16]
    for page in ("index.html", "intake-rehearsal.html"):
        links = re.findall(r"/assets/[\w.-]+", (public / page).read_text(encoding="utf-8"))
        assert len(links) > 5 and all((public / link[1:]).is_file() for link in links)


def test_the_page_holds_no_code_and_its_policy_blocks_inline_code(public):
    page = (public / "index.html").read_text(encoding="utf-8")
    assert "script-src 'self';" in page and "script-src 'unsafe-inline'" not in page
    assert [body for _, body in static_pages.BLOCK.findall(page) if body][0].startswith("{") and len(page) < 155_000
    assert sum(bool(body) for _, body in static_pages.BLOCK.findall(page)) == 1  # Only the list of late parts.


def test_large_research_data_waits_until_its_page_opens(public):
    page = (public / "index.html").read_text(encoding="utf-8")
    now = re.findall(r'<script defer src="/assets/([\w-]+)\.', page)
    plan = json.loads(re.search(r'id="late-parts">(.*?)</script>', page)[1])
    assert set(plan) == {"evidence", "turbidity", "timing", "capacity"}
    assert not {"ts-data", "earth-texture", "timing-data", "capacity-data"} & set(now)
    order = [address.split("/")[-1].split(".")[0] for address in plan["turbidity"]]
    assert order[::2] == ["ts-data", "timing-data", "capacity-data"]  # Data comes before the code that reads it.


def test_only_hashed_files_are_kept_and_no_answer_is(tmp_path):
    kept = [rule["source"] for rule in CONFIG["headers"] if any(item["key"] == "Cache-Control" for item in rule["headers"])]
    assert kept == ["/assets/(.*)"]
    with TestClient(create_app(tmp_path / "state.sqlite3"), base_url="https://127.0.0.1") as client:
        for address in ("/demo/intake/state", "/demo/roles", "/health"):
            assert client.get(address).headers["cache-control"] == "no-store", address


def test_the_hosted_intake_page_keeps_its_policy():
    from backend.intake_demo import DEMO_CSP

    for source in ("/intake-rehearsal", "/intake-rehearsal.html"):
        rule = next(rule for rule in CONFIG["headers"] if rule["source"] == source)
        assert rule["headers"] == [{"key": "Content-Security-Policy", "value": DEMO_CSP}]


def test_the_first_state_request_starts_one_session_and_keeps_it(tmp_path):
    with TestClient(create_app(tmp_path / "state.sqlite3"), base_url="https://127.0.0.1") as client:
        first = client.get("/demo/intake/state")
        cookie = first.headers["set-cookie"].lower()
        assert cookie.startswith(COOKIE) and all(word in cookie for word in ("httponly", "secure", "samesite=strict"))
        assert "set-cookie" not in client.get("/demo/intake/state").headers
        assert TestClient(client.app, base_url="https://127.0.0.1").get("/demo/account").status_code == 401
