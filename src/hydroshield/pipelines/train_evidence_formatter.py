"""Train and score a read-only HydroShield observation formatter."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Intent = Literal["precipitation", "water_temperature", "dissolved_oxygen", "chlorophyll"]
INTENTS = set(Intent.__args__)
SYSTEM = (
    'Classify the observation as precipitation, water_temperature, dissolved_oxygen, '
    'or chlorophyll. Return one JSON object with keys "intent" and "confidence". '
    'Confidence is a number from 0 to 1. Do not add explanations.'
)
MAX_SEQUENCE_LENGTH = 512
MAX_NEW_TOKENS = 48


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: Intent
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    group: str = Field(min_length=1)
    observation: str = Field(min_length=1)


class Example(Observation):
    intent: Intent


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_examples(path: Path) -> list[Example]:
    return [Example.model_validate_json(line) for line in path.read_text().splitlines()
            if line.strip()]


def check_splits(train: list[Example], heldout: list[Example]) -> None:
    if not train or not heldout:
        raise ValueError("Train and held-out sets must both contain rows")
    ids = [row.id for row in train + heldout]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate observation IDs")
    if {row.group for row in train} & {row.group for row in heldout}:
        raise ValueError("Train and held-out groups overlap")
    if {row.observation for row in train} & {row.observation for row in heldout}:
        raise ValueError("Identical observations occur in train and held-out sets")


def strict_object(items: list[tuple[str, object]]) -> dict[str, object]:
    parsed: dict[str, object] = {}
    for key, value in items:
        if key in parsed:
            raise ValueError(f"Duplicate JSON key {key}")
        parsed[key] = value
    return parsed


def reject_constant(value: str) -> None:
    raise ValueError(f"Non-JSON constant {value}")


def score(row: Example, response: str) -> dict:
    result = {
        "id": row.id, "source": row.source, "group": row.group, "gold_intent": row.intent,
        "pred_intent": None, "correct": False, "valid_json": False, "schema_ok": False,
        "confidence": None, "response": response,
    }
    try:
        parsed = json.loads(
            response, object_pairs_hook=strict_object, parse_constant=reject_constant,
        )
    except ValueError:
        return result
    result["valid_json"] = True
    if isinstance(parsed, dict):
        intent = parsed.get("intent")
        if isinstance(intent, str) and intent in INTENTS:
            result.update(pred_intent=intent, correct=intent == row.intent)
    try:
        reply = Reply.model_validate(parsed)
    except ValueError:
        return result
    result.update(schema_ok=True, confidence=reply.confidence)
    return result


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    valid = [row for row in rows if row["schema_ok"]]
    correct = sum(row["correct"] for row in rows)
    valid_json = sum(row["valid_json"] for row in rows)
    correct_with_schema = sum(row["correct"] for row in valid)
    return {
        "n": n,
        "correct": correct,
        "valid_json": valid_json,
        "schema_ok": len(valid),
        "correct_with_schema": correct_with_schema,
        "accuracy": correct / n if n else None,
        "valid_json_rate": valid_json / n if n else None,
        "schema_pass_rate": len(valid) / n if n else None,
        "accuracy_on_schema": correct_with_schema / len(valid) if valid else None,
        "avg_confidence_valid": (
            sum(row["confidence"] for row in valid) / len(valid) if valid else None
        ),
    }


def messages_for(row: Observation) -> list[dict[str, str]]:
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": row.observation}]


def generation_prompt(tokenizer, row: Observation) -> list[int]:
    text = tokenizer.apply_chat_template(
        messages_for(row), tokenize=False, add_generation_prompt=True,
    )
    ids = tokenizer(text, add_special_tokens=False).input_ids
    if len(ids) + MAX_NEW_TOKENS > MAX_SEQUENCE_LENGTH:
        raise ValueError(f"Generation exceeds the context limit for {row.id}")
    return ids


def training_tokens(tokenizer, row: Example) -> tuple[list[int], list[int]]:
    prompt = generation_prompt(tokenizer, row)
    target = Reply(intent=row.intent, confidence=1.0).model_dump_json()
    target_ids = tokenizer(target, add_special_tokens=False).input_ids
    target_ids.append(tokenizer.eos_token_id)
    ids = prompt + target_ids
    if len(ids) > MAX_SEQUENCE_LENGTH:
        raise ValueError(f"Training example exceeds the context limit for {row.id}")
    return ids, [-100] * len(prompt) + target_ids


def generate_responses(
    model, tokenizer, rows: Sequence[Observation], device, batch_size: int
) -> list[str]:
    import torch

    model.eval()
    results = []
    with torch.inference_mode():
        for start in range(0, len(rows), batch_size):
            examples = rows[start:start + batch_size]
            ids = [generation_prompt(tokenizer, row) for row in examples]
            width = max(map(len, ids))
            input_ids = [[tokenizer.pad_token_id] * (width - len(seq)) + seq for seq in ids]
            mask = [[0] * (width - len(seq)) + [1] * len(seq) for seq in ids]
            output = model.generate(
                input_ids=torch.tensor(input_ids, device=device),
                attention_mask=torch.tensor(mask, device=device),
                max_new_tokens=MAX_NEW_TOKENS, do_sample=False, temperature=None,
                top_p=None, top_k=None, pad_token_id=tokenizer.pad_token_id,
            )
            for seq in output[:, width:]:
                results.append(tokenizer.decode(seq, skip_special_tokens=True))
    return results


def evaluate(model, tokenizer, heldout: list[Example], device, batch_size: int) -> list[dict]:
    responses = generate_responses(model, tokenizer, heldout, device, batch_size)
    return [score(row, response) for row, response in zip(heldout, responses, strict=True)]


def fit(
    model, tokenizer, train: list[Example], settings: dict, device, output_dir: Path,
) -> list[float]:
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer

    records = []
    for row in train:
        ids, labels = training_tokens(tokenizer, row)
        records.append({"input_ids": ids, "labels": labels})
    trainer = SFTTrainer(
        model=model,
        train_dataset=Dataset.from_list(records),
        processing_class=tokenizer,
        args=SFTConfig(
            output_dir=str(output_dir),
            dataset_kwargs={"skip_prepare_dataset": True},
            max_length=MAX_SEQUENCE_LENGTH,
            per_device_train_batch_size=settings["batch_size"],
            num_train_epochs=settings["epochs"],
            learning_rate=settings["learning_rate"],
            weight_decay=0.01,
            lr_scheduler_type="constant",
            max_grad_norm=1.0,
            use_cpu=device.type == "cpu",
            bf16=False,
            fp16=False,
            seed=settings["seed"],
            data_seed=settings["seed"],
            eval_strategy="no",
            save_strategy="no",
            logging_strategy="steps",
            logging_steps=1,
            logging_nan_inf_filter=False,
            disable_tqdm=True,
            report_to=[],
            push_to_hub=False,
        ),
    )
    trainer.train()
    epoch_losses = [[] for _ in range(settings["epochs"])]
    for entry in trainer.state.log_history:
        if "loss" not in entry:
            continue
        loss = entry["loss"]
        grad = entry.get("grad_norm")
        if not math.isfinite(loss) or grad is None or not math.isfinite(grad) or grad <= 0:
            raise RuntimeError(f"Invalid loss or gradient at training step {entry['step']}")
        epoch_losses[math.ceil(entry["epoch"]) - 1].append(loss)
    if not all(epoch_losses):
        raise RuntimeError("Training did not report a loss for every epoch")
    return [sum(values) / len(values) for values in epoch_losses]


def arm(rows: list[dict]) -> dict:
    sources = sorted({row["source"] for row in rows})
    return {
        "overall": summarize(rows),
        "by_source": {source: summarize([row for row in rows if row["source"] == source])
                      for source in sources},
    }


def write_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def run(args) -> None:
    import torch
    import yaml
    from peft import LoraConfig, PeftModel, TaskType, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    settings = yaml.safe_load(args.config.read_text())
    if settings["max_sequence_length"] != MAX_SEQUENCE_LENGTH:
        raise ValueError("This formatter expects a 512-token context")
    train = read_examples(args.train)
    heldout = read_examples(args.heldout)
    check_splits(train, heldout)
    args.output.mkdir(parents=True, exist_ok=False)
    torch.manual_seed(settings["seed"])
    torch.set_num_threads(settings["cpu_threads"])
    requested = settings["device"]
    if requested == "auto":
        requested = "cuda" if torch.cuda.is_available() else "cpu"
    device = torch.device(requested)
    base = settings["base_model"]
    revision = settings["base_revision"]
    model_id = str(args.base_snapshot) if args.base_snapshot else base
    load = {"local_files_only": args.base_snapshot is not None}
    if args.base_snapshot is None:
        load["revision"] = revision
    tokenizer = AutoTokenizer.from_pretrained(model_id, **load)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    if tokenizer.pad_token_id is None or tokenizer.eos_token_id is None:
        raise ValueError("The tokenizer has no pad or EOS token")
    model = AutoModelForCausalLM.from_pretrained(
        model_id, dtype=torch.float32, **load,
    ).to(device)
    print("/ Base model loaded")
    print(f"Loaded {base} on {device} using {sys.executable}", flush=True)
    batch_eval = settings["eval_batch_size"]
    before = evaluate(model, tokenizer, heldout, device, batch_eval)
    write_json(args.output / "baseline_predictions.json", before)
    print(f"Baseline: {summarize(before)}", flush=True)

    adapter = get_peft_model(model, LoraConfig(
        task_type=TaskType.CAUSAL_LM, r=settings["lora_rank"],
        lora_alpha=settings["lora_alpha"], lora_dropout=0.0,
        target_modules=["q_proj", "v_proj"],
    ))
    trainable = sum(p.numel() for p in adapter.parameters() if p.requires_grad)
    losses = fit(adapter, tokenizer, train, settings, device, args.output / "trainer")
    trained_at = datetime.now(UTC).isoformat()
    saved = args.output / "adapter"
    adapter.save_pretrained(saved, safe_serialization=True)
    saved_config = saved / "adapter_config.json"
    config = json.loads(saved_config.read_text())
    config.update(base_model_name_or_path=base, revision=revision)
    write_json(saved_config, config)
    tokenizer.save_pretrained(args.output / "tokenizer")
    model = adapter.unload()
    reloaded = PeftModel.from_pretrained(model, saved, is_trainable=False)
    after = evaluate(reloaded, tokenizer, heldout, device, batch_eval)
    write_json(args.output / "adapter_predictions.json", after)
    write_json(args.output / "metrics.json", {
        "status": "HELDOUT_EVALUATED",
        "trainer": "trl.SFTTrainer",
        "training_completed_at_utc": trained_at,
        "base_model": base, "base_revision": revision,
        "train_sha256": digest(args.train), "heldout_sha256": digest(args.heldout),
        "config_sha256": digest(args.config), "trainable_parameters": trainable,
        "adapter_sha256": digest(saved / "adapter_model.safetensors"),
        "hardware": {"machine": platform.machine(), "device": str(device),
                     "python": sys.version.split()[0], "python_path": sys.executable,
                     "torch": torch.__version__},
        "config": settings,
        "train_n": len(train),
        "train_groups": dict(Counter(row.source for row in
                                     {row.group: row for row in train}.values())),
        "heldout_groups": dict(Counter(row.source for row in
                                       {row.group: row for row in heldout}.values())),
        "loss_by_epoch": losses,
        "before": arm(before), "after": arm(after),
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--heldout", type=Path, required=True)
    parser.add_argument("--base-snapshot", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
