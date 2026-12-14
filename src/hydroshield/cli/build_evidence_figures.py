"""Build presentation figures from the Colmslie, workflow, MaSTr and Photi evidence."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from hydroshield.cli.replay_intake import colmslie_rehearsal_with_slots
from hydroshield.evaluation.evidence_figures import (
    plot_camera_split,
    plot_colmslie,
    plot_lakeice_baselines,
    plot_matched_workflow,
    plot_review_window_coverage,
)
from hydroshield.evaluation.fixed_water_masks import FIXED_WATER_MASK_RULES
from hydroshield.evaluation.intake_comparison import compare_intake_workflows
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput
from hydroshield.evaluation.photi_lakeice_ade20k import (
    CHECKPOINT as ADE20K_CHECKPOINT,
    MODEL_FILES as ADE20K_MODEL_FILES,
    REVISION as ADE20K_REVISION,
    WATER_CLASSES as ADE20K_WATER_CLASSES,
)
from hydroshield.evaluation.photi_lakeice_baselines import ARCHIVE_SHA256, PAIR_LIST_SHA256
from hydroshield.evaluation.turbidity_replay import SensorReplay, review_windows


def _daily_readings(sensor: SensorReplay, threshold: float) -> list[dict]:
    grouped: dict[str, list[float | None]] = defaultdict(list)
    for stamp, (_, value) in zip(sensor.stamps, sensor.slots, strict=True):
        grouped[stamp.date().isoformat()].append(value)
    episodes_by_day = Counter(item.qualified_at.date().isoformat() for item in sensor.episodes)
    daily = []
    for day, values in grouped.items():
        usable = [value for value in values if value is not None]
        daily.append({
            "source_date": day,
            "scheduled_slots": len(values),
            "usable_slots": len(usable),
            "usable_readings_above_threshold": sum(value > threshold for value in usable),
            "candidate_episodes_qualified": episodes_by_day[day],
            "median_fnu": median(usable) if usable else None,
            "min_fnu": min(usable) if usable else None,
            "max_fnu": max(usable) if usable else None,
        })
    return daily


def _lakeice_guide(report: dict) -> str:
    cohort = report["pooled"]
    blue = cohort["rules"]["blue_dominance"]
    return f"""## Fixed-camera ice and snow stress test

Blue dominance marked water in **{blue['dry_false_positive_frames']:,} of
{blue['dry_frames']:,} dry frames ({blue['dry_scene_false_positive_rate']:.1%})**,
and on {blue['dry_pixel_false_positive_rate']:.1%} of scored dry pixels. Its
water IoU across the {cohort['scored_frames']:,} scored frames was
{blue['water_iou']:.1%}. Use the three aligned bar panels to show how the
choice of denominator changes the interpretation. The camera and winter
breakdown gives capture-specific support. Results describe one alpine lake
under four fixed mask rules.
[Ice and snow figure](04-photi-lakeice-baselines.png) ·
[Counts and definitions](../PHOTI_LAKEICE_FIXED_BASELINES_2026-12-10.json)

"""


def _lakeice_reference_guide(report: dict) -> str:
    cohort = report["pooled"]
    model = cohort["rules"]["model"]
    dry_frames = f"{model['dry_false_positive_frames']:,} of {model['dry_frames']:,} dry frames"
    return f"""## Published SegFormer-B0 comparison

The published model achieved **{model['water_iou']:.1%} water IoU** and flagged
**{dry_frames} ({model['dry_scene_false_positive_rate']:.1%})**.
Each method uses the same {cohort['scored_frames']:,} scored frames at
St. Moritz. The three panels use a shared 0–100% scale and label dry frames
flagged, dry pixels mislabeled and water-mask overlap.

The comparison is for noncommercial research. Overlap with the published
checkpoint's training images remains unresolved. An authorized intake-camera
evaluation is still pending.
[Comparison figure](06-photi-ade20k-reference.png) ·
[Source counts and model mapping](../PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json)

"""


def _figure_guide(
    daily: list[dict], buoy: dict, workflow: dict, split: dict,
    lakeice: dict | None, lakeice_reference: dict | None, cadences: list[dict],
) -> str:
    least_complete = min(daily, key=lambda day: day["usable_slots"] / day["scheduled_slots"])
    day = datetime.fromisoformat(least_complete["source_date"])
    day_fraction = least_complete["usable_slots"] / least_complete["scheduled_slots"]
    low = min(item["min_fnu"] for item in daily if item["min_fnu"] is not None)
    high = max(item["max_fnu"] for item in daily if item["max_fnu"] is not None)
    fq = buoy["sensor_replay"]
    slots = fq["slot_counts"]
    arms = workflow["workflow_metrics"]
    existing, hydro = arms["existing_workflow"], arms["hydroshield"]
    days = workflow["eligible_local_station_days"]
    horizon = workflow["acknowledgement_window_minutes"]
    paired = workflow["paired_on_time_acknowledgements"]
    last = split["thresholds"][-1]["profiles"]
    count = last["preserve_test"]["retained"]
    lakeice_section = _lakeice_guide(lakeice) if lakeice is not None else ""
    lakeice_option = (
        "  --lakeice-baselines outputs/PHOTI_LAKEICE_FIXED_BASELINES_2026-12-10.json \\\n"
        if lakeice is not None else ""
    )
    reference_section = (
        _lakeice_reference_guide(lakeice_reference) if lakeice_reference is not None else ""
    )
    reference_option = (
        "  --lakeice-ade20k-reference outputs/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json \\\n"
        if lakeice_reference is not None else ""
    )
    lakeice_table_row = (
        "| Do simple camera rules confuse ice or snow with liquid water? | Aligned "
        "bar charts with frame error, pixel error and water-mask overlap. | Use the "
        "St. Moritz result as an external research baseline. |\n"
        if lakeice is not None or lakeice_reference is not None else ""
    )
    short, long = cadences
    short_counts, long_counts = short["window_counts"], long["window_counts"]
    last_short, last_long = short["windows"][-1], long["windows"][-1]
    latest = last_short["latest_reading"]
    return f'''# HydroShield pilot and model evidence

HydroShield is being built to give intake duty operators a timely, traceable
review when raw-water turbidity changes. The pilot needs to measure whether
operators can acknowledge verified cases sooner without increasing false
reviews or missed events.

| If the audience needs to decide | Use this visual | Presentation sequence |
| --- | --- | --- |
| Is the available sensor series complete enough for a replay? | A time series with gaps and an aligned daily coverage bar chart. For a detailed QA session, add an hourly availability heatmap using the same ten-minute slots. | Lead with the public buoy measurements. Label the source clock and identify the rehearsal threshold. |
| How often could a scheduled check calculate a change? | Directly labelled stacked bars showing complete, partial and unavailable windows. | Use before proposing a target refresh schedule. Include scheduled windows in each denominator. |
| How does the evaluation handle response time and review workload? | Stacked counts for matched case outcomes, with false reviews alongside their eligible-day denominator. With a larger matched pilot, use a paired dot plot for case-level changes. | Show the synthetic comparison after explaining the data requirement. Use raw counts before percentages for this small example. |
| How much data would we retain under a more conservative similarity screen? | A line chart for flagged pairs and two aligned bar panels for retained frames by role. | Use the MaSTr figure in the technical appendix. Specify the dHash limit and the role prioritized by each option. |
{lakeice_table_row}
The figures label series alongside their marks and reserve accent color for
the measurement or condition under discussion. The turbidity series uses
uniform ten-minute spacing and leaves gaps visible. Comparison bars start at
zero and share a scale within each figure. The cadence bars show the
percentage of each schedule's windows on the same 0–100% scale, with exact
counts and denominators printed alongside them.

## Public sensor evidence

**{slots['usable']:,} of {fq['scheduled_slots']:,} scheduled slots were usable.**
Coverage reached its minimum on {day.day} {day:%B}, with
{least_complete['usable_slots']} of {least_complete['scheduled_slots']}
slots usable ({day_fraction:.1%}). Across the week, eligible readings ranged
from {low:.3f} to {high:.3f} FNU. On {day.day} {day:%B},
{least_complete['usable_readings_above_threshold']} of {least_complete['usable_slots']} usable readings exceeded the replay threshold and
{least_complete['candidate_episodes_qualified']} of the week’s {fq['candidate_episode_count']} review candidates qualified. The chart leaves gaps where
a measurement was blank, ambiguous or ineligible. Coverage differs by day, so
comparisons of daily turbidity levels describe only the readings available.
[Colmslie figure](01-colmslie-turbidity.png) ·
[Queensland Colmslie buoy data](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy) ·
[Replay method](../Colmslie-turbidity-dry-run.md)

**Slide note.** Use Colmslie to demonstrate sensor ingestion and missing-data
handling. The East Bank pilot needs the readings and rule from the actual
intake. Retain FNU for the buoy series and the original unit for the intake.

## Scheduled indicator checks

| Interval | Complete | Partial | Unavailable | Scheduled |
| --- | ---: | ---: | ---: | ---: |
| 30 minutes | {short_counts.get('complete', 0)} | {short_counts.get('partial', 0)} | {short_counts.get('unavailable', 0)} | {len(short['windows'])} |
| Two hours | {long_counts.get('complete', 0)} | {long_counts.get('partial', 0)} | {long_counts.get('unavailable', 0)} | {len(long['windows'])} |

A complete window contains every scheduled reading. The windows start at
midnight on 29 January and exclude readings at the next window's start.
The check timestamp is the end of each window. A partial window can report
its latest usable reading and its age while holding the change estimate.
An empty window withholds both. These are historical checks using the source
clock as printed.

At the final check, the latest reading was **{latest['value']:.3f} FNU**
at {latest['observed_at']:%d %B %H:%M}, {latest['age_seconds'] // 60} minutes
old at the cutoff. The reading minus the replay threshold was
{latest['distance_from_threshold']:+.3f} FNU. The complete two-hour window changed
{last_long['first_to_last_change']:+.3f} FNU from its first to last scheduled
reading. [Window coverage figure](05-colmslie-review-windows.png) ·
[Time bounds and reading-level evidence](figure-evidence.json)

## Synthetic workflow comparison

The fixture recorded **{existing['on_time_acknowledgements']}/{existing['mature_cases_with_resolved_clock']}**
on-time acknowledgements in the existing workflow and
**{hydro['on_time_acknowledgements']}/{hydro['mature_cases_with_resolved_clock']}**
with HydroShield within {horizon} minutes. The false-review counts were
{existing['false_reviews']} and {hydro['false_reviews']} over the same {days}
eligible station-days. Total reviews were {existing['total_reviews']} in each
arm. Only {paired['cases']} case was on time in both arms, so its
{paired['median_minutes_saved']:.0f}-minute difference describes one simulated
case. [Workflow figure](02-matched-workflow.png) ·
[Matched benchmark](../Mt-Crosby-matched-workflow-benchmark.md)

**Slide note.** Use this figure to explain what the pilot would measure. To
estimate an operational effect, request the verified case register,
acknowledgement log, adjudicated reviews and eligible operating dates from
Seqwater. Collect HydroShield outcomes on a comparable cohort.

## Camera validation appendix

At the four-bit screen, both priorities leave zero detected cross-role pairs.
Test-first retains {count['test']['frames']} test frames, {count['calibration']['frames']}
calibration frames and {count['train']['frames']} training frames. Training-first
retains {last['preserve_training']['retained']['train']['frames']} training frames
and {last['preserve_training']['retained']['test']['frames']} test frames.
The choice affects the amount of test evidence available. Camera capture
provenance and the signed duplicate review are still needed for the training
and validation workflow. [Split sensitivity figure](03-mastr-split-sensitivity.png) ·
[Split audit](../MASTR1325_CROSS_SPLIT_REVIEW_2026-12-10.md)

{lakeice_section}{reference_section}## Rebuild the figures

From the HydroShield project directory, choose a new output directory.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.build_evidence_figures \\
  --colmslie "$HOME/Desktop/HydroShield-data/data/raw/formatter-sources-2026-12-04/colmslie-official.csv" \\
  --baseline configs/mt_crosby_existing_workflow.synthetic.json \\
  --hydroshield configs/mt_crosby_hydroshield.synthetic.json \\
  --split-preview outputs/MASTR1325_SPLIT_REPAIR_PREVIEW_2026-12-10.json \\
{lakeice_option}{reference_option}  --output outputs/HydroShield-chart-options-rerun
```

[Source hashes and plotted counts](figure-evidence.json)
'''


def _fixed_rule_cohort(cohort: dict) -> dict:
    rules = {name: result for name, result in cohort["rules"].items() if name != "model"}
    return {**cohort, "rules": rules}


def _lakeice_reference(data: bytes, fixed: dict | None) -> dict:
    report = json.loads(data)
    if not isinstance(report, dict) or (
        report.get("schema_version") != 1
        or report.get("dataset") != "Photi-LakeIce"
        or report.get("evidence_class") != "published_model_noncommercial_reference"
        or report.get("archive_sha256") != ARCHIVE_SHA256
        or report.get("fixed_pair_list_sha256") != PAIR_LIST_SHA256
        or not isinstance(report.get("claim_scope"), str)
        or report.get("model") != {
            "id": ADE20K_CHECKPOINT, "revision": ADE20K_REVISION, "files_sha256": ADE20K_MODEL_FILES,
        }
        or report.get("water_classes") != {str(key): name for key, name in ADE20K_WATER_CLASSES.items()}
    ):
        raise ValueError("expected the audited St. Moritz receipt for the pinned ADE20K checkpoint")
    try:
        definitions = {key: definition for key, definition in report["rule_definitions"].items() if key != "model"}
        if definitions != FIXED_WATER_MASK_RULES:
            raise ValueError("the ADE20K receipt must use the audited St. Moritz fixed rules")
        pooled = report["pooled"]
        groups = report["camera_winters"]
        expected_rules = {*FIXED_WATER_MASK_RULES, "model"}
        if not groups or any(set(cohort["rules"]) != expected_rules for cohort in (pooled, *groups)):
            raise ValueError("the ADE20K receipt must include all five methods and camera/winter support")
        if fixed is not None and (
            _fixed_rule_cohort(pooled) != fixed["pooled"]
            or [_fixed_rule_cohort(group) for group in groups] != fixed["camera_winters"]
            or any(report[key] != fixed[key] for key in (
                "palette_rgba", "label_policy", "dry_scene_false_positive_rule", "dry_pixel_false_positive_rule",
            ))
        ):
            raise ValueError("the ADE20K and fixed-rule receipts disagree on cohort, rules or scoring")
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("the ADE20K receipt contains malformed cohort or fixed-rule evidence") from error
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--colmslie", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--hydroshield", type=Path, required=True)
    parser.add_argument("--split-preview", type=Path, required=True)
    parser.add_argument("--lakeice-baselines", type=Path, help="optional audited camera-rule receipt")
    parser.add_argument(
        "--lakeice-ade20k-reference", type=Path, help="optional pinned ADE20K camera benchmark receipt",
    )
    parser.add_argument("--output", type=Path, required=True, help="new figure directory")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new figure directory")
    snapshot, baseline, hydroshield, split_data = [
        path.read_bytes() for path in [args.colmslie, args.baseline, args.hydroshield, args.split_preview]
    ]
    report, sensor = colmslie_rehearsal_with_slots(snapshot)
    matched = compare_intake_workflows(
        IntakeReplayInput.model_validate_json(baseline),
        IntakeReplayInput.model_validate_json(hydroshield),
    )
    split = json.loads(split_data)
    if matched["data_class"] != "synthetic_fixture" or split["evidence_class"] != "split_repair_preview_for_review":
        parser.error("the selected charts require a synthetic matched replay and the split repair preview")
    threshold = report["rule"]["threshold"]
    step = timedelta(seconds=report["schedule"]["interval_seconds"])
    daily = _daily_readings(sensor, threshold)
    cadences = [
        review_windows(sensor, duration=timedelta(minutes=minutes), step=step, threshold=threshold)
        for minutes in (30, 120)
    ]
    evidence = {
        "source_sha256": {
            "colmslie": sha256(snapshot).hexdigest(),
            "existing_workflow": sha256(baseline).hexdigest(),
            "hydroshield": sha256(hydroshield).hexdigest(),
            "split_preview": sha256(split_data).hexdigest(),
        },
        "colmslie_daily": daily,
        "colmslie_threshold_fnu": threshold,
        "colmslie_replay": report["sensor_replay"],
        "colmslie_review_checks": {
            "timestamp_basis": report["timestamp_basis"],
            "unit": report["rule"]["unit"],
            "cadences": cadences,
        },
        "matched_workflow_metrics": matched["workflow_metrics"],
        "paired_on_time_acknowledgements": matched["paired_on_time_acknowledgements"],
    }

    lakeice = None
    if args.lakeice_baselines is not None:
        lakeice_data = args.lakeice_baselines.read_bytes()
        lakeice = json.loads(lakeice_data)
        if (
            lakeice.get("schema_version") != 1
            or lakeice.get("archive_sha256") != ARCHIVE_SHA256
            or lakeice.get("fixed_pair_list_sha256") != PAIR_LIST_SHA256
            or lakeice.get("rule_definitions") != FIXED_WATER_MASK_RULES
        ):
            parser.error("expected the audited St. Moritz camera-rule receipt")
        evidence["source_sha256"]["lakeice_baselines"] = sha256(lakeice_data).hexdigest()
        evidence["lakeice_pooled"] = lakeice["pooled"]

    lakeice_reference = None
    if args.lakeice_ade20k_reference is not None:
        try:
            reference_data = args.lakeice_ade20k_reference.read_bytes()
            lakeice_reference = _lakeice_reference(reference_data, lakeice)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        evidence["source_sha256"]["lakeice_ade20k_reference"] = sha256(reference_data).hexdigest()
        evidence["lakeice_ade20k_reference"] = {
            key: lakeice_reference[key] for key in (
                "dataset", "evidence_class", "archive_sha256", "fixed_pair_list_sha256",
                "claim_scope", "model", "water_classes", "pooled",
            )
        }

    with TemporaryDirectory(prefix=".hydroshield-figures-", dir=args.output.parent) as temporary:
        stage = Path(temporary) / "figures"
        stage.mkdir()
        plot_colmslie(stage / "01-colmslie-turbidity.png", sensor, threshold)
        plot_matched_workflow(stage / "02-matched-workflow.png", matched)
        plot_camera_split(stage / "03-mastr-split-sensitivity.png", split)
        if lakeice is not None:
            plot_lakeice_baselines(stage / "04-photi-lakeice-baselines.png", lakeice)
        plot_review_window_coverage(stage / "05-colmslie-review-windows.png", cadences)
        if lakeice_reference is not None:
            plot_lakeice_baselines(stage / "06-photi-ade20k-reference.png", lakeice_reference)
        (stage / "README.md").write_text(
            _figure_guide(daily, report, matched, split, lakeice, lakeice_reference, cadences),
            encoding="utf-8",
        )
        (stage / "figure-evidence.json").write_text(
            json.dumps(evidence, indent=2, default=datetime.isoformat, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        if args.output.exists():
            raise FileExistsError(f"figure directory already exists: {args.output}")
        stage.rename(args.output)
    count = 4 + (lakeice is not None) + (lakeice_reference is not None)
    print(f"Saved {count} figures and source-linked interpretations to {args.output}")


if __name__ == "__main__":
    main()
