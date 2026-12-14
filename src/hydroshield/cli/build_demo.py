"""Bundle the local HydroShield demo with its frozen evidence and no remote assets."""

from __future__ import annotations

import argparse
from datetime import datetime
from html import escape
import json
import re
from hashlib import sha256
from pathlib import Path

from hydroshield.public_indicator_receipt import read_public_snapshot

SCRIPT_TAG = re.compile(r'  <script defer src="([a-z-]+\.js)"></script>\n')
STYLESHEET = '  <link rel="stylesheet" href="styles.css">'
COLMSLIE_INDICATOR_SHA256 = "3f0086593584e6d6240bd4f2167b6cba7a943335b5b954e7cc53202398ef4c8d"
FORMATTER_CHALLENGE_SHA256 = "6f9e965b0b1563bb5d7fbb097edc86c87a9bc1b8a42f8604f4697d897db9d768"
FORMATTER_DISPLAY_SHA256 = "fdd097ef346cd0edf7c2b3e463a9e2af3781502a7e4d1a8025d8f576ccd061d7"
FORMATTER_ADAPTER_SHA256 = "6d3ed1c95a7414adf060b1921224099de0a25812cfd4b7ae64456e5b6274656f"
CAMERA_REFERENCE_SHA256 = "83961efdcc095e67088e85858c41184ad3866ed33f343281460ab74bb785dd92"
CAMERA_REQUIREMENTS = "          <details>\n            <summary>Camera API requirements</summary>"
PUBLIC_INDICATORS_INSERTION = "<!-- Public indicator overview -->"
FORECAST_COMPARISON_INSERTION = "<!-- Public forecast comparison -->"
CSP = (
    '  <meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
    "script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; frame-src 'self'; "
    "base-uri 'none'; form-action 'none'\">\n"
)


def indicator_data(receipt: Path) -> str:
    from hydroshield.cli.replay_intake import COLMSLIE_SHA256

    evidence = json.loads(receipt.read_text(encoding="utf-8"))
    checks = evidence["colmslie_review_checks"]
    if (
        evidence["source_sha256"]["colmslie"] != COLMSLIE_SHA256
        or checks["unit"] != "FNU"
        or [cadence["duration_minutes"] for cadence in checks["cadences"]] != [30, 120]
        or any(not cadence["windows"] for cadence in checks["cadences"])
    ):
        raise ValueError("indicator receipt must contain the pinned Colmslie cadence replay")
    packet = {
        "threshold": evidence["colmslie_threshold_fnu"],
        "unit": checks["unit"],
        "cadences": checks["cadences"],
    }
    encoded = json.dumps(packet, separators=(",", ":"), sort_keys=True, allow_nan=False)
    if sha256(encoded.encode("utf-8")).hexdigest() != COLMSLIE_INDICATOR_SHA256:
        raise ValueError("indicator receipt readings differ from the pinned public replay")
    escaped = encoded.replace("<", "\\u003c")
    return f'<script type="application/json" id="colmslie-indicator-data">{escaped}</script>\n'


def formatter_status(receipt: Path) -> str:
    result = json.loads(receipt.read_text(encoding="utf-8"))
    counts = result["arms"]["saved_rank8_lora"]["overall"]
    packet = {
        key: counts[key] for key in ("supported", "correct_with_schema", "out_of_scope", "out_of_scope_valid_reply")
    }
    packet["training_completed_at_utc"] = result["training_completed_at_utc"]
    encoded = json.dumps(packet, separators=(",", ":"), sort_keys=True, allow_nan=False)
    if (
        result["challenge_sha256"] != FORMATTER_CHALLENGE_SHA256
        or result["artifact_sha256"]["adapter"] != FORMATTER_ADAPTER_SHA256
        or sha256(encoded.encode("utf-8")).hexdigest() != FORMATTER_DISPLAY_SHA256
    ):
        raise ValueError("formatter status requires the pinned wording audit and adapter")
    return f"""<template id="formatter-card-template">
  <article class="stat" aria-labelledby="formatter-card-label">
    <span class="stat-name" id="formatter-card-label">Observation formatter</span>
    <strong>Research only</strong>
    <span>SmolLM2 with rank-8 LoRA · training date unrecorded</span>
    <span>{packet["correct_with_schema"]}/{packet["supported"]} supported prompts correct with valid JSON</span>
    <span>{packet["out_of_scope_valid_reply"]}/{packet["out_of_scope"]} out-of-scope prompts received a category</span>
  </article>
</template>
<script>
(() => {{
  const camera = document.getElementById("summary-model-status").closest(".stat");
  const formatter = document.getElementById("formatter-card-template").content.cloneNode(true);
  camera.parentElement.prepend(camera, formatter);
  document.getElementById("summary-pilot-status").closest(".stat").style.gridColumn = "1 / -1";
}})();
</script>
"""


def camera_reference(receipt: Path) -> str:
    raw = receipt.read_bytes()
    if sha256(raw).hexdigest() != CAMERA_REFERENCE_SHA256:
        raise ValueError("camera reference requires the pinned Photi-LakeIce benchmark receipt")
    data = json.loads(raw)
    cohort = data["pooled"]
    model = cohort["rules"]["model"]
    all_water = cohort["rules"]["all_water"]
    evaluated = datetime.fromisoformat(data["evaluated_at_utc"]).date().isoformat()
    return f"""          <details id="flood-camera-reference">
            <summary>Published checkpoint benchmark</summary>
            <p class="muted">NVIDIA SegFormer-B0 ADE20K on Photi-LakeIce. Evaluated {cohort["scored_frames"]:,} frames on {evaluated}.</p>
            <dl class="setting-list">
              <div><dt>Water IoU</dt><dd>{model["water_iou"]:.1%}</dd></div>
              <div><dt>Water recall</dt><dd>{model["water_recall"]:.1%}</dd></div>
              <div><dt>Dry frames with any predicted water</dt><dd>{model["dry_false_positive_frames"]:,}/{model["dry_frames"]:,} ({model["dry_scene_false_positive_rate"]:.1%})</dd></div>
            </dl>
            <p class="muted">The all-water rule reached {all_water["water_iou"]:.1%} IoU and marked every dry frame as water. This research benchmark uses repeated ice and snow scenes at one alpine lake. Target-camera measurements require separate validation.</p>
          </details>
"""


def public_indicators_panel(packet: dict) -> str:
    from hydroshield.cli.public_indicator_charts import render_buoy_transfer, render_charts, render_field_transfer

    study = ""
    charts = ""
    if packet["schema_version"] in (2, 3, 4, 5):
        study = render_buoy_transfer(packet["buoy_transfer"]) + render_field_transfer(packet["field_transfer"])
        charts = render_charts(packet["native_replay"])
    if packet["schema_version"] in (3, 4, 5):
        from hydroshield.cli.rise_cards import render_rise_cards

        study = (
            render_rise_cards(packet.get("external_rise", packet["rise_study"]))
            + '<details id="archived-models"><summary>Earlier Queensland and Lake Erie models</summary>'
            + study
            + "</details>"
        )
    if packet["schema_version"] in (4, 5):
        study = (
            '<div class="arrange-replay"><button class="button subtle" data-nav="turbidity">'
            "Replay both stations</button> · Frozen Empire Waterway models on a second estuary</div>" + study
        )
    cards = packet["indicators"]
    focus = next(card for card in cards if card["id"] == packet["advisory"]["focus"])
    indicators = []
    for card in cards:
        observations = "".join(f"<li>{escape(value)}</li>" for value in card["observations"])
        indicators.append(f"""\
            <article class="stat">
              <span class="stat-name">{escape(card["title"])}</span>
              <strong>{escape(card["primary_value"])}</strong>
              <span>{escape(card["scope"])} · {escape(card["window"])}</span>
              <span>{escape(card["status"])}</span>
              <details>
                <summary>Coverage and limits</summary>
                <ul>{observations}</ul>
                <p>{escape(card["limit"])}</p>
              </details>
            </article>""")
    formatter = packet["fine_tuning"]
    return f"""\
        <section class="panel stacked" aria-labelledby="public-indicators-heading" id="public-indicators">
          <div class="panel-heading">
            <h2 id="public-indicators-heading">Public research indicators</h2>
            <span class="pill amber">Independent review</span>
          </div>
          <p class="muted">Historical evidence from separate study areas and periods.</p>
          <div class="metrics evidence-metrics">
{chr(10).join(indicators)}
          </div>
          {study}{charts}
          <p><b>Next review · {escape(focus["title"])}</b><br>{escape(focus["next_action"])}</p>
          <details>
            <summary>Observation formatter and advisory status</summary>
            <p>{escape(formatter["title"])} · {escape(formatter["primary_value"])}. {escape(formatter["limit"])}</p>
            <p>Review focus uses the local default. OpenRouter response handling was exercised with a fixture.</p>
          </details>
        </section>
"""


def build_demo(
    source: Path,
    *,
    indicator_receipt: Path | None = None,
    formatter_receipt: Path | None = None,
    camera_reference_receipt: Path | None = None,
    public_indicator_receipt: Path | None = None,
    station_replay: Path | None = None,
    shared_summary: Path | None = None,
) -> str:
    page = (source / "index.html").read_text(encoding="utf-8")
    scripts = SCRIPT_TAG.findall(page)
    if "satellite-receipt.js" not in scripts or page.count(STYLESHEET) != 1:
        raise ValueError("demo is missing its receipt or stylesheet")
    page = SCRIPT_TAG.sub("", page)
    if "<script" in page or page.count("  <title>") != 1 or page.count("</body>") != 1:
        raise ValueError("demo template contains an unsupported script or document structure")
    css = (source / "styles.css").read_text(encoding="utf-8")
    packet = None
    if public_indicator_receipt is not None:
        packet, file_sha = read_public_snapshot(public_indicator_receipt)
    capacity = None
    if shared_summary is not None:
        from hydroshield.shared_receipt import shared_payload

        if station_replay is None or packet is None:
            raise ValueError("The shared review comparison needs the verified station replay and parent")
        from hydroshield.cli.timing_panel import upstream_comparison

        capacity = shared_payload(shared_summary, packet)
        capacity["upstream_check"] = upstream_comparison(shared_summary.with_name("upstream.csv"))
    blocks = []
    for name in scripts:
        script = (source / name).read_text(encoding="utf-8")
        if name == "agent-contract.js" and packet and packet["schema_version"] == 5:
            from hydroshield.cli.timing_panel import revision_check

            script = revision_check(script, packet, file_sha, capacity)
        if "</script" in script.lower():
            raise ValueError(f"{name} cannot be embedded as inline JavaScript")
        blocks.append(f"<script>\n{script}\n</script>\n")
    if indicator_receipt is not None:
        blocks.append(indicator_data(indicator_receipt))
        blocks.append(Path(__file__).with_name("public_gauge.html").read_text(encoding="utf-8"))
        blocks.append(Path(__file__).with_name("indicator_replay.html").read_text(encoding="utf-8"))
    if formatter_receipt is not None:
        blocks.append(formatter_status(formatter_receipt))
    if camera_reference_receipt is not None:
        if page.count(CAMERA_REQUIREMENTS) != 1:
            raise ValueError("demo is missing the camera model evidence section")
        reference = camera_reference(camera_reference_receipt)
        page = page.replace(CAMERA_REQUIREMENTS, reference + CAMERA_REQUIREMENTS, 1)
    if station_replay is not None and public_indicator_receipt is None:
        raise ValueError("The station replay needs its indicator packet")
    if packet is not None:
        if (packet["schema_version"] in (4, 5)) != (station_replay is not None):
            raise ValueError("Supply the station replay together with the version 4 or 5 indicator packet")
        if station_replay is not None:
            from hydroshield.cli.station_packet import explorer

            view, javascript = explorer(packet, station_replay)
            nav = '<button data-nav="indicators">Overview</button>'
            if page.count(nav) != 1 or page.count("</main>") != 1:
                raise ValueError("Missing station replay navigation")
            buttons = '<button data-nav="turbidity">Turbidity replay</button>'
            if packet["schema_version"] == 5:
                from hydroshield.cli.timing_panel import timing_panel

                timing, timing_js, overview = timing_panel(packet)
                if page.count(FORECAST_COMPARISON_INSERTION) != 1:
                    raise ValueError("Missing public forecast comparison location")
                buttons += '<button data-nav="timing">Review timing</button>'
                if capacity is not None:
                    from hydroshield.cli.timing_panel import shared_panel

                    timing, timing_js, overview = shared_panel(timing, timing_js, overview, capacity)
                    buttons += '<button data-nav="capacity">One daily review</button>'
                page = page.replace(FORECAST_COMPARISON_INSERTION, overview.strip(), 1)
                view += timing
                javascript += timing_js
            page = page.replace(nav, nav + buttons)
            end = '<footer class="workspace-footer">' if capacity else "</main>"
            if page.count(end) != 1:
                raise ValueError("Missing dashboard footer")
            page = page.replace(end, view + end)
            blocks.append(javascript)
        if page.count(PUBLIC_INDICATORS_INSERTION) != 1:
            raise ValueError("demo is missing the indicator overview")
        if packet["schema_version"] == 5:
            anchor = '<details class="panel overview-research" id="overview-research">'
            if page.count(anchor) != 1:
                raise ValueError("Expected one research disclosure after the intake queue")
            tour = Path(__file__).with_name("pipeline_tour.html")
            page = page.replace(anchor, tour.read_text(encoding="utf-8").strip() + "\n        " + anchor)
            css += "\n" + tour.with_suffix(".css").read_text(encoding="utf-8")
            script = tour.with_suffix(".js").read_text(encoding="utf-8")
            if "</script" in script.lower():
                raise ValueError("Invalid walkthrough script")
            blocks.append(f"<script>\n{script}\n</script>\n")
        public_panel = public_indicators_panel(packet)
        page = page.replace(PUBLIC_INDICATORS_INSERTION, public_panel.strip(), 1)
    page = page.replace("  <title>", CSP + "  <title>", 1)
    page = page.replace(STYLESHEET, f"<style>\n{css}</style>", 1)
    return page.replace("</body>", "".join(blocks) + "</body>", 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("outputs", type=Path, nargs="+")
    parser.add_argument("--indicator-receipt", type=Path, help="include the audited Colmslie cadence replay")
    parser.add_argument("--formatter-receipt", type=Path, help="include the pinned offline formatter audit")
    parser.add_argument(
        "--camera-reference-receipt", type=Path, help="include the pinned published camera benchmark"
    )
    parser.add_argument("--public-indicator-receipt", type=Path, help="include the pinned public evidence packet")
    parser.add_argument("--station-replay", type=Path, help="include the verified two-site replay")
    parser.add_argument("--shared-summary", type=Path, help="include the pinned daily review comparison")
    args = parser.parse_args()
    result = build_demo(
        args.source,
        indicator_receipt=args.indicator_receipt,
        formatter_receipt=args.formatter_receipt,
        camera_reference_receipt=args.camera_reference_receipt,
        public_indicator_receipt=args.public_indicator_receipt,
        station_replay=args.station_replay,
        shared_summary=args.shared_summary,
    )
    for path in args.outputs:
        path.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
