from datetime import date

import numpy as np
import pytest

from hydroshield.evaluation.blumenau_event_alignment import (
    landsat_qa_mask, local_day_bounds, municipal_stage, scene_summary,
)


def test_local_flood_day_bounds_and_satellite_membership():
    start, end = local_day_bounds(date(2023, 10, 12), "America/Sao_Paulo")
    assert start.isoformat() == "2023-10-12T03:00:00+00:00"
    assert end.isoformat() == "2023-10-13T03:00:00+00:00"
    scenes = {"features": [
        {"id": "pre", "properties": {"datetime": "2023-10-12T02:59:59Z"}},
        {"id": "first", "properties": {"datetime": "2023-10-12T03:00:00Z"}},
        {"id": "next", "properties": {"datetime": "2023-10-13T03:00:00Z"}},
    ]}
    report = scene_summary(scenes, start, end)
    assert report["records_on_local_flood_day"] == 1
    assert [item["on_local_flood_day"] for item in report["items"]] == [False, True, False]


def test_municipal_stage_preserves_the_decimal_comma_and_ignores_the_footer():
    pytest.importorskip("lxml")
    register = """<table><tr><th>Ano</th><th>Data</th><th>Cota</th></tr>
    <tr><td>2023</td><td>12/10</td><td>10,76</td></tr>
    <tr><td>Total</td><td>Total</td><td>1</td></tr></table>"""
    assert municipal_stage(register, date(2023, 10, 12)) == 10.76
    with pytest.raises(ValueError, match="one finite registered stage"):
        municipal_stage(register, date(2023, 10, 13))


def test_landsat_quality_flags_exclude_fill_and_cloud_without_using_water_as_qa():
    vals = np.array([0, 1 << 7, 1 << 1, 1 << 3, 1 << 4, 1 << 5, np.nan])
    assert landsat_qa_mask(vals).tolist() == [True, True, False, False, False, False, False]
    with pytest.raises(ValueError, match="unsigned integer"):
        landsat_qa_mask(np.array([0.25]))
