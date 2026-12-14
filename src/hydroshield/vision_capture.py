"""Capture provenance carried by a signed vision release."""

from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from hydroshield.vision_metrics import Sha256

Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^\S+$")]


class VisionCapture(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: Identifier
    basin_id: Identifier
    jurisdiction: Identifier
    station_id: Identifier
    camera_id: Identifier
    observed_at_utc: AwareDatetime
    source_revision: str = Field(min_length=1, max_length=256, pattern=r"^\S+$")
    frame_sha256: Sha256
    frame_bytes: int = Field(gt=0, strict=True)


class VisionCaptureIndex(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    frames: dict[str, VisionCapture] = Field(min_length=1)

    @model_validator(mode="after")
    def check_paths_and_ids(self):
        record_ids = set()
        for name, capture in self.frames.items():
            path = PurePosixPath(name)
            if (
                not path.parts or path.is_absolute() or path.as_posix() != name
                or ".." in path.parts or "\\" in name or ":" in name or "\x00" in name
            ):
                raise ValueError("capture paths must be canonical paths relative to the data root")
            if capture.record_id in record_ids:
                raise ValueError("capture record IDs must be unique")
            record_ids.add(capture.record_id)
        return self

    def get(self, name: Path) -> VisionCapture | None:
        return self.frames.get(name.as_posix())
