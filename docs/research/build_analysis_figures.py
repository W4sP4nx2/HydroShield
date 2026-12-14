"""Build reproducible data-analysis figures for the HydroShield research PDFs."""

from __future__ import annotations

import hashlib
import json
import os
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
FIGURE_DIR = ROOT / "docs" / "research" / "figures"
EVIDENCE_ROOT = Path(
    os.environ.get("HYDROSHIELD_EVIDENCE_ROOT", str(ROOT.parent / "HydroShield-data"))
).resolve()
DATA_WORKSPACE = (
    ROOT if "HYDROSHIELD_EVIDENCE_ROOT" not in os.environ
    and (ROOT / "data/reports/water_quality").is_dir() else EVIDENCE_ROOT
)
PROCESSED = DATA_WORKSPACE / "data" / "processed" / "water_quality"
REPORTS = DATA_WORKSPACE / "data" / "reports" / "water_quality"
EVIDENCE_CONFIG = ROOT / "configs" / "thesis_evidence.yaml"
IMPLEMENTATION_RECEIPT = (
    ROOT / "docs" / "research" / "evidence" / "implementation_test_receipt.public.json"
)
FIGURE_RECEIPT_DIR = ROOT / "docs" / "research" / "evidence" / "figure_receipts"

INK = "#16322B"
GREEN = "#1C6B52"
BLUE = "#1B6075"
GOLD = "#C7953E"
CORAL = "#C85A54"
MINT = "#DCEFE7"
PALE = "#F2F7F4"
SLATE = "#4C5D58"
GRAY = "#E7ECEA"


def _setup() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
            "axes.labelcolor": INK,
            "axes.edgecolor": "#9BB5AA",
            "axes.facecolor": "white",
            "figure.facecolor": "white",
            "text.color": INK,
            "xtick.color": SLATE,
            "ytick.color": SLATE,
            "grid.color": MINT,
            "grid.linewidth": 0.7,
        }
    )
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_RECEIPT_DIR.mkdir(parents=True, exist_ok=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1_048_576), b""):
            digest.update(block)
    return digest.hexdigest()


def _source(path: Path, columns: list[str]) -> dict[str, object]:
    source_root = ROOT if path.is_relative_to(ROOT) else DATA_WORKSPACE
    return {
        "path": str(path.relative_to(source_root)),
        "workspace": "source" if source_root == ROOT else "external_data",
        "sha256": _sha256(path),
        "columns_used": columns,
    }


def _figure_provenance(name: str) -> dict[str, object]:
    proxy = PROCESSED / "potability_model_table.csv"
    metadata: dict[str, dict[str, object]] = {
        "water_quality_proxy_scatter.png": {
            "sources": [_source(proxy, ["ph", "hardness", "turbidity", "trihalomethanes", "potable_proxy"])],
            "sample_counts": {
                "input_rows": 3276,
                "ph_hardness_pairwise_complete": 2785,
                "turbidity_trihalomethanes_pairwise_complete": 3114,
            },
            "data_state": "canonicalized public proxy; pairwise-complete plotted rows; no plot imputation",
            "units": "source units are absent from the dataset and intentionally labelled unknown",
            "missing_value_treatment": "exclude only rows missing either plotted axis; retain all other rows",
            "grouping": "point colour by public proxy label; no target-site or causal grouping",
            "evidence_class": "exploratory descriptive",
            "proves": "the selected public-proxy features overlap and missingness changes panel denominators",
            "does_not_prove": "causality, contamination, utility transfer, model accuracy, or operational benefit",
        },
        "water_quality_audit_dashboard.png": {
            "sources": [
                _source(REPORTS / "missingness.csv", ["feature", "missing_count", "missing_percent"]),
                _source(REPORTS / "baseline_metrics.csv", ["model", "average_precision", "roc_auc", "balanced_accuracy", "positive_prevalence"]),
            ],
            "sample_counts": {"proxy_rows": 3276, "features": 9, "model_rows": 3},
            "data_state": "derived frozen audit tables",
            "units": "missingness percent and unitless classification scores",
            "missing_value_treatment": "reported, not silently imputed in the missingness panel",
            "grouping": "five deterministic row-stratified exploratory folds",
            "evidence_class": "exploratory diagnostic",
            "proves": "the pipeline computes declared missingness and proxy baseline summaries",
            "does_not_prove": "geographic transfer, target model validity, or field effectiveness",
        },
        "dataset_scope_decisions.png": {
            "sources": [_source(REPORTS / "dataset_decisions.csv", ["dataset", "decision", "model_track", "reason"])],
            "sample_counts": {"decision_rows": 8},
            "data_state": "versioned governance decisions",
            "units": "not applicable",
            "missing_value_treatment": "not applicable",
            "grouping": "explore, audit, or separate/exclude",
            "evidence_class": "governance descriptive",
            "proves": "the project records distinct uses rather than merging incompatible datasets",
            "does_not_prove": "that any dataset is sufficient for the product claim",
        },
        "data_to_metrics_lifecycle.png": {
            "sources": [],
            "sample_counts": {"data_rows": 0, "conceptual_nodes": 7},
            "data_state": "architecture diagram; no observations plotted",
            "units": "not applicable",
            "missing_value_treatment": "not applicable",
            "grouping": "declared lifecycle stages",
            "evidence_class": "conceptual",
            "proves": "only the documented order of pipeline gates",
            "does_not_prove": "that a gate passed or that the product works",
        },
        "satellite_context_contract.png": {
            "sources": [_source(ROOT / "configs" / "satellite_context.yaml", [])],
            "sample_counts": {"data_rows": 0, "source_families": 3},
            "data_state": "contract diagram; real run results are kept in a controlled receipt",
            "units": "not applicable",
            "missing_value_treatment": "shown as fail-closed branches",
            "grouping": "GPM, Sentinel-1 and Sentinel-2",
            "evidence_class": "conceptual contract",
            "proves": "the declared equation, provenance, ablation and claim-ceiling design",
            "does_not_prove": "threshold validity, event detection, contamination, or operator value",
        },
        "implementation_evidence_ledger.png": {
            "sources": [
                _source(IMPLEMENTATION_RECEIPT, ["tests_collected", "tests_passed", "test_modules"]),
                _source(REPORTS / "readiness.json", ["rows", "status"]),
                _source(REPORTS / "baseline_metrics.csv", ["average_precision", "roc_auc", "sensitivity"]),
            ],
            "sample_counts": {"evidence_classes": 3, "public_proxy_rows": 3276},
            "data_state": "revision-bound implementation and public-proxy receipts",
            "units": "counts and unitless scores",
            "missing_value_treatment": "missing evidence is displayed as zero accepted target receipts",
            "grouping": "implementation, proxy exploration, target/field evidence",
            "evidence_class": "evidence audit",
            "proves": "which evidence classes currently exist",
            "does_not_prove": "that evidence from one class substitutes for another",
        },
        "release_gate_evidence_matrix.png": {
            "sources": [_source(EVIDENCE_CONFIG, ["gate", "state", "current_evidence", "release_decision"])],
            "sample_counts": {"release_gates": 7},
            "data_state": "versioned thesis release-gate configuration",
            "units": "not applicable",
            "missing_value_treatment": "missing gates remain explicitly missing",
            "grouping": "one row per independent release gate",
            "evidence_class": "governance audit",
            "proves": "the current recorded release decision for each gate",
            "does_not_prove": "model, deployment, operator, or climate-impact performance",
        },
    }
    return metadata[name]


def _save(figure: plt.Figure, name: str) -> Path:
    path = FIGURE_DIR / name
    figure.savefig(path, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(figure)
    receipt = {
        "schema_version": "1.0",
        "figure": str(path.relative_to(ROOT)),
        "figure_sha256": _sha256(path),
        "code_path": str(Path(__file__).resolve().relative_to(ROOT)),
        "code_sha256": _sha256(Path(__file__).resolve()),
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "random_seed": None,
        **_figure_provenance(name),
    }
    receipt_path = FIGURE_RECEIPT_DIR / f"{Path(name).stem}.json"
    receipt_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def build_proxy_scatter() -> Path:
    frame = pd.read_csv(PROCESSED / "potability_model_table.csv")
    colors = np.where(frame["potable_proxy"].eq(1), BLUE, GOLD)
    figure, axes = plt.subplots(1, 2, figsize=(10.2, 4.25), constrained_layout=True)
    panels = (
        ("ph", "hardness", "pH", "Hardness (source units)"),
        (
            "turbidity",
            "trihalomethanes",
            "Turbidity (source units)",
            "Trihalomethanes (source units)",
        ),
    )
    for axis, (x_name, y_name, x_label, y_label) in zip(axes, panels, strict=True):
        valid = frame[[x_name, y_name]].notna().all(axis=1)
        axis.scatter(
            frame.loc[valid, x_name],
            frame.loc[valid, y_name],
            c=colors[valid],
            s=10,
            alpha=0.36,
            linewidths=0,
            rasterized=True,
        )
        axis.set_xlabel(x_label)
        axis.set_ylabel(y_label)
        axis.set_title(f"{x_label} vs {y_label} (n={int(valid.sum()):,})", loc="left")
        axis.grid(True, alpha=0.7)
    legend = [
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor=GOLD,
            markersize=6,
            label="Proxy label 0",
        ),
        plt.Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor=BLUE,
            markersize=6,
            label="Proxy label 1",
        ),
    ]
    axes[0].legend(handles=legend, loc="upper right", frameon=True, fontsize=8)
    figure.suptitle(
        "Exploratory Water Potability proxy: overlapping feature space",
        x=0.02,
        y=1.04,
        ha="left",
        fontsize=15,
        fontweight="bold",
        color=INK,
    )
    figure.text(
        0.02,
        -0.04,
        "Source: prepared Kaggle proxy table (3,276 rows). Units, sites, times, methods and label adjudication are absent; this is EDA, not deployment evidence.",
        fontsize=8,
        color=SLATE,
    )
    return _save(figure, "water_quality_proxy_scatter.png")


def build_audit_dashboard() -> Path:
    missing = pd.read_csv(REPORTS / "missingness.csv").sort_values(
        "missing_percent", ascending=True
    )
    metrics = pd.read_csv(REPORTS / "baseline_metrics.csv")
    figure, axes = plt.subplots(1, 2, figsize=(10.2, 4.5), constrained_layout=True)

    axes[0].barh(
        missing["feature"].str.replace("_", " "),
        missing["missing_percent"],
        color=[CORAL if value > 0 else MINT for value in missing["missing_percent"]],
    )
    axes[0].set_xlabel("Missing values (%)")
    axes[0].set_title("A. Missingness is concentrated", loc="left")
    axes[0].grid(axis="x")
    axes[0].set_xlim(0, max(25, float(missing["missing_percent"].max()) + 3))
    for index, value in enumerate(missing["missing_percent"]):
        if value > 0:
            axes[0].text(value + 0.4, index, f"{value:.1f}%", va="center", fontsize=8)

    metric_names = ["average_precision", "roc_auc", "balanced_accuracy"]
    display_names = ["Average precision", "ROC AUC", "Balanced accuracy"]
    x = np.arange(len(metrics))
    width = 0.23
    for offset, (column, label, color) in enumerate(
        zip(metric_names, display_names, (GREEN, BLUE, GOLD), strict=True)
    ):
        axes[1].bar(
            x + (offset - 1) * width, metrics[column], width, label=label, color=color
        )
    axes[1].axhline(
        float(metrics["positive_prevalence"].iloc[0]),
        color=CORAL,
        linestyle="--",
        linewidth=1.2,
        label="Positive prevalence",
    )
    labels = {
        "hist_gradient_boosting": "Histogram\ngradient boost",
        "logistic_regression": "Logistic\nregression",
        "prevalence_dummy": "Prevalence\ndummy",
    }
    axes[1].set_xticks(x, [labels[value] for value in metrics["model"]])
    axes[1].set_ylim(0, 1)
    axes[1].set_ylabel("Five-fold row-stratified score")
    axes[1].set_title("B. Exploratory baselines are modest", loc="left")
    axes[1].grid(axis="y")
    axes[1].legend(frameon=False, fontsize=7, loc="upper right")

    figure.suptitle(
        "Data audit: useful for pipeline learning, blocked for release",
        x=0.02,
        y=1.05,
        ha="left",
        fontsize=15,
        fontweight="bold",
        color=INK,
    )
    figure.text(
        0.02,
        -0.045,
        "Scores are deterministic five-fold row-stratified diagnostics. They cannot establish geographic transfer because site, time, units and methods are missing.",
        fontsize=8,
        color=SLATE,
    )
    return _save(figure, "water_quality_audit_dashboard.png")


def build_dataset_scope() -> Path:
    decisions = pd.read_csv(REPORTS / "dataset_decisions.csv")
    categories = []
    for decision in decisions["decision"].str.lower():
        if "exploratory" in decision:
            categories.append(("Explore only", GOLD))
        elif "exclude" in decision or "separate" in decision:
            categories.append(("Separate / exclude", CORAL))
        else:
            categories.append(("Audit before use", BLUE))

    figure, axis = plt.subplots(figsize=(10.2, 5.2), constrained_layout=True)
    axis.set_xlim(0, 1)
    axis.set_ylim(-0.8, len(decisions) - 0.2)
    axis.axis("off")
    for row, (_, item) in enumerate(decisions.iterrows()):
        y = len(decisions) - 1 - row
        label, color = categories[row]
        axis.add_patch(
            plt.Rectangle((0.0, y - 0.34), 0.19, 0.68, color=color, alpha=0.95)
        )
        axis.text(
            0.095,
            y,
            label,
            ha="center",
            va="center",
            color="white",
            fontsize=8,
            fontweight="bold",
        )
        axis.text(
            0.215,
            y + 0.13,
            item["dataset"],
            ha="left",
            va="center",
            fontsize=9,
            fontweight="bold",
        )
        reason = "\n".join(textwrap.wrap(str(item["reason"]), width=86))
        axis.text(
            0.215, y - 0.14, reason, ha="left", va="center", fontsize=7.4, color=SLATE
        )
        axis.plot([0, 1], [y - 0.43, y - 0.43], color=MINT, linewidth=0.8)
    axis.set_title(
        "Dataset portfolio: different sources answer different questions",
        loc="left",
        fontsize=15,
        fontweight="bold",
        color=INK,
        pad=12,
    )
    figure.text(
        0.01,
        -0.025,
        "Source: versioned HydroShield dataset-decision report. No excluded or separate dataset is merged into the water-risk target.",
        fontsize=8,
        color=SLATE,
    )
    return _save(figure, "dataset_scope_decisions.png")


def build_data_lifecycle() -> Path:
    """Render the compact data-to-outcome lifecycle used in all three papers."""
    figure, axis = plt.subplots(figsize=(10.2, 4.6), constrained_layout=True)
    axis.set_xlim(0, 10)
    axis.set_ylim(0, 5)
    axis.axis("off")

    nodes = (
        (0.25, 3.15, 1.65, 0.95, "Authorize", "Scope + inventory\ncompute + retention", GREEN),
        (2.25, 3.15, 1.65, 0.95, "Preserve", "Immutable raw\nSHA-256 + quarantine", BLUE),
        (4.25, 3.15, 1.65, 0.95, "Prepare", "Source tables\nfrozen groups + splits", GREEN),
        (6.25, 3.15, 1.65, 0.95, "Evaluate", "Local replay\ncase endpoint", BLUE),
        (8.25, 3.15, 1.5, 0.95, "Measure", "Pilot metrics\naccessible graphs", GREEN),
        (4.25, 0.85, 1.65, 0.95, "Optional GPU", "Kaggle vision only\nwhen justified", GOLD),
        (6.25, 0.85, 1.65, 0.95, "Promote", "Hashes + parity\n8 GB Mac gate", GOLD),
    )
    for x, y, width, height, title, detail, color in nodes:
        axis.add_patch(
            FancyBboxPatch(
                (x, y),
                width,
                height,
                boxstyle="round,pad=0.04,rounding_size=0.08",
                facecolor="white",
                edgecolor=color,
                linewidth=1.8,
            )
        )
        axis.text(
            x + width / 2,
            y + 0.65,
            title,
            ha="center",
            va="center",
            color=color,
            fontweight="bold",
            fontsize=10,
        )
        axis.text(
            x + width / 2,
            y + 0.27,
            detail,
            ha="center",
            va="center",
            color=SLATE,
            fontsize=7.5,
        )

    def arrow(start: tuple[float, float], end: tuple[float, float], color: str = SLATE):
        axis.annotate(
            "",
            xy=end,
            xytext=start,
            arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.4},
        )

    arrow((1.9, 3.62), (2.25, 3.62))
    arrow((3.9, 3.62), (4.25, 3.62))
    arrow((5.9, 3.62), (6.25, 3.62))
    arrow((7.9, 3.62), (8.25, 3.62))
    arrow((5.08, 3.15), (5.08, 1.8), GOLD)
    arrow((5.9, 1.32), (6.25, 1.32), GOLD)
    arrow((7.08, 1.8), (7.08, 3.15), GOLD)

    axis.text(
        5.22,
        2.45,
        "only public, sanitized or\nexplicitly authorized data",
        ha="left",
        va="center",
        fontsize=7.2,
        color=GOLD,
    )
    axis.set_title(
        "HydroShield data engineering is the critical path",
        loc="left",
        fontsize=15,
        fontweight="bold",
        color=INK,
        pad=10,
    )
    figure.text(
        0.01,
        -0.02,
        "The optional Kaggle GPU branch returns to local promotion. TPU is deferred; metrics and graphs use frozen audit tables, not notebook state.",
        fontsize=8,
        color=SLATE,
    )
    return _save(figure, "data_to_metrics_lifecycle.png")


def build_satellite_context_contract() -> Path:
    """Render the public-satellite sources, equations, ablation and claim ceiling."""
    figure, axis = plt.subplots(figsize=(10.2, 5.2), constrained_layout=True)
    axis.set_xlim(0, 10.2)
    axis.set_ylim(0, 5.4)
    axis.axis("off")

    sources = (
        (0.2, 3.55, "GPM IMERG", "rain rate + time grid", BLUE),
        (0.2, 2.35, "Sentinel-1 RTC", "radar water context", GREEN),
        (0.2, 1.15, "Sentinel-2 L2A", "surface reflectance", GOLD),
    )
    equations = (
        (2.65, 3.55, "Accumulation", "P = Σ rate × duration\ncoverage + robust anomaly", BLUE),
        (2.65, 2.35, "Water fraction", "quality mask + frozen τ\nchange from baseline", GREEN),
        (2.65, 1.15, "NDWI / MNDWI", "(G−NIR)/(G+NIR)\n(G−SWIR)/(G+SWIR)", GOLD),
    )
    for x, y, title, detail, color in (*sources, *equations):
        axis.add_patch(
            FancyBboxPatch(
                (x, y),
                2.1,
                0.82,
                boxstyle="round,pad=0.04,rounding_size=0.06",
                facecolor="white",
                edgecolor=color,
                linewidth=1.8,
            )
        )
        axis.text(x + 1.05, y + 0.56, title, ha="center", va="center", color=color, fontweight="bold")
        axis.text(x + 1.05, y + 0.25, detail, ha="center", va="center", color=SLATE, fontsize=7.6)

    for y in (3.96, 2.76, 1.56):
        axis.annotate("", xy=(2.65, y), xytext=(2.3, y), arrowprops={"arrowstyle": "-|>", "color": SLATE, "lw": 1.3})

    axis.add_patch(
        FancyBboxPatch(
            (5.15, 1.15), 2.12, 3.22,
            boxstyle="round,pad=0.05,rounding_size=0.08",
            facecolor=PALE, edgecolor=GREEN, linewidth=2.0,
        )
    )
    axis.text(6.21, 4.02, "ONE TRACEABLE CONTEXT", ha="center", va="center", color=GREEN, fontweight="bold", fontsize=9)
    axis.text(
        6.21, 2.85,
        "STAC/source item + asset\nAOI + UTC window\nprocessing revision\nCRS + resolution\nquality + valid fraction\nspatial-temporal group",
        ha="center", va="center", color=INK, fontsize=8.2, linespacing=1.45,
    )
    axis.text(6.21, 1.6, "optical/radar gap → review", ha="center", va="center", color=CORAL, fontweight="bold", fontsize=8.3)
    for y in (3.96, 2.76, 1.56):
        axis.annotate("", xy=(5.15, 2.76), xytext=(4.75, y), arrowprops={"arrowstyle": "-|>", "color": SLATE, "lw": 1.1})

    axis.add_patch(
        FancyBboxPatch(
            (7.75, 2.62), 2.15, 1.75,
            boxstyle="round,pad=0.05,rounding_size=0.08",
            facecolor="white", edgecolor=BLUE, linewidth=2.0,
        )
    )
    axis.text(8.825, 4.02, "PAIRED ABLATION", ha="center", va="center", color=BLUE, fontweight="bold", fontsize=9)
    axis.text(8.825, 3.45, "same cases\ncontext hidden vs shown", ha="center", va="center", color=INK, fontsize=8.5)
    axis.text(8.825, 2.92, "routing + evidence completeness\nthen product outcomes", ha="center", va="center", color=SLATE, fontsize=7.7)
    axis.annotate("", xy=(7.75, 3.5), xytext=(7.27, 3.5), arrowprops={"arrowstyle": "-|>", "color": SLATE, "lw": 1.3})

    axis.add_patch(
        FancyBboxPatch(
            (7.75, 1.15), 2.15, 1.05,
            boxstyle="round,pad=0.05,rounding_size=0.08",
            facecolor="#FFF4F2", edgecolor=CORAL, linewidth=1.8,
        )
    )
    axis.text(8.825, 1.82, "CLAIM CEILING", ha="center", va="center", color=CORAL, fontweight="bold", fontsize=9)
    axis.text(8.825, 1.47, "climate context only\nnever contamination confirmation", ha="center", va="center", color=INK, fontsize=7.8)

    axis.set_title(
        "Core satellite context: real Sentinel run exists; product value is not yet measured",
        loc="left", fontsize=14, fontweight="bold", color=INK, pad=12,
    )
    figure.text(
        0.02, 0.015,
        "Current evidence: bounded real Sentinel-1/2 clips and a cleaning receipt; GPM metadata only. Missing: calibrated thresholds, event ground truth and operator ablation.",
        fontsize=8, color=SLATE,
    )
    return _save(figure, "satellite_context_contract.png")


def build_evidence_ledger() -> Path:
    """Contrast local implementation proof with missing target and field proof."""
    receipt = json.loads(IMPLEMENTATION_RECEIPT.read_text(encoding="utf-8"))
    readiness = json.loads((REPORTS / "readiness.json").read_text(encoding="utf-8"))
    metrics = pd.read_csv(REPORTS / "baseline_metrics.csv").set_index("model")
    baseline = metrics.loc["hist_gradient_boosting"]

    figure, axis = plt.subplots(figsize=(10.2, 5.0), constrained_layout=True)
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")

    panels = (
        {
            "x": 0.015,
            "color": GREEN,
            "title": "IMPLEMENTED + FIXTURE-TESTED",
            "headline": f'{receipt["tests_passed"]}/{receipt["tests_collected"]} tests pass',
            "detail": (
                f'{receipt["test_modules"]} modules\n'
                "Contracts, gates, metrics, API,\n"
                "failure paths and model utilities"
            ),
            "ceiling": "PROVES: declared local behavior\nDOES NOT PROVE: real data or model accuracy",
        },
        {
            "x": 0.345,
            "color": GOLD,
            "title": "EXPLORATORY PROXY RESULT",
            "headline": f'{readiness["rows"]:,} public rows',
            "detail": (
                f'5-fold AP {baseline["average_precision"]:.3f}\n'
                f'ROC-AUC {baseline["roc_auc"]:.3f} | sensitivity {baseline["sensitivity"]:.3f}\n'
                "No site, time, units, methods or groups"
            ),
            "ceiling": "PROVES: pipeline can execute\nDOES NOT PROVE: target-site transfer",
        },
        {
            "x": 0.675,
            "color": CORAL,
            "title": "TARGET + FIELD EVIDENCE",
            "headline": "0 accepted receipts",
            "detail": (
                "No private target data, authorization or holdout\n"
                "No trained target model or Mac benchmark\n"
                "No approved RAG corpus or pilot outcomes"
            ),
            "ceiling": "DECISION: research only\nNO model, deployment or impact claim",
        },
    )

    for panel in panels:
        x = panel["x"]
        color = panel["color"]
        axis.add_patch(
            FancyBboxPatch(
                (x, 0.12),
                0.31,
                0.72,
                boxstyle="round,pad=0.012,rounding_size=0.02",
                facecolor="white",
                edgecolor=color,
                linewidth=2.2,
            )
        )
        axis.add_patch(plt.Rectangle((x, 0.72), 0.31, 0.12, color=color))
        axis.text(
            x + 0.155,
            0.78,
            panel["title"],
            ha="center",
            va="center",
            color="white",
            fontsize=8.5,
            fontweight="bold",
        )
        axis.text(
            x + 0.155,
            0.62,
            panel["headline"],
            ha="center",
            va="center",
            color=color,
            fontsize=16,
            fontweight="bold",
        )
        axis.text(
            x + 0.155,
            0.47,
            panel["detail"],
            ha="center",
            va="center",
            color=SLATE,
            fontsize=8.5,
            linespacing=1.35,
        )
        axis.plot([x + 0.03, x + 0.28], [0.31, 0.31], color=GRAY, linewidth=1.2)
        axis.text(
            x + 0.155,
            0.22,
            panel["ceiling"],
            ha="center",
            va="center",
            color=INK,
            fontsize=8,
            fontweight="bold",
            linespacing=1.35,
        )

    axis.set_title(
        "Evidence ledger: implementation is not validation",
        loc="left",
        fontsize=15,
        fontweight="bold",
        color=INK,
        pad=12,
    )
    figure.text(
        0.015,
        0.015,
        "Receipt scope: evidence available to the thesis packet on 2026-11-27. The three columns are different evidence classes, not a maturity percentage.",
        fontsize=8,
        color=SLATE,
    )
    return _save(figure, "implementation_evidence_ledger.png")


def build_release_gate_matrix() -> Path:
    """Show why fixture-tested code cannot unlock a utility pilot."""
    config = yaml.safe_load(EVIDENCE_CONFIG.read_text(encoding="utf-8"))
    gates = config["release_gates"]
    state_style = {
        "missing": (CORAL, "MISSING"),
        "partial": (GOLD, "PARTIAL"),
        "evidenced": (GREEN, "EVIDENCED"),
    }

    figure, axis = plt.subplots(figsize=(10.2, 5.4), constrained_layout=True)
    axis.set_xlim(0, 1)
    axis.set_ylim(-0.6, len(gates) + 0.85)
    axis.axis("off")

    axis.text(0.015, len(gates) + 0.38, "STATUS", fontsize=8, fontweight="bold", color=SLATE)
    axis.text(0.17, len(gates) + 0.38, "RELEASE GATE", fontsize=8, fontweight="bold", color=SLATE)
    axis.text(0.45, len(gates) + 0.38, "CURRENT EVIDENCE", fontsize=8, fontweight="bold", color=SLATE)
    axis.text(0.75, len(gates) + 0.38, "CURRENT DECISION", fontsize=8, fontweight="bold", color=SLATE)

    for row, gate in enumerate(gates):
        y = len(gates) - 1 - row
        color, state_label = state_style[gate["state"]]
        axis.add_patch(
            FancyBboxPatch(
                (0.015, y - 0.29),
                0.125,
                0.58,
                boxstyle="round,pad=0.01,rounding_size=0.02",
                facecolor=color,
                edgecolor=color,
            )
        )
        axis.text(
            0.0775,
            y,
            state_label,
            ha="center",
            va="center",
            fontsize=8,
            fontweight="bold",
            color="white",
        )
        axis.text(0.17, y, gate["gate"], va="center", fontsize=9, fontweight="bold", color=INK)
        axis.text(
            0.45,
            y,
            "\n".join(textwrap.wrap(gate["current_evidence"], width=31)),
            va="center",
            fontsize=8.2,
            color=SLATE,
        )
        axis.text(
            0.75,
            y,
            "\n".join(textwrap.wrap(gate["release_decision"], width=25)),
            va="center",
            fontsize=8.2,
            fontweight="bold",
            color=color,
        )
        axis.plot([0.015, 0.985], [y - 0.42, y - 0.42], color=GRAY, linewidth=0.9)

    axis.set_title(
        "Release-gate audit: code can exist while the product remains unproven",
        loc="left",
        fontsize=15,
        fontweight="bold",
        color=INK,
        pad=12,
    )
    figure.text(
        0.015,
        0.015,
        "No gate is inferred from a passing unit test. Each gate needs its own authorized, revision-bound receipt before a shadow pilot.",
        fontsize=8,
        color=SLATE,
    )
    return _save(figure, "release_gate_evidence_matrix.png")


def main() -> None:
    _setup()
    for builder in (
        build_dataset_scope,
        build_proxy_scatter,
        build_audit_dashboard,
        build_data_lifecycle,
        build_satellite_context_contract,
        build_evidence_ledger,
        build_release_gate_matrix,
    ):
        path = builder()
        print(f"built {path.relative_to(ROOT)}")
    receipts = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(FIGURE_RECEIPT_DIR.glob("*.json"))
    ]
    manifest_path = ROOT / "docs" / "research" / "evidence" / "figure_provenance_manifest.json"
    manifest_path.write_text(
        json.dumps({"schema_version": "1.0", "figures": receipts}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"built {manifest_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
