"""Presentation figures for the frozen HydroShield evidence sources."""

from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

from hydroshield.evaluation.turbidity_replay import SensorReplay


INK = "#152A36"
QUIET = "#445B69"
TEAL = "#00766F"
AMBER = "#9B4B16"
HAIRLINE = "#DDE5E9"
NEUTRAL = "#AFBEC7"
PALE = "#E9EEF0"


def _canvas(title: str, description: str) -> plt.Figure:
    fig = plt.figure(figsize=(12.8, 7.2), layout=None, facecolor="white")
    fig.text(.085, .934, title, color=INK, fontsize=25, weight="bold", va="top")
    fig.text(.085, .864, description, color=QUIET, fontsize=12, va="top")
    return fig


def _style(ax: plt.Axes) -> None:
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(HAIRLINE)
    ax.set_axisbelow(True)
    ax.tick_params(colors=QUIET, labelsize=10, length=0, pad=6)


def _save(fig: plt.Figure, path: Path, caption: str, source: str) -> None:
    fig.text(.085, .076, caption, color=INK, fontsize=10, va="top")
    fig.text(.085, .040, source, color=QUIET, fontsize=9, va="top")
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)


def plot_colmslie(path: Path, sensor: SensorReplay, threshold: float) -> None:
    by_day = Counter(
        stamp.date() for stamp, (_, value) in zip(sensor.stamps, sensor.slots, strict=True)
        if value is not None
    )
    scheduled = Counter(stamp.date() for stamp in sensor.stamps)
    lowest_day = min(scheduled, key=lambda day: by_day[day] / scheduled[day])
    fig = _canvas(
        f"Colmslie coverage was lowest on {lowest_day.day} {lowest_day:%B}",
        "29 January–4 February 2024. Queensland monitoring buoy. Dates use the source clock.",
    )
    sections = fig.add_gridspec(
        2, 1, height_ratios=[2, 1], left=.085, right=.811, bottom=.177, top=.791, hspace=.26,
    )
    signal = fig.add_subplot(sections[0])
    coverage = fig.add_subplot(sections[1], sharex=signal)
    _style(signal)
    _style(coverage)
    values = [float("nan") if value is None else value for _, value in sensor.slots]
    signal.plot(sensor.stamps, values, color=TEAL, linewidth=1.25, marker="o", markersize=1.35)
    signal.axhline(threshold, color=AMBER, linewidth=1.1, linestyle=(0, (5, 3)))
    peak = max(threshold, max((value for _, value in sensor.slots if value is not None), default=0))
    ticks = MaxNLocator(nbins=4).tick_values(0, peak * 1.06 if peak > 0 else 1.0)
    signal.set_yticks(ticks)
    signal.set_ylim(0, ticks[-1])
    signal.annotate(
        f"Replay threshold\n{threshold:.3f} FNU", (1, threshold), xycoords=("axes fraction", "data"),
        xytext=(8, 0), textcoords="offset points", ha="left", va="center", color=AMBER, fontsize=10,
    )
    last_observed = next(
        ((stamp, value)
         for stamp, (_, value) in zip(reversed(sensor.stamps), reversed(sensor.slots), strict=True)
         if value is not None),
        None,
    )
    if last_observed is not None:
        last_stamp, last_value = last_observed
        # Separate the two labels by at least 20 points in the right margin, so they keep a gap whatever the font renderer.
        minimum_gap = ticks[-1] * 20 / (fig.get_figheight() * 72 * signal.get_position().height)
        label_y = (max(last_value, threshold + minimum_gap) if last_value > threshold
                   else min(last_value, threshold - minimum_gap))
        signal.annotate(
            "Buoy readings", (mdates.date2num(last_stamp), last_value), xycoords="data",
            xytext=(1.012, label_y), textcoords=("axes fraction", "data"), va="center",
            color=TEAL, fontsize=10, arrowprops=dict(arrowstyle="-", color=TEAL, linewidth=.75),
        )
    signal.set_ylabel("Turbidity (FNU)", color=INK, fontsize=11)
    signal.tick_params(labelbottom=False)
    signal.spines["bottom"].set_visible(False)

    midpoints = [mdates.date2num(day) + .5 for day in scheduled]
    percentages = [100 * by_day[day] / scheduled[day] for day in scheduled]
    coverage.bar(midpoints, percentages, color=[AMBER if day == lowest_day else NEUTRAL for day in scheduled], width=.66)
    for midpoint, day, percentage in zip(midpoints, scheduled, percentages, strict=True):
        coverage.annotate(
            f"{by_day[day]}/{scheduled[day]}", (midpoint, percentage), xytext=(0, 4),
            textcoords="offset points", fontsize=9.5, color=INK, ha="center", va="bottom",
            weight="bold" if day == lowest_day else "normal",
        )
    coverage.set_ylabel("Usable slots", color=INK, fontsize=11)
    coverage.set_ylim(0, 119)
    coverage.set_yticks([0, 100], ["0%", "100%"])
    coverage.set_xticks(midpoints, [f"{day.day} {day:%b}" for day in scheduled])
    coverage.set_xlim(mdates.date2num(sensor.stamps[0]), mdates.date2num(sensor.stamps[-1] + timedelta(minutes=10)))
    _save(
        fig, path,
        f"{sum(by_day.values()):,}/{len(sensor.stamps):,} usable slots. "
        f"{len(sensor.episodes)} replay review candidates. Line breaks show unavailable readings.",
        "Queensland Colmslie buoy archive. The 22–28 January baseline sets the rehearsal threshold.",
    )


def plot_review_window_coverage(path: Path, cadences: list[dict]) -> None:
    fig = _canvas(
        "Scheduled review-window coverage",
        "Colmslie buoy replay · 29 January–4 February 2024 · 10-minute source schedule",
    )
    ax = fig.add_axes([.195, .266, .723, .482])
    _style(ax)
    ax.set_xlim(0, 1)
    ax.set_ylim(len(cadences) - .38, -.44)
    ax.set_xticks([0, .25, .50, .75, 1], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("Share of scheduled windows", color=INK, fontsize=11, labelpad=8)
    segments = (
        ("complete", TEAL, .32, "center"),
        ("partial", PALE, .70, "center"),
        ("unavailable", NEUTRAL, .995, "right"),
    )
    row_labels = []
    for row, cadence in enumerate(cadences):
        counts = cadence["window_counts"]
        total = sum(counts.values())
        row_labels.append(f"{cadence['duration_minutes']:g} min\n{total} windows")
        left = 0.0
        for status, fill, text_x, alignment in segments:
            count = counts.get(status, 0)
            if count:
                fraction = count / total
                ax.barh(row, fraction, left=left, height=.34, color=fill)
                ax.annotate(
                    f"{count} {status} · {fraction:.1%}", (left + fraction / 2, row + .17),
                    xytext=(text_x, row + .43), ha=alignment, va="top",
                    color=INK, fontsize=11, arrowprops=dict(arrowstyle="-", color=QUIET, linewidth=.6),
                )
                left += fraction
        if not total:
            ax.text(0, row, "No scheduled windows", color=QUIET, va="center")
    ax.set_yticks(range(len(cadences)), row_labels)
    _save(
        fig, path,
        "A complete window included every scheduled reading. A change estimate required a complete window.",
        "Queensland Colmslie buoy archive. The check times follow the clock printed in the source file.",
    )


def plot_matched_workflow(path: Path, report: dict[str, Any]) -> None:
    fig = _canvas(
        "Matched workflow comparison",
        f"Synthetic intake rehearsal. {report['verified_cases']} registered cases, "
        f"{report['eligible_local_station_days']} eligible station-days, "
        f"{report['acknowledgement_window_minutes']}-minute acknowledgement window.",
    )
    ax = fig.add_axes([.229, .505, .677, .233])
    fields = (
        ("on_time_acknowledgements", "on time", TEAL, "white"),
        ("late_acknowledgements", "late", PALE, INK),
        ("complete_log_with_no_acknowledgement", "no acknowledgement", NEUTRAL, INK),
    )
    arms = report["workflow_metrics"]
    workflow_keys = ("existing_workflow", "hydroshield")
    mature = arms["existing_workflow"]["mature_cases_with_resolved_clock"]
    fig.text(.085, .779, f"Acknowledgement status for {mature} mature cases in each workflow",
             fontsize=13, color=INK, weight="bold")
    for row, workflow in enumerate(workflow_keys):
        left = 0
        for key, label, fill, text_color in fields:
            count = arms[workflow][key]
            if count:
                ax.barh(row, count, left=left, height=.54, color=fill)
                ax.text(left + count / 2, row, f"{count} {label}", color=text_color,
                        weight="bold" if key == "on_time_acknowledgements" else "normal",
                        fontsize=11, ha="center", va="center")
            left += count
    ax.set_xlim(0, mature)
    ax.set_ylim(1.55, -.55)
    ax.set_yticks([0, 1], ["Existing workflow", "HydroShield"], fontsize=11, color=INK)
    ax.set_xticks([])
    ax.tick_params(axis="y", length=0, pad=10)
    ax.spines[:].set_visible(False)

    details = fig.add_axes([.085, .222, .821, .201])
    details.axis("off")
    rows = [
        ("Missed cases", [str(arms[arm]["missed_events"]) for arm in workflow_keys]),
        (f"False reviews over {report['eligible_local_station_days']} eligible days",
         [str(arms[arm]["false_reviews"]) for arm in workflow_keys]),
        ("Total reviews", [str(arms[arm]["total_reviews"]) for arm in workflow_keys]),
    ]
    table = details.table(
        cellText=[[label, *values] for label, values in rows],
        colLabels=["", "Existing workflow", "HydroShield"],
        cellLoc="left", colLoc="left", bbox=[0, 0, 1, 1], colWidths=[.52, .24, .24],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(11)
    for (row, _), cell in table.get_celld().items():
        cell.set_edgecolor(HAIRLINE)
        cell.visible_edges = "B" if row == 0 else ""
        cell.set_linewidth(.7)
        cell.get_text().set_color(INK)
        if row == 0:
            cell.get_text().set_weight("bold")
    paired = report["paired_on_time_acknowledgements"]
    _save(
        fig, path,
        f"{paired['cases']} case was on time in both workflows. Its simulated acknowledgement was "
        f"{paired['median_minutes_saved']:.0f} min earlier with HydroShield.",
        "Matched synthetic replay. One case remained in follow-up. Field outcomes require Seqwater records and a matched pilot.",
    )


def plot_camera_split(path: Path, report: dict[str, Any]) -> None:
    fig = _canvas(
        "MaSTr1325 split repair and retained frames",
        "Planning preview. Whole similarity groups stay together. Bars show the four-bit screen.",
    )
    grid = fig.add_gridspec(1, 2, left=.085, right=.928, bottom=.211, top=.709, wspace=.5)
    residual = fig.add_subplot(grid[0])
    counts_grid = grid[1].subgridspec(1, 2, wspace=.21)
    _style(residual)
    thresholds = report["thresholds"]
    limits = [item["maximum_dhash_distance"] for item in thresholds]
    styles = (
        ("preserve_training", "Training-first", TEAL, "o", "-", (-8, -7), "right"),
        ("preserve_test", "Test-first", QUIET, "s", (0, (4, 2)), (9, 6), "left"),
    )
    for key, label, color, marker, line, offset, alignment in styles:
        pairs = [item["profiles"][key]["remaining_flagged_pairs_within_screen"] for item in thresholds]
        residual.plot(limits, pairs, color=color, marker=marker, linestyle=line, linewidth=1.8, markersize=5)
        label_index = 1
        residual.annotate(
            label, (limits[label_index], pairs[label_index]), xytext=offset, textcoords="offset points",
            color=color, fontsize=10.5, ha=alignment, va="center",
        )
    fig.text(grid[0].get_position(fig).x0, .786, "Flagged pairs across roles",
             color=INK, fontsize=13, weight="bold", va="center")
    residual.set_xlabel("Similarity limit (dHash bits)", color=INK, fontsize=11, labelpad=8)
    residual.set_xticks(limits)
    residual.set_yticks([0, 500, 1000], ["0", "500", "1,000"])
    residual.set_ylim(-55, 1080)
    residual.annotate("0 in both", (limits[-1], 0), xytext=(0, 12), textcoords="offset points",
                      va="bottom", ha="right", color=INK, fontsize=10)

    roles = ("train", "calibration", "test")
    positions = range(len(roles))
    final = thresholds[-1]["profiles"]
    max_frames = max(final[key]["retained"][role]["frames"] for key, *_ in styles for role in roles)
    fig.text(counts_grid[0].get_position(fig).x0, .786, "Frames retained at four bits",
             color=INK, fontsize=13, weight="bold", va="center")
    for column, (key, label, color, *_) in enumerate(styles):
        ax = fig.add_subplot(counts_grid[column])
        _style(ax)
        ax.spines["bottom"].set_visible(False)
        retained = [final[key]["retained"][role]["frames"] for role in roles]
        ax.barh(positions, retained, height=.39, color=color)
        for y, value in zip(positions, retained, strict=True):
            ax.annotate(f"{value:,}", (value, y), xytext=(5, 0), textcoords="offset points",
                        va="center", fontsize=10.5, color=INK)
        ax.set_title(label, loc="left", color=color, fontsize=11, pad=10)
        ax.set_yticks(positions, ["Training", "Calibration", "Test"] if column == 0 else [""] * len(roles))
        ax.invert_yaxis()
        ax.set_xlim(0, max_frames * 1.36)
        ax.set_xticks([])
    test_first = final["preserve_test"]["retained"]
    training_first = final["preserve_training"]["retained"]
    extra_test = test_first["test"]["frames"] - training_first["test"]["frames"]
    fewer_training = training_first["train"]["frames"] - test_first["train"]["frames"]
    _save(
        fig, path,
        f"At four bits, test-first keeps {extra_test:,} more test frames and {fewer_training:,} fewer training frames.",
        "Frozen MaSTr1325 split repair preview. Capture-group provenance requires separate evidence.",
    )


def plot_lakeice_baselines(path: Path, report: dict[str, Any]) -> None:
    cohort = report["pooled"]
    rules = cohort["rules"]
    published_reference = report.get("evidence_class") == "published_model_noncommercial_reference"
    highlight = "model" if published_reference else "blue_dominance"
    fig = _canvas(
        "Liquid-water segmentation across ice and snow" if published_reference
        else "Which camera rules mistake ice and snow for water?",
        f"St. Moritz fixed webcams. {cohort['scored_frames']:,} scored frames, "
        f"including {cohort['no_liquid_water_with_ice_or_snow']:,} with no liquid-water labels.",
    )
    panels = fig.add_gridspec(1, 3, left=.22, right=.903, bottom=.19, top=.766, wspace=.22)
    rows = ("all_background", "lower_half", "blue_dominance", "all_water")
    labels = ("All background", "Lower half", "Blue dominance", "All water")
    if published_reference:
        rows = ("model", *rows)
        labels = ("Published SegFormer-B0", *labels)
    metrics = (
        ("dry_scene_false_positive_rate", "Dry frames flagged"),
        ("dry_pixel_false_positive_rate", "Dry pixels mislabeled"),
        ("water_iou", "Water IoU"),
    )
    for column, (metric, title) in enumerate(metrics):
        ax = fig.add_subplot(panels[0, column])
        values = [rules[name][metric] * 100 for name in rows]
        ax.barh(range(len(rows)), values, height=.49,
                color=[TEAL if name == highlight else NEUTRAL for name in rows])
        ax.set_yticks(range(len(rows)), labels if column == 0 else [""] * len(rows))
        ax.invert_yaxis()
        ax.set_xlim(0, 100)
        ax.set_xticks([0, 100], ["0%", "100%"])
        ax.set_title(title, loc="left", color=INK, fontsize=13, pad=12)
        _style(ax)
        ax.spines["bottom"].set_visible(False)
        ax.axvline(0, color=HAIRLINE, linewidth=.65, zorder=0)
        for row, value in enumerate(values):
            inside = value >= 80
            highlighted = rows[row] == highlight
            ax.annotate(
                f"{value:.1f}%", (value, row), xytext=(-5 if inside else 5, 0),
                textcoords="offset points", va="center", ha="right" if inside else "left",
                color="white" if inside and highlighted else INK, fontsize=11,
                weight="bold" if highlighted else "normal",
            )
        if column == 0:
            ax.get_yticklabels()[rows.index(highlight)].set_weight("bold")
    _save(
        fig, path,
        "A dry frame is flagged if any scored ice or snow pixel is predicted as water.",
        "ETH Photi-LakeIce. Published NVIDIA ADE20K checkpoint and four fixed rules. Noncommercial research."
        if published_reference else
        "ETH Photi-LakeIce, St. Moritz cameras and winters. Noncommercial research. Four fixed mask rules.",
    )
