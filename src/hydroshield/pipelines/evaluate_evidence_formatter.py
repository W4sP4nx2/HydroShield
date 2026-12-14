"""Run the frozen public wording challenge against the saved formatter."""

import argparse
import json
import re
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Literal

from hydroshield.cli.replay_intake import write_receipt
from hydroshield.pipelines.train_evidence_formatter import (
    INTENTS,
    Intent,
    Observation,
    Reply,
    digest,
    generate_responses,
    read_examples,
    reject_constant,
    strict_object,
)

VARIABLE_NAMES = {
    "precipitation": ("precipitation", "rainfall rate"),
    "water_temperature": ("water temperature",),
    "dissolved_oxygen": ("dissolved oxygen",),
    "chlorophyll": ("chlorophyll",),
}
HIGH_CONFIDENCE = .9


class Case(Observation):
    intent: Intent | None
    language: Literal["en", "pt"]
    source_record: str


def variable_name_reply(text: str) -> str:
    matches = [
        intent for intent, names in VARIABLE_NAMES.items()
        if any(re.search(r"\b" + name + r"\b", text, re.IGNORECASE) for name in names)
    ]
    return Reply(intent=matches[0], confidence=1.0).model_dump_json() if len(matches) == 1 else ""


def measure(cases: Sequence[Case], responses: Sequence[str]) -> dict:
    predictions = []
    for case, response in zip(cases, responses, strict=True):
        try:
            parsed = json.loads(
                response, object_pairs_hook=strict_object, parse_constant=reject_constant,
            )
            reply = Reply.model_validate(parsed)
        except ValueError:
            reply = None
        predictions.append({
            "id": case.id,
            "language": case.language,
            "group": case.group,
            "expected_intent": case.intent,
            "valid_reply": reply.model_dump() if reply is not None else None,
            "response": response,
        })

    def summarize(rows: list[dict]) -> dict:
        candidates = [row for row in rows if row["expected_intent"] is not None]
        invalid_scope = [row for row in rows if row["expected_intent"] is None]
        forced = [row for row in invalid_scope if row["valid_reply"] is not None]
        wrong = [
            row for row in candidates if row["valid_reply"] is not None
            and row["valid_reply"]["intent"] != row["expected_intent"]
        ]
        return {
            "supported": len(candidates),
            "valid_supported": sum(row["valid_reply"] is not None for row in candidates),
            "correct_with_schema": sum(
                row["valid_reply"] is not None and row["valid_reply"]["intent"] == row["expected_intent"]
                for row in candidates
            ),
            "out_of_scope": len(invalid_scope),
            "out_of_scope_valid_reply": len(forced),
            "high_confidence_wrong_or_out_of_scope": sum(
                row["valid_reply"]["confidence"] >= HIGH_CONFIDENCE for row in wrong + forced
            ),
        }

    return {
        "overall": summarize(predictions),
        "by_language": {
            language: summarize([row for row in predictions if row["language"] == language])
            for language in ("en", "pt")
        },
        "by_intent": {
            intent: summarize([row for row in predictions if row["expected_intent"] == intent])
            for intent in sorted(INTENTS)
        },
        "predictions": predictions,
    }


def run(challenge: Path, data_root: Path, output: Path) -> None:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if output.exists():
        raise FileExistsError(output)
    protocol = json.loads(challenge.read_bytes())
    cases = [Case.model_validate(item) for item in protocol["cases"]]
    model_run = data_root / "models/evidence-formatter/smollm2-public-trl-v1"
    adapter = model_run / "adapter"
    base = data_root / "models/base/smollm2-135m-instruct-12fd25f"
    split = data_root / "data/processed/formatter/public-v1"
    original = json.loads((model_run / "metrics.json").read_bytes())
    checked = {
        "base": base / "model.safetensors",
        "adapter": adapter / "adapter_model.safetensors",
        "train": split / "train.jsonl",
        "old_holdout": split / "heldout.jsonl",
    }
    digests = {label: digest(path) for label, path in checked.items()}
    if digests != protocol["checked_artifacts"]:
        raise ValueError("The challenge requires the original formatter artifacts and split")
    verified_sources = {}
    for label, source in protocol["public_source_sha256"].items():
        file = (data_root / source["path"]).resolve()
        if not file.is_relative_to(data_root.resolve()) or digest(file) != source["sha256"]:
            raise ValueError(f"Public source hash mismatch for {label}")
        verified_sources[label] = source["sha256"]
    old_rows = read_examples(checked["train"]) + read_examples(checked["old_holdout"])
    case_ids = {case.id for case in cases}
    if len(case_ids) != len(cases) or case_ids & {row.id for row in old_rows}:
        raise ValueError("Challenge observations must use distinct source record IDs")
    if {case.observation for case in cases} & {row.observation for row in old_rows}:
        raise ValueError("Challenge text overlaps the original experiment")

    torch.set_num_threads(4)
    device = torch.device("cpu")
    tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(base, dtype=torch.float32, local_files_only=True).to(device)
    begin = perf_counter()
    before = measure(cases, generate_responses(model, tokenizer, cases, device, 8))
    before["inference_seconds"] = perf_counter() - begin
    model = PeftModel.from_pretrained(model, adapter, is_trainable=False, local_files_only=True)
    begin = perf_counter()
    after = measure(cases, generate_responses(model, tokenizer, cases, device, 8))
    after["inference_seconds"] = perf_counter() - begin
    rules = measure(cases, [variable_name_reply(case.observation) for case in cases])
    write_receipt(output, {
        "scope": "fixed bilingual wording challenge with public observations and constructed scope checks",
        "challenge_sha256": digest(challenge),
        "artifact_sha256": digests,
        "source_sha256": verified_sources,
        "packages": {name: version(name) for name in ("torch", "transformers", "peft")},
        "training_completed_at_utc": original.get("training_completed_at_utc"),
        "high_confidence_threshold": HIGH_CONFIDENCE,
        "arms": {"unadapted": before, "saved_rank8_lora": after, "english_variable_names": rules},
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--challenge", required=True, type=Path)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    run(**vars(parser.parse_args()))
