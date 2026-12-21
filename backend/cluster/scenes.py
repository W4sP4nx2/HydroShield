"""Agent-side access to pinned, precomputed research scenes. No model loads in web requests."""
from hashlib import sha256

from backend.agents.satellite import ModelUnavailable, SatelliteModel, SAVED_COPY
from .db import transaction


def revision(config, name):
    return sha256((config["sha256"] + config["scenes"][name]).encode()).hexdigest()


class SavedScenes(SatelliteModel):
    def __init__(self):
        super().__init__()
        self.source = "Verified ML worker"

    def scenes(self):
        with transaction() as db:
            rows = db.execute("SELECT scene,revision FROM hs_scenes").fetchall()
        ready = {row["scene"]: row["revision"] for row in rows}
        return [name for name in self.config["scenes"] if revision(self.config, name) == ready.get(name)]

    def status(self):
        scenes = self.scenes()
        return dict(name=self.config["name"], status=self.config["status"] if scenes else "UNAVAILABLE",
                    reason=None if scenes else "Waiting for the model worker.", source="Worker",
                    sha256=self.config["sha256"], held_out_water_iou=self.config["held_out_water_iou"],
                    index_water_iou=self.config["index_water_iou"], scenes=scenes, image_source=SAVED_COPY)

    def analyze(self, scene_id):
        if scene_id not in self.config["scenes"]:
            raise ValueError("Unknown scene.")
        with transaction() as db:
            row = db.execute("SELECT body FROM hs_scenes WHERE scene=%s AND revision=%s",
                             (scene_id, revision(self.config, scene_id))).fetchone()
        if not row or row["body"]["evidence_sha256"] != self.config["scenes"][scene_id]:
            raise ModelUnavailable("Waiting for a verified worker result.")
        return row["body"]
