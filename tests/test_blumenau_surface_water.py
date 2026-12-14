from copy import deepcopy
import json

import pytest

from hydroshield.evaluation.blumenau_surface_water import audit


@pytest.fixture
def source_snapshot():
    return {
        "data_coleta": "2026-10-05T15:00:00Z",
        "data_referencia": "10/2026",
        "geojson": {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [689173.957945, 7009016.94864]},
                "properties": {
                    "Pontos": "Ponto 1", "data": 1791212400000, "Local": "Public river station",
                    "OD_mg_l": 7.22, "DBO5_mg_l": None, "pH": 7.7, "IQA___LABB": 66,
                },
            }],
        },
    }


@pytest.fixture
def context(tmp_path):
    pytest.importorskip("rasterio")
    path = tmp_path / "satellite.json"
    path.write_text(json.dumps({
        "bounds_wgs84": [-50, -28, -48, -26],
        "observation_window_utc": ["2023-09-01T00:00:00Z", "2023-09-30T23:59:59Z"],
        "case_id": "test-context",
    }))
    return path


def test_projected_point_can_overlap_spatially_without_being_contemporaneous(
    source_snapshot, context, tmp_path
):
    source = tmp_path / "snapshot.json"
    source.write_text(json.dumps(source_snapshot))
    result = audit(source, context)
    assert result["sites"][0]["coordinates_wgs84"] == pytest.approx([-49.09303, -27.02814])
    assert result["comparison"]["sites_inside_satellite_aoi"] == 1
    assert result["comparison"]["sites_inside_aoi_and_window"] == 0
    assert result["summary"]["DBO5_mg_l"] == {"present": 0, "min": None, "max": None}


@pytest.mark.parametrize("problem", ["repeated", "different_date"])
def test_snapshot_rejects_ambiguous_station_observations(source_snapshot, context, tmp_path, problem):
    records = source_snapshot["geojson"]["features"]
    if problem == "repeated":
        records.append(deepcopy(records[0]))
        error = "duplicate Blumenau station ID"
    else:
        records[0]["properties"]["data"] -= 1000
        error = "timestamp differs"
    source = tmp_path / "snapshot.json"
    source.write_text(json.dumps(source_snapshot))
    with pytest.raises(ValueError, match=error):
        audit(source, context)
