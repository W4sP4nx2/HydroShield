"""Build the local public-evidence indicators and optionally replay the adapter and advisory."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.public_indicator_advisory import review_focus
from hydroshield.public_indicator_formatter import build_formatter
from hydroshield.public_indicator_sources import build_cards


def scoped_references(card: dict, data_root: Path, project_root: Path) -> dict:
    """Keep provenance portable in reports copied between workspaces."""
    references = []
    for ref in card["source_receipts"]:
        path = Path(ref["path"])
        if path.is_absolute():
            for root, label in ((data_root, "HydroShield-data"), (project_root, "HydroShield")):
                if path.is_relative_to(root):
                    path = Path(label) / path.relative_to(root)
                    break
            else:
                raise ValueError("An indicator receipt points outside the two workspaces")
        elif path.parts[0] not in {"HydroShield", "HydroShield-data"}:
            path = Path("HydroShield-data") / path
        references.append({"path": str(path), "sha256": ref["sha256"]})
    return {**card, "source_receipts": references}


def fixture_advisory(packet_sha256: str, *, study: bool = False) -> dict:
    """Exercise the OpenAI-compatible route using an in-process HTTP response."""
    import httpx
    from openai import OpenAI

    from hydroshield.cli.openrouter_smoke import BASE_URL, DEFAULT_MODEL

    def respond(request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or str(request.url) != f"{BASE_URL}/chat/completions":
            raise ValueError("Unexpected OpenRouter fixture request")
        return httpx.Response(200, json={
            "id": "public-indicators-local-fixture",
            "object": "chat.completion",
            "created": 0,
            "model": DEFAULT_MODEL,
            "provider": "Azure",
            "choices": [{
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps({
                    "packet_sha256": packet_sha256,
                    "focus": "buoy_transfer" if study else "water_quality",
                })},
            }],
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as http_client:
        with OpenAI(api_key="local-fixture", base_url=BASE_URL, http_client=http_client) as client:
            return review_focus(client, packet_sha256, study=study)


def build_packet(
    data_root: Path,
    project_root: Path,
    *,
    lora_replay: Path | None = None,
    openrouter_fixture: bool = False,
    study_dir: Path | None = None,
) -> dict:
    data_root = data_root.resolve()
    project_root = project_root.resolve()
    cards = [scoped_references(card, data_root, project_root) for card in build_cards(data_root)]
    formatter = scoped_references(
        build_formatter(data_root, project_root, rerun_path=lora_replay), data_root, project_root,
    )
    evidence = {
        "schema_version": 1,
        "scope": "historical public research",
        "dataset_alignment": "INDEPENDENT_SCOPES",
        "decision": "REQUEST_INDEPENDENT_REVIEW",
        "indicators": cards,
        "fine_tuning": formatter,
    }
    if study_dir is not None:
        from hydroshield.evaluation.public_rain_flood_replay import replay_flood, replay_rainfall
        from hydroshield.evaluation.public_water_replay import replay_water
        from hydroshield.pipelines.train_buoy_lora import train_buoy
        from hydroshield.pipelines.train_erie_field_lora import train

        if formatter["status"] != "RESEARCH_ONLY":
            raise ValueError("The historical formatter audit could not be verified")
        evidence["schema_version"] = 2
        evidence["native_replay"] = {
            "nasa_rainfall": replay_rainfall(data_root),
            "water_quality": replay_water(data_root),
            "flood_model": replay_flood(data_root),
        }
        evidence["field_transfer"] = train(data_root, study_dir)
        evidence["buoy_transfer"] = train_buoy(data_root, study_dir)
    digest = sha256(json.dumps(
        evidence, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()
    advisory = (
        fixture_advisory(digest, study=study_dir is not None)
        if openrouter_fixture else review_focus(None, digest)
    )
    return {
        **evidence,
        "evidence_sha256": digest,
        "advisory": {
            **advisory,
            "mode": "OPENROUTER_RESPONSE_FIXTURE" if openrouter_fixture else "LOCAL_DEFAULT",
            "network_called": False,
        },
    }


def rebuild_study(data_root: Path, project_root: Path, destination: Path, *, fixture: bool) -> Path:
    """Make the packet and the fitted model files visible together on success."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with TemporaryDirectory(prefix=".erie-", dir=destination.parent) as temp:
        run = Path(temp)
        packet = build_packet(data_root, project_root, study_dir=run, openrouter_fixture=fixture)
        write_receipt(run / "indicators.json", packet)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        run.rename(destination)
    return destination / "indicators.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--output", type=Path, help="write the original indicator receipt")
    output.add_argument("--rebuild-study", type=Path, help="replay all three archives and fit the field LoRA into a new directory")
    parser.add_argument("--lora-replay", type=Path, help="Run the pinned LoRA evaluation locally")
    parser.add_argument(
        "--openrouter-fixture", action="store_true", help="Use a local OpenRouter response fixture",
    )
    args = parser.parse_args()
    if args.rebuild_study is not None:
        if args.lora_replay is not None:
            parser.error("--lora-replay is for the separate wording audit with --output")
        receipt = rebuild_study(
            args.data_root, args.project_root, args.rebuild_study, fixture=args.openrouter_fixture,
        )
        print(receipt)
        return int(args.openrouter_fixture and json.loads(receipt.read_bytes())["advisory"]["status"] != "ACCEPTED")
    if args.output.exists() or args.output.is_symlink():
        parser.error("choose a new receipt output path")
    if not args.output.parent.is_dir():
        parser.error("receipt output directory does not exist")
    if args.lora_replay is not None and args.output.resolve() == args.lora_replay.resolve():
        parser.error("the indicator receipt and LoRA replay need separate output paths")
    packet = build_packet(
        args.data_root, args.project_root, lora_replay=args.lora_replay,
        openrouter_fixture=args.openrouter_fixture,
    )
    write_receipt(args.output, packet)
    print(args.output)
    if args.lora_replay is not None and "replay_sha256" not in packet["fine_tuning"]:
        return 1
    if args.openrouter_fixture and packet["advisory"]["status"] != "ACCEPTED":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
