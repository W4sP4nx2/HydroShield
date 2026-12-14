"""Build and load a bounded public context receipt for presentation."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


SENTINEL_PRODUCTS = {
    "raw/s1_vv_rtc_gamma0.tif",
    "raw/s1_vh_rtc_gamma0.tif",
    "raw/s2_green_reflectance.tif",
    "raw/s2_nir_reflectance.tif",
    "raw/s2_swir16_reflectance.tif",
    "raw/s2_scl_aligned.tif",
    "processed/s2_ndwi.tif",
    "processed/s2_mndwi.tif",
}


class PublicRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class SentinelLayer(PublicRecord):
    item: str = Field(min_length=1, max_length=160)
    collection: Literal["sentinel-1-rtc", "sentinel-2-l2a"]
    acquired_utc: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T[0-9:.]+Z$")
    valid_pixels: int = Field(gt=0, strict=True)
    input_pixels: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def check_counts(self):
        if self.valid_pixels > self.input_pixels:
            raise ValueError("valid pixels exceed the declared grid")
        return self


class ImergCell(PublicRecord):
    window_utc: tuple[str, str]
    accumulation_mm: float = Field(ge=0)
    native_grid_degrees: Literal[0.1]
    source_doi: Literal["10.5067/GPM/IMERG/3B-HH/07"]
    valid_intervals: int = Field(gt=0, le=48, strict=True)
    expected_intervals: int = Field(gt=0, le=48, strict=True)
    cell_bounds_wgs84: tuple[float, float, float, float]
    sample_point_wgs84: tuple[float, float]

    @model_validator(mode="after")
    def check_intervals(self):
        if self.valid_intervals != self.expected_intervals:
            raise ValueError("native-cell accumulation requires the full interval grid")
        return self


class PublicSatelliteReceipt(PublicRecord):
    schema_version: Literal[1] = 1
    scope: Literal["HISTORICAL_PUBLIC_CONTEXT"] = "HISTORICAL_PUBLIC_CONTEXT"
    case_id: str = Field(pattern=r"^[a-z0-9_]+\.public-satellite-walkthrough$")
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cleaning_receipt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    basin_id: str = Field(pattern=r"^[a-z0-9_]+$")
    jurisdiction: str = Field(pattern=r"^[A-Z-]+$")
    bounds_wgs84: tuple[float, float, float, float]
    observation_window_utc: tuple[str, str]
    sentinel_1: SentinelLayer
    sentinel_2: SentinelLayer
    imerg: ImergCell | None
    next_decision: Literal["REQUEST_INDEPENDENT_REVIEW"]
    human_review: Literal["NOT_REVIEWED"] = "NOT_REVIEWED"
    event_validated: Literal[False] = False
    operator_outcomes_measured: Literal[False] = False
    claim_ceiling: str = Field(min_length=1, max_length=500)
    unresolved_assumptions: tuple[str, str]

    @model_validator(mode="after")
    def check_source_roles(self):
        if (
            self.sentinel_1.collection != "sentinel-1-rtc"
            or self.sentinel_2.collection != "sentinel-2-l2a"
        ):
            raise ValueError(
                "Sentinel source roles do not match the expected collections"
            )
        west, south, east, north = self.bounds_wgs84
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValueError("invalid research extent")
        if self.imerg is not None:
            lon, lat = self.imerg.sample_point_wgs84
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError("invalid native-cell center")
        return self


def build_public_satellite_receipt(run_root: Path) -> PublicSatelliteReceipt:
    """Project the recorded public run into a portable, read-only contract."""
    from .executive_benchmark import (
        observation_from_satellite_receipts,
        run_walkthrough,
    )

    manifest_path = run_root / "receipts" / "satellite_source_manifest.json"
    cleaning_path = run_root / "receipts" / "satellite_cleaning_receipt.json"
    manifest_bytes = manifest_path.read_bytes()
    cleaning_bytes = cleaning_path.read_bytes()
    observation = observation_from_satellite_receipts(cleaning_path, manifest_path)
    manifest = json.loads(manifest_bytes)
    cleaning = json.loads(cleaning_bytes)
    if (
        sha256(manifest_bytes).hexdigest() != observation.evidence_manifest_sha256
        or cleaning["manifest_sha256"] != observation.evidence_manifest_sha256
        or cleaning_path.read_bytes() != cleaning_bytes
    ):
        raise ValueError("the manifest changed while preparing the public receipt")
    artifacts = manifest["artifacts"]
    if not SENTINEL_PRODUCTS.issubset(artifact["path"] for artifact in artifacts):
        raise ValueError("the manifest is missing a required Sentinel product")
    for artifact in artifacts:
        path = (run_root / artifact["path"]).resolve()
        if not path.is_relative_to(run_root.resolve()):
            raise ValueError("artifact escapes the satellite run root")
        content = path.read_bytes()
        if (
            len(content) != artifact["bytes"]
            or sha256(content).hexdigest() != artifact["sha256"]
        ):
            raise ValueError(f"satellite artifact failed integrity check: {path.name}")

    recorded = cleaning["cleaning"]
    sources = manifest["sources"]
    for key in ("sentinel_1", "sentinel_2"):
        if recorded[key]["source_item"] != sources[key]["item_id"]:
            raise ValueError("the cleaning receipt and catalogue item disagree")
    radar = recorded["sentinel_1"]["vv_summary"]
    optical = recorded["sentinel_2"]
    rainfall = recorded["gpm_imerg"].get("accumulation_result")
    imerg = None
    if rainfall is not None:
        imerg = ImergCell(
            window_utc=(rainfall["window_utc"]["start"], rainfall["window_utc"]["end"]),
            accumulation_mm=round(rainfall["accumulation_mm"], 3),
            native_grid_degrees=rainfall["native_grid_degrees"],
            source_doi=rainfall["source_doi"],
            valid_intervals=rainfall["valid_intervals"],
            expected_intervals=rainfall["expected_intervals"],
            cell_bounds_wgs84=tuple(rainfall["cell_bounds_wgs84"]),
            sample_point_wgs84=tuple(rainfall["sample_point_wgs84"]),
        )
    decision = run_walkthrough(observation)["runs"][0]["result"]["recorded_action"]
    aoi = manifest["configuration"]["aoi"]
    if any(
        cleaning[key] != aoi[key]
        for key in ("aoi_id", "basin_id", "jurisdiction", "observation_window_utc")
    ):
        raise ValueError("the cleaning receipt has a different research scope")
    return PublicSatelliteReceipt(
        case_id=observation.case_id,
        manifest_sha256=observation.evidence_manifest_sha256,
        cleaning_receipt_sha256=sha256(cleaning_bytes).hexdigest(),
        basin_id=aoi["basin_id"],
        jurisdiction=aoi["jurisdiction"],
        bounds_wgs84=tuple(aoi["bbox_wgs84"]),
        observation_window_utc=(
            aoi["observation_window_utc"]["start"],
            aoi["observation_window_utc"]["end"],
        ),
        sentinel_1=SentinelLayer(
            item=sources["sentinel_1"]["item_id"],
            acquired_utc=sources["sentinel_1"]["datetime"],
            collection=sources["sentinel_1"]["collection"],
            valid_pixels=radar["valid_pixels"],
            input_pixels=radar["pixel_count"],
        ),
        sentinel_2=SentinelLayer(
            item=sources["sentinel_2"]["item_id"],
            acquired_utc=sources["sentinel_2"]["datetime"],
            collection=sources["sentinel_2"]["collection"],
            valid_pixels=optical["pixels_after_quality_filter"],
            input_pixels=optical["pixels_before_quality_filter"],
        ),
        imerg=imerg,
        next_decision=decision,
        claim_ceiling=observation.claim_limits[0],
        unresolved_assumptions=observation.unresolved_assumptions,
    )


def read_pinned_receipt(path: Path, expected_sha256: str) -> PublicSatelliteReceipt:
    with path.open("rb") as stream:
        payload = stream.read(16_385)
    if len(payload) > 16_384 or sha256(payload).hexdigest() != expected_sha256:
        raise ValueError(
            "public satellite receipt failed the configured integrity check"
        )
    return PublicSatelliteReceipt.model_validate_json(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root", type=Path)
    parser.add_argument("json_output", type=Path)
    parser.add_argument("--browser-js", type=Path)
    args = parser.parse_args()
    receipt = build_public_satellite_receipt(args.run_root)
    encoded = receipt.model_dump_json(indent=2)
    args.json_output.write_text(encoded + "\n", encoding="utf-8")
    if args.browser_js:
        inline_safe = json.dumps(receipt.model_dump(mode="json"), indent=2).replace(
            "<", "\\u003c"
        )
        args.browser_js.write_text(
            "// Generated from the public satellite receipt.\n"
            f"const HYDROSHIELD_DEMO_EVIDENCE = {inline_safe};\n",
            encoding="utf-8",
        )
    print(sha256((encoded + "\n").encode("utf-8")).hexdigest())


if __name__ == "__main__":
    main()
