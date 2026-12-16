"""Follow docs/WALKTHROUGH.md from start to finish on a private copy. Run only this with: pytest -m walkthrough"""

import re
import runpy
from pathlib import Path

import pytest

pytest.importorskip("flask")
pytest.importorskip("langgraph")
from backend.agents.contracts import AGENTS  # noqa: E402
from backend.agents.scopes import scope_of  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = runpy.run_path(str(ROOT / "scripts/walkthrough_test.py"))


def test_every_numbered_section_has_a_step():
    written = re.findall(r"^## (\d+\. .+)$", (ROOT / "docs/WALKTHROUGH.md").read_text(encoding="utf-8"), re.MULTILINE)
    steps = SCRIPT["Walk"](type("Copy", (), {"url": "http://127.0.0.1"})()).steps()
    assert list(dict.fromkeys(section for section, _, _ in steps)) == ["Start", *written]


def test_every_agent_has_its_own_job_and_limits():
    scopes = [scope_of(agent) for agent in AGENTS]
    assert len({item["purpose"] for item in scopes}) == len(scopes) and all(item["never"] for item in scopes)
    assert [item["id"] for item in scopes if item["uses_ai"]] == ["triage", "challenger"]


@pytest.mark.walkthrough
def test_walkthrough():
    if not all((ROOT / name).is_file() for name in (*SCRIPT["NEEDS"], "configs/satellite_model.pin.json")):
        pytest.skip("Build the demo first: bash scripts/run_demo.sh")
    rows = SCRIPT["run"](show=lambda line: None)
    assert [row for row in rows if row["state"] == "FAIL"] == [] and len(rows) == 21
