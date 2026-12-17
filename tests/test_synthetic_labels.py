"""Every page section fed by synthetic or drawn data says so on screen."""

import re
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "frontend/demo"
PAGE = (DEMO / "index.html").read_text(encoding="utf-8")
SECTIONS = {
    "indicators": "Synthetic replay", "operations": "Synthetic scenarios", "water": "Synthetic readings",
    "cyber": "Synthetic · read-only", "pilot": "Synthetic comparison", "flood": "Synthetic operator walkthrough",
    "agent-contract": "Synthetic cases, plus satellite research scenes.", "system": "The cases are synthetic.",
    "playground": "Synthetic cases",
}


@pytest.mark.parametrize(("section", "label"), SECTIONS.items())
def test_the_section_names_its_data(section, label):
    start = PAGE.index(f'<section class="view" id="{section}"')
    end = PAGE.find('<section class="view"', start + 1)
    intro = PAGE[start:end]
    assert label in intro
    assert "hidden>" not in intro[intro.index(label) - 60:intro.index(label)]


def test_the_header_the_bell_and_the_rehearsal_say_synthetic():
    assert "DEMO DATA" in PAGE
    assert "LOCAL DEMO" not in PAGE  # The public site shows the same header.
    bell = PAGE[PAGE.index('id="bell-panel"'):]
    assert "Synthetic cases" in bell[:bell.index("</section>")]
    assert "Synthetic case" in (DEMO / "intake-rehearsal.html").read_text(encoding="utf-8")


def test_the_flood_drawing_is_not_called_a_labelled_image():
    flood = PAGE + (DEMO / "flood-review.js").read_text(encoding="utf-8")
    assert not re.search("hand-labell?ed", flood, re.IGNORECASE)
