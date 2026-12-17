"""Vercel adds the matched route to each query. The hosted services must not see it."""

import re
from pathlib import Path

import pytest

API = Path(__file__).parents[1] / "deploy/vercel/api"


@pytest.mark.parametrize("name", ["agents.py", "index.py"])
def test_the_added_route_is_removed_and_the_rest_stays(name):
    code = (API / name).read_text(encoding="utf-8")
    pattern = re.search(r'ROUTE = re\.compile\(rb?"([^"]+)"\)', code).group(1)
    for sent, seen in (("path=api/events", ""), ("level=ERROR&path=api/events", "level=ERROR"), ("path=x&level=ERROR", "level=ERROR"),
                       ("block=log", "block=log")):
        assert re.sub(pattern, "", sent).strip("&") == seen
    assert "ROUTE.sub" in code
