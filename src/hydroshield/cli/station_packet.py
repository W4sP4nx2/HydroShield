"""Compose a read-only comparison and verify its linked public timeline assets."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from hydroshield.cli.rise_packet import _summary
from hydroshield.public_indicator_advisory import review_focus
from hydroshield.public_indicator_receipt import MAX_BYTES, read_public_indicators


REPORT = "c07b1f25f2f18c47eb59422a7a641adbdfd14a8e9c5fbee7714eb5131d0a0f1f"
TRACE = "a5934087b356c1b090a188c6523835b1155613a05abb5b92143ec80c9b00e9a3"


def packet(parent: Path, report: Path) -> bytes:
    evidence = read_public_indicators(parent)
    if evidence["schema_version"] != 3:
        raise ValueError("The external evaluation requires the pinned version 3 study")
    body = report.read_bytes()
    if sha256(body).hexdigest() != REPORT:
        raise ValueError("Expected the pinned external station evaluation")
    data = json.loads(body)
    if data["refitted"] is not False or data["frozen_sha256"] != evidence["rise_study"]["frozen_sha256"]:
        raise ValueError("Transfer must use the unchanged Empire weights")
    del evidence["advisory"], evidence["evidence_sha256"]
    evidence.update(schema_version=4, external_rise=_summary(data, REPORT), timeline_sha256=TRACE)
    content = json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = sha256(content.encode()).hexdigest()
    result = {
        **evidence,
        "evidence_sha256": digest,
        "advisory": {**review_focus(None, digest, study=True), "mode": "LOCAL_DEFAULT", "network_called": False},
    }
    payload = (json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if len(payload) > MAX_BYTES:
        raise ValueError("Station packet exceeds the read-only service limit")
    return payload


def _compact_results(study: dict) -> list[dict]:
    rows = []
    for minutes in ("30", "120"):
        results = study["forecasts"][minutes]
        model = results["methods"]["lora"]
        baseline = results["methods"]["current"]
        rows.append(
            {
                "eligible": results["eligible_crossings"],
                "lora": model["detected"],
                "reviews": model["reviews"],
                "current": baseline["detected"],
                "baseline": baseline["reviews"],
            }
        )
    return rows


def explorer(study: dict, trace_path: Path) -> tuple[str, str]:
    with trace_path.open("rb") as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000 or sha256(raw).hexdigest() != TRACE or study["timeline_sha256"] != TRACE:
        raise ValueError("Expected verified public station timelines")
    traces = json.loads(raw)
    for site, key in zip(traces["stations"], ("external_rise", "rise_study"), strict=True):
        if site["id"] != study[key]["station_id"] or traces["frozen_sha256"] != study[key]["frozen_sha256"]:
            raise ValueError("Station replay belongs to a different study")
        site["results"] = _compact_results(study[key])

    def source(name: str) -> str:
        return Path(__file__).with_name(name).read_text(encoding="utf-8")

    markup = source("station_replay.html").replace("<!-- LATEST_OBSERVATION -->", source("latest_observation.html"))
    if study["schema_version"] == 5:
        markup = markup.replace(
            '    <span class="pill neutral">Historical research</span>',
            '<button class="button subtle" type="button" data-nav="timing">Test delivery delay</button>',
        )
        markup = markup.replace(
            "Would either model have flagged a new rise? Inspect one half-hour at a time, then reveal what happened.",
            "2025 replay · supervised LoRA · weights trained through September 2024. Select a check, then reveal the outcome.",
        )
    script = source("station_replay.js").replace("// CHART_RENDERER", source("station_chart.js"))
    script += source("latest_observation.js")
    body = json.dumps(traces, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    if "</script" in script.lower():
        raise ValueError("Unexpected script boundary")
    return markup, f'<script type="application/json" id="ts-data">{body}</script>\n<script>{script}</script>\n'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("outputs/HydroShield-public-study-v3.json"))
    parser.add_argument(
        "--report", type=Path, default=Path("outputs/Station-replay/HydroShield-external-rise.json")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw = packet(args.parent, args.report)
    with args.output.open("xb") as stream:
        stream.write(raw)
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
