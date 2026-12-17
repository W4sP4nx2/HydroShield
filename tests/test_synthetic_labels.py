"""The header marks all data as made up, and a page with other data says so."""

import re
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "frontend/demo"
STYLES = (DEMO / "styles.css").read_text(encoding="utf-8")
PAGE = (DEMO / "index.html").read_text(encoding="utf-8")
OWN_LABEL = {  # Pages whose data differs from the rest, so that the header's label is not enough.
    "indicators": "simulated pilot</span><strong id=\"headline-time\">", "evidence": "Public research", "system": "The cases are synthetic."}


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


def test_the_flood_drawing_is_not_called_a_labelled_image():
    flood = PAGE + (DEMO / "flood-review.js").read_text(encoding="utf-8")
    assert not re.search("hand-labell?ed", flood, re.IGNORECASE)
