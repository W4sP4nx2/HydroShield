"""Earth Engine is optional, traceable and cached, and a failure never hides behind a live label."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("flask")
from backend.agents import earth_engine  # noqa: E402
from backend.agents.earth_engine import CONFIG, EarthEngine, EarthEngineError, explain, project_id  # noqa: E402
from backend.agents.satellite import SAVED_COPY, SatelliteModel  # noqa: E402
from tests.test_satellite_agent import client, package  # noqa: E402, F401

IMAGE = "20190522T165901_20190522T170852_T15SUD"


class Chain:
    """Stand in for Earth Engine objects: every method returns the object and is recorded."""

    def __init__(self, log):
        self.log = log

    def __getattr__(self, name):
        return lambda *values: (self.log.append((name, values)), self)[1]


class FakeEarth:
    def __init__(self, ids=(IMAGE,), clear=1.0, error=None):
        self.log, self.grids, self.ids, self.clear, self.error = [], [], list(ids), clear, error
        self.Geometry = SimpleNamespace(Rectangle=lambda *values: values)
        self.data = SimpleNamespace(setDeadline=lambda _: None, setMaxRetries=lambda _: None, computePixels=self.pixels)

    def Initialize(self, project):
        self.log.append(("Initialize", project))
        if self.error:
            raise self.error

    def ImageCollection(self, name):
        self.log.append(("ImageCollection", name))
        return Chain(self.log)

    def Dictionary(self, _):
        return SimpleNamespace(getInfo=lambda: {
            "ids": self.ids, "times": [1558544942000] * len(self.ids), "clouds": [3.14159] * len(self.ids)})

    def pixels(self, request):
        self.grids.append(request["grid"])
        data = np.zeros((512, 512), dtype=[(name, "f4") for name in ("B4", "B3", "B2", "B11", "cs_cdf")])
        data["B4"], data["B3"], data["B2"], data["B11"] = 100, 500, 100, 200
        data["B4"][:256], data["cs_cdf"][: int(512 * self.clear)] = 3000, 0.9
        return data


def source(folder, fake, **options):
    return EarthEngine(folder / "cache", "test-project-1", client=fake, **options)


def test_off_by_default(package):  # noqa: F811
    assert project_id() is None
    body = client(package).post("/api/satellite", json={"scene_id": "SAT-01"}).get_json()
    assert body["provenance"] == {"source": SAVED_COPY} and body["source_notice"] == ""


def test_project_can_come_from_the_ignored_local_file(tmp_path, monkeypatch):
    monkeypatch.delenv("HYDROSHIELD_EARTH_ENGINE_PROJECT")
    (tmp_path / "earth_engine.pin.json").write_text('{"project": "my-project-1"}')
    assert project_id(tmp_path / "earth_engine.json") == "my-project-1"


def test_live_scene_is_traceable_and_still_on_hold(package):  # noqa: F811
    fake = FakeEarth(clear=0.75)
    model = SatelliteModel(package, package / "config.json", source(package, fake))
    result, evidence = model.analyze("SAT-01"), model.evidence("SAT-01")
    record = result["provenance"]
    assert record["collection"] == "COPERNICUS/S2_HARMONIZED" and record["clear_share"] == 0.75
    assert record["images"] == [{"id": f"COPERNICUS/S2_HARMONIZED/{IMAGE}",
                                 "taken_at_utc": "2019-05-22T17:09:02+00:00", "tile_cloud_percent": 3.14}]
    assert result["model_water"] == pytest.approx(256 / 384) and result["index_water"] == 1
    assert evidence["state"] == "HELD" and "Level-1C" in evidence["facts"]["S1"] and "75.0%" in evidence["facts"]["S1"]
    assert evidence["evidence_sha256"] != model.config["scenes"]["SAT-01"]
    assert "test-project-1" not in json.dumps([result, evidence])


def test_grid_matches_the_saved_scene():
    place = json.loads(CONFIG.read_text())["scenes"]["SAT-02"]
    fake = FakeEarth()
    source(CONFIG.parent / "unused", fake)._request("SAT-02")
    grid = fake.grids[0]["affineTransform"]
    assert (grid["translateX"], grid["translateY"]) == (place["west"], place["north"])
    assert grid["scaleY"] == -grid["scaleX"] and fake.grids[0]["dimensions"] == {"width": 512, "height": 512}
    assert ("filterDate", ("2019-05-22", "2019-05-23")) in fake.log


def test_repeated_views_use_the_disk_cache(tmp_path):
    fake = FakeEarth()
    first, second = source(tmp_path, fake).fetch("SAT-01"), source(tmp_path, fake).fetch("SAT-01")
    assert len(fake.grids) == 1 and not first["cached"] and second["cached"]
    assert first["provenance"] == second["provenance"] and (first["rgb"] == second["rgb"]).all()
    source(tmp_path, fake, collection="COPERNICUS/S2_SR_HARMONIZED").fetch("SAT-01")
    assert len(fake.grids) == 2  # Surface reflectance is a separate result.
    for path in (tmp_path / "cache").iterdir():
        path.write_bytes(b"PK\x03\x04 damaged")
    assert not source(tmp_path, fake).fetch("SAT-01")["cached"]


def test_failure_falls_back_to_the_saved_copy_and_says_so(package):  # noqa: F811
    fake = FakeEarth(error=RuntimeError("Project secret-project-9 is not registered to use Earth Engine"))
    model = SatelliteModel(package, package / "config.json", source(package, fake))
    result, evidence = model.analyze("SAT-01"), model.evidence("SAT-01")
    assert result["provenance"] == {"source": SAVED_COPY} and "not registered" in result["source_notice"]
    assert evidence["evidence_sha256"] == model.config["scenes"]["SAT-01"]
    assert "secret-project" not in json.dumps([result, evidence]) and "saved copy" in evidence["facts"]["S1"]
    assert len([name for name, _ in fake.log if name == "Initialize"]) == 1  # No repeated failing calls.


@pytest.mark.parametrize("fake,words", [
    (FakeEarth(ids=()), "no Sentinel-2 image"), (FakeEarth(clear=0.2), "more than half")])
def test_missing_or_cloudy_images_are_refused(tmp_path, fake, words):
    with pytest.raises(EarthEngineError, match=words):
        source(tmp_path, fake).fetch("SAT-01")


def test_bad_project_collection_and_scene_are_refused(tmp_path):
    with pytest.raises(EarthEngineError, match="not valid"):
        EarthEngine(tmp_path, "Not A Project", client=FakeEarth()).fetch("SAT-01")
    with pytest.raises(ValueError):
        source(tmp_path, FakeEarth(), collection="OTHER/COLLECTION")
    with pytest.raises(EarthEngineError, match="No Earth Engine place"):
        source(tmp_path, FakeEarth()).fetch("SAT-99")


@pytest.mark.parametrize("text,words", [
    ("Please authorize access to your Earth Engine account", "sign in"), ("Earth Engine API has not been used in project 1", "not enabled"),
    ("Caller does not have required permission", "may not use"), ("Too Many Requests", "quota"), ("odd", "did not return")])
def test_errors_are_plain(text, words):
    assert words in explain(RuntimeError(text))


def test_setup_asks_for_read_only_access():
    script = (CONFIG.parents[1] / "scripts/earth_engine.sh").read_text()
    assert "--scopes=https://www.googleapis.com/auth/earthengine.readonly" in script
    assert "/auth/drive" not in script and "cloud-platform" not in script
    assert earth_engine.MINIMUM_CLEAR == 0.5
