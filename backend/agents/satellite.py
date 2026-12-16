"""Serve the trained SegFormer-B0 + LoRA water model. It is research evidence and never decides a case."""

from __future__ import annotations

import base64
import json
import os
import re
import struct
import zlib
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import perf_counter

import numpy as np

from .cache import BoundedCache
from .earth_engine import EarthEngine, EarthEngineError

CONFIG = Path(__file__).resolve().parents[2] / "configs/satellite_model.json"
SCENE_DATE = "22 May 2019"
SAVED_COPY = "Saved copy from Sen1Floods11"
WATER = np.array([64, 196, 255], dtype="uint8")


class ModelUnavailable(RuntimeError):
    """A reason that is safe to show: no local paths."""


def _png(pixels: np.ndarray) -> str:
    """Encode an RGB array as a data address, without an image library."""
    height, width, _ = pixels.shape
    raw = b"".join(b"\0" + row.tobytes() for row in pixels)
    chunk = lambda kind, data: (  # noqa: E731
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)))
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(data).decode()


def _share(mask: np.ndarray, valid: np.ndarray) -> float:
    return float(mask[valid].mean())


def _overlap(first: np.ndarray, second: np.ndarray, valid: np.ndarray) -> float:
    union = ((first | second) & valid).sum()
    return float((first & second & valid).sum() / union) if union else 1.0


class SatelliteModel:
    """Load one pinned model from Hugging Face or the local folder, and check its SHA-256."""

    def __init__(self, folder: Path | None = None, config: Path = CONFIG, earth: EarthEngine | None = None) -> None:
        self.config = json.loads(config.read_text(encoding="utf-8"))
        # The pin names a personal account, so it lives in a local file that Git ignores.
        pin = config.with_name(f"{config.stem}.pin.json")
        if pin.is_file():
            self.config["hugging_face"] = json.loads(pin.read_text(encoding="utf-8"))
        default = Path(os.getenv("HYDROSHIELD_DATA_DIR") or Path.home() / "Desktop/HydroShield-data")
        self.folder = folder or Path(
            os.getenv("HYDROSHIELD_SATELLITE_MODEL_DIR") or default / "models/segformer-b0-sen1-optical-onnx-v1")
        self.earth = earth or EarthEngine(Path(os.getenv("HYDROSHIELD_AGENT_STATE", "tmp/agents")) / "earth-engine")
        self.source: str | None = None
        self._session = None
        self._results = BoundedCache(items=8, max_bytes=16_000_000, seconds=3600)
        self._lock = Lock()

    def scenes(self) -> list[str]:
        return [name for name in self.config["scenes"] if (self.folder / "scenes" / f"{name}.npz").is_file()]

    def _read(self, path: Path, expected: str) -> bytes:
        try:
            data = path.read_bytes()
        except OSError:
            raise ModelUnavailable("The satellite model files are not on this server.") from None
        if sha256(data).hexdigest() != expected:
            raise ModelUnavailable("A satellite model file failed its SHA-256 check.")
        return data

    def _from_hub(self) -> bytes | None:
        hub = self.config["hugging_face"]
        if not hub["repo_id"]:
            return None
        if not re.fullmatch(r"[0-9a-f]{40}", hub["revision"] or ""):
            raise ModelUnavailable("The Hugging Face model needs an exact revision.")
        try:
            from huggingface_hub import hf_hub_download

            path = hf_hub_download(hub["repo_id"], "model.onnx", revision=hub["revision"], etag_timeout=5)
        except Exception:  # Offline, signed out or not installed: the local copy has the same hash.
            return None
        return self._read(Path(path), self.config["sha256"])

    def _load(self):
        if self._session is None:
            data = self._from_hub()
            source = "Hugging Face"
            if data is None:
                data, source = self._read(self.folder / "model.onnx", self.config["sha256"]), "local folder"
            try:
                import onnxruntime
            except ImportError:
                raise ModelUnavailable("ONNX Runtime is not installed on this server.") from None
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 2
            # Give working memory back after each image. The arena would keep it for the life of the process.
            options.enable_cpu_mem_arena = False
            self._session = onnxruntime.InferenceSession(data, options, providers=["CPUExecutionProvider"])
            self.source = source
        return self._session

    def status(self) -> dict:
        try:
            with self._lock:
                self._load()
            status, reason = self.config["status"], None
        except ModelUnavailable as error:
            status, reason = "UNAVAILABLE", str(error)
        return {"name": self.config["name"], "status": status, "reason": reason, "source": self.source,
                "sha256": self.config["sha256"], "held_out_water_iou": self.config["held_out_water_iou"],
                "index_water_iou": self.config["index_water_iou"], "scenes": self.scenes(),
                "image_source": "Google Earth Engine" if self.earth.enabled else SAVED_COPY}

    def analyze(self, scene_id: str) -> dict:
        """Run the model on one approved example scene and compare it with the water index."""
        if scene_id not in self.config["scenes"]:
            raise ValueError("Unknown scene.")
        live, notice = None, ""
        if self.earth.enabled:
            try:
                live = self.earth.fetch(scene_id)
            except EarthEngineError as error:
                notice = f"{error} This is the saved copy instead."
        version = live["provenance"]["pixel_sha256"] if live else SAVED_COPY
        with self._lock:
            result = self._results.get((scene_id, version))
            if result is None:
                result = self._run(scene_id, live)
                self._results.put((scene_id, version), result, sum(len(image["src"]) for image in result["images"]))
            return {**result, "source_notice": notice}

    def _run(self, scene_id: str, live: dict | None) -> dict:
        path = self.folder / "scenes" / f"{scene_id}.npz"
        self._read(path, self.config["scenes"][scene_id])
        session = self._load()
        with np.load(path, allow_pickle=False) as data:
            scene = {name: data[name] for name in data.files}
        evidence, provenance = self.config["scenes"][scene_id], {"source": SAVED_COPY}
        clear = np.ones(scene["label"].shape, bool)
        if live:
            scene.update({name: live[name] for name in ("rgb", "green", "swir")})
            clear, provenance = live["clear"], live["provenance"]
            evidence = sha256(json.dumps(
                {name: value for name, value in provenance.items() if name != "fetched_at_utc"}, sort_keys=True).encode()).hexdigest()
        rgb = scene["rgb"].astype("float32") / 3000
        started = perf_counter()
        logits = session.run(None, {"rgb": rgb[None]})[0][0]
        elapsed = round((perf_counter() - started) * 1000)
        model, index = logits[1] >= logits[0], scene["green"] > scene["swir"]
        valid, expert = (scene["label"] != 255) & clear, scene["label"] == 1
        base = (np.clip(rgb * 1.6, 0, 1).transpose(1, 2, 0) * 255).astype("uint8")

        def view(mask: np.ndarray | None) -> str:
            pixels = base.copy()
            if mask is not None:
                pixels[mask & valid] = WATER
            return _png(pixels[::2, ::2])

        return {
            "scene_id": scene_id, "title": str(scene["title"]), "observed": SCENE_DATE, "latency_ms": elapsed,
            "model_water": _share(model, valid), "index_water": _share(index, valid),
            "agreement": _overlap(model, index, valid), "evidence_sha256": evidence,
            "provenance": provenance,
            # Expert labels are for the viewer. They are never given to the AI as evidence.
            "reference": {"model_iou": _overlap(model, expert, valid), "index_iou": _overlap(index, expert, valid)},
            "images": [
                {"label": "Satellite image", "src": view(None)},
                {"label": "SegFormer + LoRA", "src": view(model)},
                {"label": "MNDWI water index", "src": view(index)},
                {"label": "Expert label", "src": view(expert)},
            ],
        }

    def evidence(self, scene_id: str) -> dict:
        """Return the same evidence shape as an intake case. A scene always stays on hold."""
        result = self.analyze(scene_id)
        percent = lambda value: f"{100 * value:.1f}%"  # noqa: E731
        facts = {
            "M1": f"The trained SegFormer model marks {percent(result['model_water'])} of the image as water.",
            "M2": f"The MNDWI water index marks {percent(result['index_water'])} of the image as water.",
            "M3": f"The two water maps overlap by {percent(result['agreement'])}.",
            "M4": (f"On an unseen flood the model scored {percent(self.config['held_out_water_iou'])} water overlap "
                   f"and the index scored {percent(self.config['index_water_iou'])}. The model is research only."),
            "C1": "No approved satellite model exists, so this scene stays on hold for an analyst.",
        }
        source = result["provenance"]
        if images := source.get("images"):
            facts["S1"] = (f"Image from {source['source']}, {source['level']}, taken {images[0]['taken_at_utc'][:10]}. "
                           f"{percent(source['clear_share'])} of it is free of cloud.")
        else:
            facts["S1"] = f"{source['source']}, taken {SCENE_DATE}. {result['source_notice']}".strip()
        return {
            "case_id": scene_id, "state": "HELD", "facts": facts, "default_action": "SEND_TO_SATELLITE_ANALYST",
            "allowed_actions": ["SEND_TO_SATELLITE_ANALYST", "REQUEST_MORE_EVIDENCE"],
            "evidence_sha256": result["evidence_sha256"], "data_class": "PUBLIC_RESEARCH",
        }
