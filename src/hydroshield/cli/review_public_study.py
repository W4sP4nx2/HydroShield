"""Run one bounded OpenRouter review-focus trial against the pinned public study."""

import argparse
import os
from pathlib import Path
from time import perf_counter

from hydroshield.cli.openrouter_smoke import BASE_URL, DEFAULT_MODEL, DEFAULT_PROVIDER
from hydroshield.cli.public_indicators import fixture_advisory
from hydroshield.cli.replay_intake import write_receipt
from hydroshield.public_indicator_advisory import review_focus
from hydroshield.public_indicator_receipt import read_public_indicators


def trial(source: Path, *, live: bool = False) -> dict:
    packet = read_public_indicators(source)
    if packet["schema_version"] not in (2, 3, 4, 5):
        raise ValueError("Review requires the pinned four-option research study")
    digest = packet["evidence_sha256"]
    attempted = False
    started = perf_counter()
    if not live:
        result = fixture_advisory(digest, study=True)
    elif key := os.environ.get("OPENROUTER_API_KEY"):
        from httpx import Client
        from openai import OpenAI

        # Limit this worker to one direct request. Never follow a provider redirect.
        with Client(follow_redirects=False, trust_env=False) as http:
            with OpenAI(api_key=key, base_url=BASE_URL, http_client=http, max_retries=0) as client:
                attempted = True
                result = review_focus(client, digest, study=True)
    else:
        result = {**review_focus(None, digest), "reason": "KEY_UNAVAILABLE"}
    elapsed_ms = round((perf_counter() - started) * 1000, 2)
    actions = {card["id"]: card["next_action"] for card in packet["indicators"]}
    actions["buoy_transfer"] = (
        "Reconcile the two Queensland catalogue listings and validate new rises on an independent series."
    )
    if packet["schema_version"] == 3:
        actions["buoy_transfer"] = (
            "Check the USGS review budget against the current-reading baseline and confirm Queensland site identity."
        )
    if packet["schema_version"] == 4:
        actions["buoy_transfer"] = (
            "Compare missed crossings and false selections at both stations and verify arrival times."
        )
    if packet["schema_version"] == 5:
        actions["buoy_transfer"] = packet["review_timing"]["upstream"]["follow_up"]
    return {
        "mode": "LIVE_REQUESTED" if live else "OPENROUTER_RESPONSE_FIXTURE",
        "network_attempted": attempted, "elapsed_ms": elapsed_ms,
        "requested_route": {"provider": DEFAULT_PROVIDER, "model": DEFAULT_MODEL},
        "advisory": result,
        "review_next": actions[result["focus"]],
        "decision": packet["decision"], "deployment_authorized": False,
        "input_sha256": digest,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=Path("outputs/HydroShield-public-study.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved-live-trial", action="store_true",
                        help="after separate review, send only the fixed gap codes and evidence digest")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink() or not args.output.parent.is_dir():
        parser.error("choose a new receipt in an existing directory")
    report = trial(args.study, live=args.approved_live_trial)
    write_receipt(args.output, report)
    print(args.output)
    return int(report["advisory"]["status"] != "ACCEPTED")


if __name__ == "__main__":
    raise SystemExit(main())
