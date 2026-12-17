"""The header marks all data as made up, and a page with other data says so."""

import re
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "frontend/demo"
STYLES = (DEMO / "styles.css").read_text(encoding="utf-8")
PAGE = (DEMO / "index.html").read_text(encoding="utf-8")
OWN_LABEL = {  # Pages whose data differs from the rest, so that the header's label is not enough.
    "indicators": "simulated pilot</span><strong id=\"card-time\">", "evidence": "Public research", "system": "The cases are synthetic."}


def test_the_header_says_once_for_every_page_that_the_data_is_made_up():
    header = PAGE[:PAGE.index('<div class="workspace">')]
    assert header.count("DEMO DATA") == 1 and "The cases and readings are synthetic." in header
    assert "LOCAL DEMO" not in PAGE  # The public site shows the same header.
    assert "display: none" not in STYLES[STYLES.index(".masthead .environment {"):].split("}")[0]  # Phones show it too.
    assert "Synthetic case" in (DEMO / "intake-rehearsal.html").read_text(encoding="utf-8")  # That page has its own header.


@pytest.mark.parametrize(("section", "label"), OWN_LABEL.items())
def test_a_page_with_other_data_names_it(section, label):
    start = PAGE.index(f'<section class="view" id="{section}"')
    assert label in PAGE[start:PAGE.find('<section class="view"', start + 1)]


def test_each_evidence_page_says_what_kind_of_data_it_shows():
    frame = (DEMO / "case-frame.js").read_text(encoding="utf-8")
    kinds = dict(re.findall(r"^    (\w+): \{kind: '(\w+)'", frame, re.MULTILINE))
    assert kinds == {"turbidity": "REAL", "timing": "REAL", "capacity": "REAL", "evidence": "REAL", "flood": "SYNTHETIC", "water": "SYNTHETIC",
                     "cyber": "SYNTHETIC", "pilot": "SIMULATED"}
    acts = {page for page in kinds if re.search(rf"^    {page}: .*(case: '|own: true)", frame, re.MULTILINE)}
    assert acts == {"flood", "water", "cyber"} and frame.count("No decision here") == 2  # Research and simulated results decide nothing.


def test_the_limits_are_written_once_and_shown_on_two_pages():
    frame = (DEMO / "case-frame.js").read_text(encoding="utf-8")
    assert frame.count("signed pilot, revenue or measured climate benefit yet.") == 1 and "signed pilot, revenue" not in PAGE
    shown = [PAGE.rfind('<section class="view" id="', 0, match.start()) for match in re.finditer("limits-line", PAGE)]
    assert [PAGE[start:].split('id="')[1].split('"')[0] for start in shown] == ["indicators", "pilot"]


def test_overview_has_one_row_of_six_cards_and_no_typed_figures():
    row = PAGE[PAGE.index('<div class="metrics overview-cards"'):PAGE.index('aria-labelledby="intake-overview-title"')]
    assert row.count('<article class="stat">') == row.count('class="pill') == row.count('<details class="info">') == 6
    assert not re.search(r"<strong[^>]*>[^<]", row) and row.count("simulated pilot") == 2  # The page script fills each value.
    assert not re.search("langchain", row, re.IGNORECASE)  # The engine is LangGraph. The script adds the details.


def test_the_team_block_names_files_tests_and_tools_that_exist():
    from backend.agents.tool_agents import READS

    block = PAGE[PAGE.index('id="team-adds"'):PAGE.index('id="overview-research"')]
    root, named = DEMO.parents[1], re.findall(r"<code>([^<]+)</code>", block)
    tests = "".join(path.read_text(encoding="utf-8") for path in (root / "tests").glob("test_*.py"))
    assert block.count("<li>") == block.count(">Built<") == 6 and block.count("planned") == 1 and "<details open" not in block
    assert all((root / name).is_file() for name in named if name.endswith(".py"))
    assert all(f"def {name}(" in tests for name in named if name.startswith("test_"))
    reads = {work.__name__ for group in READS.values() for work in group}
    assert reads == {name for name in named if name.startswith(("get_", "search_"))} and len(reads) == 6


def test_the_flood_drawing_is_not_called_a_labelled_image():
    flood = PAGE + (DEMO / "flood-review.js").read_text(encoding="utf-8")
    assert not re.search("hand-labell?ed", flood, re.IGNORECASE)
