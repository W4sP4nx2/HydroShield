"""Dashboard fragments built from the same immutable study as the indicator service."""

from pathlib import Path
import json


def revision_check(script, packet, sha, capacity=None):
    """Show publication and study identity as separate facts on the existing contract card."""
    marker = "    panel.interface.replaceChildren(...rows.map"
    if script.count(marker) != 1:
        raise ValueError("Agent card renderer changed")
    helper = Path(__file__).with_name("study_revision.js").read_text()
    helper = (
        helper.replace("__VERSION__", str(packet["schema_version"]))
        .replace("__EVIDENCE__", packet["evidence_sha256"])
        .replace("__RECEIPT__", sha)
    )
    if capacity is not None:
        check = Path(__file__).with_name("capacity_revision.js").read_text()
        helper += check.replace("__SHARED__", capacity["summary_sha256"])
    return script.replace(marker, helper + "\n" + marker)


def timing_panel(packet):
    review = packet["review_timing"]
    data = {"stations": [], "upstream": review["upstream"]}
    for key, name in (("external_rise", "Hackberry Bay"), ("rise_study", "Empire Waterway")):
        site = packet[key]
        inputs = [site["forecasts"][h] for h in ("30", "120")]
        data["stations"].append(
            {
                "name": name,
                "id": site["station_id"],
                "start": site["first_utc"][:10],
                "end": site["last_utc"][:10],
                "fit": inputs[0]["trained_at_utc"][:10],
                "count": site["approved"],
                "reachable": [s["eligible_crossings"] for s in inputs],
                "timing": review["stations"][site["station_id"]],
            }
        )
    markup = Path(__file__).with_name("review_timing.html").read_text()
    script = Path(__file__).with_name("review_timing.js").read_text()
    if "</script" in script.lower():
        raise ValueError("Unexpected script boundary")
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    js = f'<script type="application/json" id="timing-data">{payload}</script>\n<script>{script}</script>\n'
    station = data["stations"][0]
    pieces = []
    for n, h in enumerate(("30", "120")):
        result = station["timing"]["monthly"][h]
        model = result["lora"]["useful"][0]
        current = result["current"]["useful"][0]
        pieces.append(
            f'<div><span class="muted">{"30 min" if n == 0 else "2 hours"} · {result["reviews_each"]} reviews each</span>'
            f"<b>{model} LoRA <small>vs</small> {current} current FNU</b></div>"
        )
    overview = f"""<section class="panel study-focus" aria-label="Forecast comparison at equal workload">
        <div><span class="eyebrow">HACKBERRY BAY · 2025</span><h2>Rises detected at equal workload</h2>
        <span class="muted">Matched by month · {station["reachable"][0]} reachable rises · research only</span></div>
        {"".join(pieces)}
        <button class="button subtle" data-nav="timing">Test delivery delay</button>
    </section>"""
    return markup, js, overview


def upstream_comparison(path):
    """Compact dashboard-only supplement from an independently replayable comparison."""
    from hydroshield.shared_receipt import _read
    import io
    import csv

    digest = "342969a99e57de3eae30e8bf3f7e0e2e6eb2dbcea3287cd593504495f75b28f5"
    rows = list(csv.DictReader(io.StringIO(_read(path, digest, 65536).decode())))
    fields = ("candidate_jumps", "candidate_false", "current_jumps", "current_false", "matched_each")
    hydro = {
        r["horizon_min"]: {k: int(r[k]) for k in fields}
        for r in rows if r["lag_h"] == "1" and r["arm"] == "hydro"
    }
    return dict(trials=len(rows), passed=sum(r["passes_all"] == "True" for r in rows), hydro=hydro)


def shared_panel(timing, js, overview, payload):
    """Keep shared reviews separate from the original per-horizon protocol."""
    old = "A single daily allowance shared by both windows would need its own replay."
    if timing.count(old) != 1:
        raise ValueError("Missing daily limit comparison")
    timing = timing.replace(old + "</p>", '</p><button class="button subtle" id="timing-cap" '
                            'type="button" style="margin-top:.8rem" data-nav="capacity">Compare one daily review</button>')
    markup = Path(__file__).with_name("review_capacity.html").read_text()
    script = Path(__file__).with_name("review_capacity.js").read_text()
    if "</script" in script.lower() or "__SHARED__" in script:
        raise ValueError("Unexpected script boundary")
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    js += f'<script type="application/json" id="capacity-data">{data}</script>\n<script>{script}</script>\n'
    return timing + markup, js, overview.replace("Matched by month ·", "Separate daily limits · matched by month ·")
