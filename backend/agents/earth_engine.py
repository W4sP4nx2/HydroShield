"""Fetch one example scene from Google Earth Engine. Off until a Cloud project ID is set. Read only."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic, time
from zipfile import BadZipFile

import numpy as np

from .cache import BoundedCache

CONFIG = Path(__file__).resolve().parents[2] / "configs/earth_engine.json"
# The model learned from top-of-atmosphere images. Surface reflectance is offered for comparison only.
COLLECTIONS = {
    "COPERNICUS/S2_HARMONIZED": "Sentinel-2 Level-1C, top of atmosphere",
    "COPERNICUS/S2_SR_HARMONIZED": "Sentinel-2 Level-2A, surface reflectance",
}
PROJECT = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
BANDS = ("B4", "B3", "B2", "B11")
WAIT_AFTER_FAILURE_S = 300
KEEP_FILES, KEEP_SECONDS = 8, 30 * 86_400
MINIMUM_CLEAR = 0.5  # The training study dropped images with less usable area than this.


class EarthEngineError(RuntimeError):
    """A reason that is safe to show: no project, account or path."""


def project_id(config: Path = CONFIG) -> str | None:
    """Read the project ID from the environment, or from a local file that Git ignores."""
    value = os.getenv("HYDROSHIELD_EARTH_ENGINE_PROJECT")
    pin = config.with_name(f"{config.stem}.pin.json")
    if value is None and pin.is_file():
        value = json.loads(pin.read_text(encoding="utf-8")).get("project")
    return (value or "").strip() or None


def explain(error: Exception) -> str:
    """Turn an Earth Engine error into one plain reason. Google's own text can name the project."""
    text = str(error).lower()
    reasons = (
        (("authorize access", "invalid_grant", "reauth", "credentials"), "Earth Engine needs you to sign in on this computer."),
        (("not registered", "not signed up"), "The Cloud project is not registered for Earth Engine."),
        (("has not been used", "is disabled", "not enabled"), "The Earth Engine API is not enabled on the Cloud project."),
        (("permission", "403"), "The signed-in account may not use Earth Engine on this Cloud project."),
        (("too many requests", "quota", "429"), "The Earth Engine quota is used up for now."),
        (("timed out", "timeout", "deadline"), "Earth Engine took too long to answer."),
    )
    return next((reason for words, reason in reasons if any(word in text for word in words)),
                "Earth Engine did not return the image.")


class EarthEngine:
    """Serve scenes on the exact pixel grid of the saved copies, and keep each one on disk."""

    def __init__(self, cache: Path, project: str | None = None, config: Path = CONFIG, client=None,
                 collection: str | None = None) -> None:
        self.config = json.loads(config.read_text(encoding="utf-8"))
        self.config["collection"] = collection or self.config["collection"]
        if self.config["collection"] not in COLLECTIONS:
            raise ValueError("Choose a listed Sentinel-2 collection.")
        self.project = project or project_id(config)
        self.cache = cache
        self._client, self._ready = client, False
        self._failed: dict[str, tuple[float, str]] = {}
        self._scenes = BoundedCache(items=4, max_bytes=32_000_000, seconds=3600)
        self._lock = Lock()

    @property
    def enabled(self) -> bool:
        return self.project is not None

    def fetch(self, scene_id: str) -> dict:
        """Return the bands, the clear pixels and where they came from."""
        if scene_id not in self.config["scenes"]:
            raise EarthEngineError("No Earth Engine place and date are set for this scene.")
        with self._lock:
            path = self._path(scene_id)
            if (saved := self._scenes.get(path)) is not None:
                return saved
            if (saved := self._load(path)) is not None:
                self._remember(path, saved)
                return saved
            until, reason = self._failed.get(scene_id, (0.0, ""))
            if monotonic() < until:  # Do not spend quota on a request that has just failed.
                raise EarthEngineError(reason)
            try:
                scene = self._request(scene_id)
            except Exception as error:
                reason = str(error) if isinstance(error, EarthEngineError) else explain(error)
                self._failed[scene_id] = (monotonic() + WAIT_AFTER_FAILURE_S, reason)
                raise EarthEngineError(reason) from None
            self._save(path, scene)
            self._remember(path, {**scene, "cached": True})
            return scene

    def _remember(self, path: Path, scene: dict) -> None:
        self._scenes.put(path, scene, sum(scene[name].nbytes for name in ("rgb", "green", "swir", "clear")))

    def _path(self, scene_id: str) -> Path:
        settings = {name: value for name, value in self.config.items() if name != "scenes"}
        key = sha256(json.dumps([settings, self.config["scenes"][scene_id]], sort_keys=True).encode()).hexdigest()[:16]
        return self.cache / f"{scene_id}-{key}.npz"

    def _load(self, path: Path) -> dict | None:
        try:
            if time() - path.stat().st_mtime > KEEP_SECONDS:
                return None
            with np.load(path, allow_pickle=False) as data:
                scene = {name: data[name] for name in ("rgb", "green", "swir", "clear")}
                return {**scene, "provenance": json.loads(str(data["provenance"])), "cached": True}
        except (OSError, EOFError, ValueError, KeyError, BadZipFile):
            return None  # Missing or damaged: ask Earth Engine again.

    def _save(self, path: Path, scene: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
            np.savez_compressed(stream, **{name: scene[name] for name in ("rgb", "green", "swir", "clear")},
                                provenance=np.array(json.dumps(scene["provenance"])))
        os.replace(stream.name, path)
        saved = sorted(self.cache.glob("*.npz"), key=lambda item: item.stat().st_mtime, reverse=True)
        for old in saved[KEEP_FILES:]:
            old.unlink(missing_ok=True)  # A fetched copy. Earth Engine can supply it again.

    def _connect(self):
        if not PROJECT.fullmatch(self.project or ""):
            raise EarthEngineError("The Earth Engine project ID is missing or is not valid.")
        if self._client is None:
            try:
                import ee
            except ImportError:
                raise EarthEngineError("The Earth Engine package is not installed on this server.") from None
            self._client = ee
        if not self._ready:
            self._client.Initialize(project=self.project)
            self._client.data.setDeadline(15_000)
            self._client.data.setMaxRetries(1)
            self._ready = True
        return self._client

    def _request(self, scene_id: str) -> dict:
        ee, settings = self._connect(), self.config
        place, size, step = settings["scenes"][scene_id], settings["pixels"], settings["pixel_degrees"]
        day = date.fromisoformat(place["date"])
        area = ee.Geometry.Rectangle(
            [place["west"], place["north"] - size * step, place["west"] + size * step, place["north"]], "EPSG:4326", False)
        images = (ee.ImageCollection(settings["collection"]).filterBounds(area)
                  .filterDate(day.isoformat(), (day + timedelta(days=1)).isoformat()).sort("system:index"))
        found = ee.Dictionary({
            "ids": images.aggregate_array("system:index"), "times": images.aggregate_array("system:time_start"),
            "clouds": images.aggregate_array("CLOUDY_PIXEL_PERCENTAGE")}).getInfo()
        if not found["ids"]:
            raise EarthEngineError("Earth Engine has no Sentinel-2 image for this place and date.")
        scores = ee.ImageCollection(settings["cloud_collection"])
        picture = images.linkCollection(scores, ["cs_cdf"]).mosaic()
        pixels = ee.data.computePixels({
            "expression": picture.select([*BANDS, "cs_cdf"]).unmask(0).toFloat(), "fileFormat": "NUMPY_NDARRAY",
            "grid": {"dimensions": {"width": size, "height": size}, "crsCode": "EPSG:4326",
                     "affineTransform": {"scaleX": step, "shearX": 0, "translateX": place["west"],
                                         "shearY": 0, "scaleY": -step, "translateY": place["north"]}}})
        if pixels.shape != (size, size):
            raise EarthEngineError("Earth Engine returned an image of the wrong size.")
        band = {name: np.clip(np.nan_to_num(pixels[name]), 0, 65535).round().astype("uint16") for name in BANDS}
        seen = np.logical_or.reduce([band[name] > 0 for name in BANDS])
        clear = seen & (pixels["cs_cdf"] >= settings["clear_threshold"])
        if clear.mean() < MINIMUM_CLEAR:
            raise EarthEngineError("Clouds or missing data cover more than half of this Earth Engine image.")
        scene = {"rgb": np.clip(np.stack([band[name] for name in BANDS[:3]]), 0, 3000), "green": band["B3"],
                 "swir": band["B11"], "clear": clear}
        pixel_hash = sha256(b"".join(scene[name].tobytes() for name in ("rgb", "green", "swir", "clear"))).hexdigest()
        return {**scene, "cached": False, "provenance": {
            "source": "Google Earth Engine", "collection": settings["collection"],
            "level": COLLECTIONS[settings["collection"]],
            "images": [{"id": f"{settings['collection']}/{index}",
                        "taken_at_utc": datetime.fromtimestamp(taken / 1000, UTC).isoformat(timespec="seconds"),
                        "tile_cloud_percent": round(cloud, 2)}
                       for index, taken, cloud in zip(found["ids"], found["times"], found["clouds"], strict=True)],
            "cloud_mask": f"{settings['cloud_collection']} cs_cdf >= {settings['clear_threshold']}",
            "clear_share": round(float(clear.mean()), 4), "pixel_sha256": pixel_hash,
            "fetched_at_utc": datetime.now(UTC).isoformat(timespec="seconds")}}
