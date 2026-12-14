"""Project verified public aggregates into three independently scoped research cards."""

from hashlib import sha256
import json
from pathlib import Path


NASA_RECEIPT = (
    "satellite/blumenau_october_2023_alignment_2026-12-11/EVENT_ALIGNMENT.json",
    "7446bcf3260983de245fd60512a419773491bd3c7cf37023e15867d472bf4851",
)
WATER_QUALITY_RECEIPT = (
    "data/evidence/lake-erie-pilot-v3/CLASSIFICATION_SCORECARD.v2.json",
    "9fdeb3cd03134b4432b3dcd98ad05da4fc14ff6403715df71c8939dfd89556c2",
)
FLOOD_RECEIPT = (
    "satellite/geoid_flood_v11_heldout_reference_2026-12-11/REFERENCE_EVALUATION.json",
    "a511c90f9e2e4e0794ab81ef8bac86df67410831a652f16d54066f56bd4d6143",
)


def _read_pinned_receipt(root: Path, pin: tuple[str, str]) -> tuple[dict, list[dict[str, str]]]:
    relative_path, digest = pin
    path = (root / relative_path).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Public indicator receipt must be a file inside the data root: {relative_path}")
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Public indicator receipt SHA-256 mismatch: {relative_path}")
    receipt = json.loads(data)
    if not isinstance(receipt, dict) or type(receipt.get("schema_version")) is not int or receipt["schema_version"] != 1:
        raise ValueError(f"Unexpected public indicator receipt schema: {relative_path}")
    return receipt, [{"path": relative_path, "sha256": digest}]


def _nasa_card(root: Path) -> dict:
    receipt, sources = _read_pinned_receipt(root, NASA_RECEIPT)
    if (
        receipt["case_id"] != "blumenau_october_12_2023_historical_alignment"
        or receipt["extent_validation_status"] != "HOLD"
        or set(receipt["extent_validation_blockers"]) != {
            "INDEPENDENT_EVENT_EXTENT_MISSING_FROM_EVIDENCE",
            "NO_SCENE_IN_REPLAYED_CATALOGUES_ON_REGISTERED_DAY",
        }
    ):
        raise ValueError("Unexpected scope or extent decision in the Blumenau receipt")
    rain = receipt["imerg"]
    clock = rain["window_utc"]
    start_utc = clock["start"][:16].replace("T", " ")
    end_utc = clock["end"][:16].replace("T", " ")
    return {
        "id": "nasa_rainfall",
        "title": "NASA rainfall and river stage",
        "scope": "Blumenau, Santa Catarina, Brazil · one native IMERG cell and one municipal stage record",
        "window": f"{start_utc} UTC to {end_utc} UTC (end excluded)",
        "status": "Hold for flood extent validation",
        "primary_value": f"{rain['accumulation_mm']:.3f} mm rainfall",
        "observations": [
            f"NASA IMERG Final V07 covered {rain['valid_intervals']}/{rain['expected_intervals']} "
            f"half-hours at {rain['native_grid_degrees']:g}° native resolution.",
            f"The municipal register records {receipt['municipal_stage_m']:.2f} m on "
            f"{receipt['local_registered_day']} local time and gives no peak timestamp.",
        ],
        "limit": "The retained catalogues lack imagery on the registered day and an independent event extent.",
        "source_receipts": sources,
        "next_action": "Obtain a usable image for the registered event window and an independent flood extent reference.",
    }


def _water_quality_card(root: Path) -> dict:
    receipt, sources = _read_pinned_receipt(root, WATER_QUALITY_RECEIPT)
    if (
        receipt["decision"] != "HOLD_NO_DEMONSTRATED_IMAGERY_GAIN"
        or receipt["forward_time_score_status"] != "PENDING_CLASS_SUPPORT"
    ):
        raise ValueError("Unexpected model decision in the Lake Erie receipt")
    metrics = receipt["metrics"]
    development = receipt["cohort"]["development"]
    holdout = receipt["cohort"]["proposed_test"]
    holdout_dates = [row["visit_group_id"] for row in receipt["predictions"]]
    lower, upper = receipt["paired_gain_interval"]["interval"]
    forward = receipt["forward_time_subset"]
    return {
        "id": "water_quality",
        "title": "Chlorophyll-a review model",
        "scope": f"Western Lake Erie · spatial holdout at {' and '.join(holdout['stations'])}",
        "window": f"{holdout['visit_count']} held-out visits from {min(holdout_dates)} to {max(holdout_dates)}",
        "status": "Hold pending independent replication",
        "primary_value": f"{metrics['field_and_imagery']['average_precision']:.1%} average precision",
        "observations": [
            f"The logistic models fit {development['samples']} development samples and were compared "
            f"on {holdout['samples']} held-out samples using the {receipt['target_cutoff_ug_per_l']:.3f} µg/L research cutoff.",
            f"Average precision was {metrics['field_only']['average_precision']:.1%} with field data "
            f"and {receipt['test_prevalence']:.1%} for a constant score.",
            f"The paired 95% interval for imagery gain spans {lower * 100:+.1f} to {upper * 100:+.1f} percentage points.",
        ],
        "limit": f"The {forward['samples']}-sample forward-time subset includes "
        f"only {forward['lower_or_equal_samples']} samples at or below the research cutoff.",
        "source_receipts": sources,
        "next_action": "Expand the independent forward-time cohort before relying on imagery for sample prioritization.",
    }


def _flood_card(root: Path) -> dict:
    receipt, sources = _read_pinned_receipt(root, FLOOD_RECEIPT)
    if (
        receipt["evidence_class"] != "heldout_public_satellite_threshold_reference"
        or receipt["dataset_revision"] != "5952ee373f64fdb2a8f45705d78e78d44a62afcd"
    ):
        raise ValueError("Unexpected dataset scope in the GEOID-Flood receipt")
    pooled = receipt["pooled"]
    floodwater = pooled["metrics"]["flooded_water"]
    event_mean = receipt["event_macro_iou"]["flooded_water"]
    tiles = list(receipt["by_tile"].values())
    event_dates = [tile["event_time"][:10] for tile in tiles]
    separations = [tile["pre_to_post_days"] for tile in tiles]
    return {
        "id": "flood_model",
        "title": "Satellite floodwater benchmark",
        "scope": "GEOID-Flood v1.1 · separate external activations on a 10 m grid",
        "window": f"Flood activations from {min(event_dates)} to {max(event_dates)}",
        "status": "Measured research baseline",
        "primary_value": f"{event_mean['fixed_transition']['mean_iou']:.1%} event-mean floodwater IoU",
        "observations": [
            f"The fixed pre/post VH rule scored {pooled['tiles']} tiles across {len(receipt['by_event'])} activations. "
            f"{pooled['scored_pixels']:,} of {pooled['expected_pixels']:,} pixels were eligible.",
            f"Pooled floodwater IoU was {floodwater['fixed_transition']['water_iou']:.1%} for the transition rule "
            f"and {floodwater['fixed_post']['water_iou']:.1%} for post-event VH alone.",
            f"Post-event VH alone reached {event_mean['fixed_post']['mean_iou']:.1%} mean floodwater IoU across activations.",
        ],
        "limit": f"Radar pairs were {min(separations):.0f}–{max(separations):.0f} days apart. "
        "The longest intervals span seasonal changes.",
        "source_receipts": sources,
        "next_action": "Compare a frozen flood model against the fixed rules on independent, time-matched events.",
    }


def build_cards(data_root: Path) -> list[dict]:
    """Load all three pinned receipts before returning the ordered cards."""
    root = data_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("The public indicator data root must be a directory")
    return [_nasa_card(root), _water_quality_card(root), _flood_card(root)]
