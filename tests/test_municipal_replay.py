"""Scenario, replay and optical boundary regression tests. No cloud credentials."""

import asyncio
import hashlib
import json
import shutil

import pytest

from scripts import optical_continuation as optical
from scripts import replay_city as city
from tests.test_river_monitor import native


def test_first_warning_per_crossing_and_overlap():
    series = dict(enumerate([10] * 9 + [12, 13, 14, 15, 10]))
    rows = list(city.windows(series, len(series)))
    report = city.score(series, rows, [(12, 12, 12)] * len(rows), 12)
    assert report["observed"] == report["reachable"] == 1
    assert report["eligible"] == report["positive"] == 3
    rust = report["methods"]["rust"]
    assert (rust["true_windows"], rust["warned"], rust["lead_min"]) == (3, 1, 15)
    last = report["methods"]["previous"]
    assert (
        last["missed"] == 1 and last["precision"] is None and last["lead_min"] is None
    )


def test_exclude_gaps_and_withhold_unknown_lead():
    readings = {k: 5 for k in range(21) if k != 10}
    rows = list(city.windows(readings, 21))
    assert [r[0] for r in rows] == [6, 17]
    report = city.score(readings, rows, [(1, 1, 15), (1, 2, 3)], 15)
    assert report["methods"]["rust"]["false_windows"] == 1
    assert report["methods"]["rust"]["recall"] is None
    with pytest.raises(ValueError):
        city.score(readings, rows, [(1, 2, 3)], 10)


def test_future_never_passed_to_native():
    if not shutil.which("rustc"):
        pytest.skip("Install Rust to run the native replay")
    history = [1000, 1020, 1040, 1060, 1080, 1100, 1120]
    first, second = city.forecasts([(6, history, [1] * 3), (6, history, [3500] * 3)])
    assert first == second and first[2] > 1120


@native
def test_energy_accounting_matches_public_tables_and_native_demo():
    report = asyncio.run(city.energy())
    assert report["seoul"] == 0.1238
    assert report["sydney_change_pct"] == -3.89
    assert report["annual"]["Hunter"][-1] is None
    assert report["demo"] == {"reference": 0.4, "peak": 0.5}


def test_published_results_include_stronger_baseline():
    report = json.loads(city.OUTPUT.read_text().split(" = ", 1)[1].rstrip(";\n"))
    assert city.render(report) == city.OUTPUT.read_text()
    assert (
        report["valid"] <= report["slots"] and report["complete"] <= report["possible"]
    )
    demo, alt = report["demo"], report["sensitivity"]
    assert demo["observed"] == demo["reachable"] == 3
    assert alt["observed"] == alt["reachable"] == 10
    rust, linear = (demo["methods"][k] for k in ("rust", "linear"))
    assert rust["false_windows"] == 29 > linear["false_windows"] == 15
    assert rust["lead_min"] == 10 < linear["lead_min"] == 15


@native
def test_rebuild_pinned_local_archive():
    if not city.ARCHIVE.is_dir() or not shutil.which("rustc"):
        pytest.skip("Optional local municipal archive and Rust required")
    assert city.render(city.evaluate()) == city.OUTPUT.read_text()


def test_optical_package_refuses_modified_manifest_or_holdout(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="Input changed"):
        optical.training_set(b"{}")
    rows = [
        {
            "event": "India" if i < 65 else "Pakistan",
            "id": str(i),
            "split": "train",
            "included": True,
            "files": {},
        }
        for i in range(85)
    ]
    for split in ("train", "validation", "test"):
        rows[-1]["split"] = split
        doc = json.dumps({"pairs": rows}).encode()
        monkeypatch.setattr(optical, "MANIFEST", hashlib.sha256(doc).hexdigest())
        if split == "train":
            assert len(optical.training_set(doc)) == 85
        else:
            with pytest.raises(ValueError, match="Unexpected training set"):
                optical.training_set(doc)


def test_notebook_is_clean_of_holdout_data_and_outputs():
    source = city.ROOT / "docs/notebooks/hydroshield_optical_continuation.ipynb"
    if not source.exists():
        pytest.skip("Private Colab notebook is excluded from public releases")
    notebook = json.loads(source.read_text())
    code = "\n".join(
        "".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"
    )
    assert all(not c.get("outputs") for c in notebook["cells"])
    assert optical.ADAPTER in code and "files.download" in code
    assert all(
        word not in code
        for word in ("USA_", "Paraguay_", "drive.mount", "push_to_hub", "USGS-")
    )


def test_spectral_calibration_never_accepts_masked_or_test_labels():
    import numpy as np
    from scripts.water_fusion import choose, examples, fit, inputs, response, stats

    with pytest.raises(ValueError, match="Wrong split"):
        next(examples([{"included": True, "split": "test"}], None, None, "train"))
    with pytest.raises(ValueError, match="Unusable"):
        choose(np.array([0.0, 1.0]), np.array([0, 255]), [0.0])
    bands = np.array([[[1, 1]], [[8, 2]], [[1, 1]], [[2, 8]], [[1, 10]]])
    x = inputs(bands, np.array([[3.0, -2.0]]))[0]
    assert x[0, 6] > 0 > x[1, 6]
    for n in (7, 8):
        head = fit(np.tile(x, (8, 1)), np.tile([1, 0], 8), n)
        loaded = json.loads(json.dumps(head))
        assert list(response(x, loaded) > loaded["cut"]) == [True, False]
        loaded["features"].reverse()
        with pytest.raises(ValueError, match="feature order"):
            response(x, loaded)
    assert stats({"tp": 8, "fp": 2, "fn": 6})["iou"] == 0.5


def test_optical_table_compares_the_same_validation_pixels():
    from scripts import optical_history
    from scripts.water_fusion import stats

    text = optical_history.OUTPUT.read_text()
    report = json.loads(text.split(" = ", 1)[1].rstrip(";\n"))
    assert report["event"] == "Paraguay" and report["chips"] == 65
    assert len(report["methods"]) == 7
    for row in report["methods"].values():
        assert row["tp"] + row["fn"] == 1349113
        assert row == stats(row)
    m = report["methods"]
    assert m["mndwi"]["recall"] > m["tuned_mndwi"]["recall"] > m["fusion"]["recall"]
    assert (
        m["tuned_mndwi"]["iou"]
        > m["fusion"]["iou"]
        > m["spectral"]["iou"]
        > m["lora"]["iou"]
    )
    assert m["lora"]["iou"] > m["unfrozen"]["iou"] > m["frozen"]["iou"]
