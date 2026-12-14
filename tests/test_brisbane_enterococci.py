import json

import pytest

from hydroshield.evaluation.brisbane_enterococci import audit


def test_audit_does_not_treat_quality_codes_or_qualifiers_as_exact_counts(tmp_path):
    source = tmp_path / "council.json"
    values = ["0", "2,100", "< 1", ">100,000", "NA", "NT"]
    source.write_text(json.dumps([
        {"index": str(i), "site_no": 7, "site_name": "Colmslie",
         "date": f"2026-11-{i:02d}", "value": value}
        for i, value in enumerate(values, 1)
    ]))
    receipt = audit(source)
    assert receipt["summary"]["result_types"] == {">": 1, "<": 1, "exact": 2, "NT": 1, "NA": 1}
    assert receipt["latest_day"]["latest_reported_result_date"] is None
    assert receipt["sites"][0]["latest_reported_result_date"] == "2026-11-04"
    assert receipt["status_30_minute"] == receipt["status_2_hour"] == "unavailable_date_only"


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"value": "2,10"}, "unsupported Council result"),
        ({"date": "2026-11-01T08:00"}, "date"),
        ({"date": "2026-11-01"}, "duplicate Council"),
        ({"site_name": "Different site name"}, "conflicting names"),
    ],
)
def test_audit_rejects_ambiguous_input(tmp_path, override, error):
    source = tmp_path / "council.json"
    first = {"index": "1", "site_no": 7, "site_name": "Colmslie",
             "date": "2026-11-01", "value": "13"}
    second = {**first, "index": "2", "date": "2026-11-02", **override}
    source.write_text(json.dumps([first, second]))
    with pytest.raises(ValueError, match=error):
        audit(source)
