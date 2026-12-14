from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest

from hydroshield.executive_benchmark import observation_from_satellite_receipts
from hydroshield.pipelines import prepare_satellite_context
from hydroshield.pipelines.imerg_pixels import FINAL_IMAGE_SERVICE


@pytest.mark.parametrize("wrong_sample_time", [False, True])
def test_native_imerg_coverage_requires_binding_every_sample(
    tmp_path: Path, monkeypatch, wrong_sample_time: bool,
) -> None:
    raw = tmp_path / "raw"
    receipts = tmp_path / "receipts"
    raw.mkdir()
    receipts.mkdir()
    window = {"start": "2023-09-09T00:00:00Z", "end": "2023-09-09T01:00:00Z"}
    config = {
        "gpm_imerg": {"expected_intervals": 2, "short_name": "GPM_3IMERGHH",
                      "version": "07", "image_service": FINAL_IMAGE_SERVICE,
                      "metadata_window_utc": window},
        "aoi": {"bbox_wgs84": [-49.09, -26.95, -49.04, -26.90]},
    }
    manifest = {
        "configuration": config,
        "sources": {"gpm_imerg": {"granules": [
            {"granule_id": "cmr-a", "time_start": window["start"], "time_end": "2023-09-09T00:29:59.999Z"},
            {"granule_id": "cmr-b", "time_start": "2023-09-09T00:30:00Z", "time_end": "2023-09-09T00:59:59.999Z"},
        ]}},
        "artifacts": [],
    }
    catalog = [
        {"objectid": 11, "name": "raster-a", "variable": "precipitation", "stdtime": 1694217600000},
        {"objectid": 12, "name": "raster-b", "variable": "precipitation", "stdtime": 1694219400000},
    ]

    def fake_request(method, url, *, params):
        assert method == "GET"
        if url == f"{FINAL_IMAGE_SERVICE}/query":
            assert params["time"] == "1694217600000,1694221199999"
            return {"features": [{"attributes": row} for row in reversed(catalog)]}
        assert url == f"{FINAL_IMAGE_SERVICE}/getSamples"
        assert json.loads(params["mosaicRule"])["lockRasterIds"] == [11, 12]
        assert params["interpolation"] == "RSP_NearestNeighbor"
        point = json.loads(params["geometry"])
        assert (point["x"], point["y"]) == (-49.05, -26.95)
        samples = [
            {"rasterId": row["objectid"], "attributes": row.copy(), "value": value,
             "resolution": 0.1, "location": point}
            for row, value in zip(catalog, ["0", "3"], strict=True)
        ]
        if wrong_sample_time:
            samples[-1]["attributes"]["stdtime"] -= 1800000
        return {"samples": samples}

    monkeypatch.setattr(prepare_satellite_context, "_request_json", fake_request)
    legacy = "REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY"
    receipt = {
        "aoi_id": "test-aoi",
        "claim_ceiling": "Public research evidence only.",
        "schema_version": "1.0",
        "receipt_type": "public_satellite_cleaning_and_equation_trace",
        "status": legacy,
        "decision": {},
        "equation_trace": [{}],
        "cleaning": {"sentinel_1": {"source_item": "s1"}, "sentinel_2": {"source_item": "s2"},
                     "gpm_imerg": {"accumulation_result": None}},
    }
    prepare_satellite_context.add_imerg_pixels(tmp_path, manifest, receipt)
    gpm = receipt["cleaning"]["gpm_imerg"]
    if wrong_sample_time:
        assert receipt["status"] == legacy
        assert gpm["pixel_access"] == "IMAGE_SERVICE_EVIDENCE_INVALID"
        assert gpm["accumulation_result"] is None
        assert not manifest["artifacts"]
        return

    assert receipt["status"] == "REAL_SENTINEL_AND_GPM_PIXELS_PROCESSED"
    assert gpm["accumulation_result"]["accumulation_mm"] == 1.5
    assert gpm["accumulation_result"]["valid_intervals"] == 2
    assert gpm["accumulation_result"]["cell_bounds_wgs84"] == [-49.1, -27.0, -49.0, -26.9]

    manifest_path = receipts / "satellite_source_manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    receipt["manifest_sha256"] = sha256(manifest_path.read_bytes()).hexdigest()
    receipt_path = receipts / "satellite_cleaning_receipt.json"
    receipt_path.write_text(json.dumps(receipt))
    observation = observation_from_satellite_receipts(receipt_path, manifest_path)
    assert observation.passing_event_layer_observations == 3
    assert not observation.missing_layers
    assert observation.independent_review_required

    evidence_path = raw / "gpm_imerg_native_cell_samples.json"
    captured = json.loads(evidence_path.read_bytes())
    captured["summary"]["accumulation_mm"] = 999.0
    replay_input = tmp_path / "recorded.json"
    replay_input.write_text(json.dumps(captured))
    replay_root = tmp_path / "replay"
    (replay_root / "raw").mkdir(parents=True)
    replay_manifest = {
        **manifest,
        "sources": {"gpm_imerg": {"granules": manifest["sources"]["gpm_imerg"]["granules"]}},
        "artifacts": [],
    }
    replay_receipt = json.loads(receipt_path.read_bytes())

    def refuse_network(*_args, **_kwargs):
        raise AssertionError("Validating recorded IMERG samples should use the saved responses")

    monkeypatch.setattr(prepare_satellite_context, "_request_json", refuse_network)
    prepare_satellite_context.add_imerg_pixels(
        replay_root, replay_manifest, replay_receipt, imerg_evidence=replay_input,
    )
    replay = replay_receipt["cleaning"]["gpm_imerg"]
    assert replay["pixel_input_mode"] == "recorded_responses"
    assert replay["accumulation_result"]["accumulation_mm"] == 1.5

    evidence_path.write_text("{}")
    with pytest.raises(ValueError, match="does not match the source manifest"):
        observation_from_satellite_receipts(receipt_path, manifest_path)
