"""Rehearse intake review and acknowledgement on a synthetic replay clock."""

import argparse
from collections.abc import Iterable
from contextlib import nullcontext
import json
from pathlib import Path
import sys

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.evaluation.intake_capture import ReplayCapture, adjudicate_capture
from hydroshield.evaluation.intake_replay_inputs import IntakeReplayInput, parse_timestamp


def capture_actions(replay: ReplayCapture, commands: Iterable[str]) -> dict:
    for line in commands:
        command, _, value = line.strip().partition(" ")
        if not command or command.startswith("#"):
            continue
        if command == "advance" and value:
            replay.advance(parse_timestamp(value.strip()))
        elif command == "view" and not value:
            print(json.dumps(replay.view(), allow_nan=False), flush=True)
        elif command == "ack" and value:
            print(json.dumps(replay.acknowledge(value.strip())), flush=True)
        elif command == "seal" and not value:
            return replay.finish()
        else:
            raise ValueError("use view, advance <timestamp>, ack <review-id>, or seal")
    raise ValueError("the replay ended without a sealed capture")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    capture = commands.add_parser("capture", help="open a synthetic replay capture")
    capture.add_argument("--run-id", required=True)
    capture.add_argument("--commands", type=Path, help="read scripted replay actions instead of stdin")
    attach = commands.add_parser("attach", help="attach independently supplied fixture verdicts")
    attach.add_argument("--capture", type=Path, required=True)
    attach.add_argument("--adjudication", type=Path, required=True)
    attach.add_argument("--adjudication-revision", required=True)
    attach.add_argument(
        "--exposure-only", action="store_true",
        help="save first-presentation and queue evidence for the validated capture",
    )
    for subparser in (capture, attach):
        subparser.add_argument("--input", type=Path, required=True)
        subparser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError("output already exists")
        study = IntakeReplayInput.model_validate_json(args.input.read_bytes())
        if args.mode == "capture":
            replay = ReplayCapture(study, args.run_id)
            source = args.commands.open(encoding="utf-8") if args.commands else nullcontext(sys.stdin)
            if args.commands is None:
                print("Synthetic replay. Use view, advance <timestamp>, ack <review-id>, or seal.", file=sys.stderr)
            with source as actions:
                result = capture_actions(replay, actions)
                if args.commands and any(
                    line.strip() and not line.lstrip().startswith("#") for line in actions
                ):
                    raise ValueError("script contains an action after seal")
        else:
            adjudicated = adjudicate_capture(
                study, json.loads(args.capture.read_bytes()), json.loads(args.adjudication.read_bytes()),
                adjudication_revision=args.adjudication_revision,
            )
            result = adjudicated.exposure if args.exposure_only else adjudicated.replay.model_dump(mode="json")
        write_receipt(args.output, result)
    except (OSError, ValueError, OverflowError) as error:
        print(f"Intake capture stopped. {error}", file=sys.stderr)
        return 2
    print(f"Saved synthetic intake evidence to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
