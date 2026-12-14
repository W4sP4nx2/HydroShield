"""Report the saved observation formatter's pinned offline research evidence."""

from hashlib import sha256
import json
from pathlib import Path

from hydroshield.pipelines import evaluate_evidence_formatter
from hydroshield.pipelines.train_evidence_formatter import digest


CHALLENGE_PATH = "configs/formatter_wording_challenge.json"
CHALLENGE_SHA256 = "6f9e965b0b1563bb5d7fbb097edc86c87a9bc1b8a42f8604f4697d897db9d768"
RESULT_PATH = "outputs/HydroShield-formatter-wording-audit.json"
RESULT_SHA256 = "308e3dea27b5c06f5ce3e17e2ad017fcfd80ffacc509067fb474c2743d6481e4"
BASE_DIR = Path("models/base/smollm2-135m-instruct-12fd25f")
ADAPTER_DIR = Path("models/evidence-formatter/smollm2-public-trl-v1")
TRAINING_SHA256 = "3958d2a998a062471cbceec1c8a4c034cacd77626c12981b5d1036a680d23fe0"
ORIGINAL_ARTIFACTS = {
    "base": BASE_DIR / "model.safetensors",
    "adapter": ADAPTER_DIR / "adapter/adapter_model.safetensors",
    "train": Path("data/processed/formatter/public-v1/train.jsonl"),
    "old_holdout": Path("data/processed/formatter/public-v1/heldout.jsonl"),
}
MODEL_COMPONENT_SHA256 = {
    BASE_DIR / "config.json": "8eb740e8bbe4cff95ea7b4588d17a2432deb16e8075bc5828ff7ba9be94d982a",
    BASE_DIR / "generation_config.json": "87b916edaaab66b3899b9d0dd0752727dff6666686da0504d89ae0a6e055a013",
    BASE_DIR / "merges.txt": "0b54e8aa4e53d5383e2e4bc635a56b43f9647f7b13832d5d9ecd8f82dac4f510",
    BASE_DIR / "special_tokens_map.json": "2b7379f3ae813529281a5c602bc5a11c1d4e0a99107aaa597fe936c1e813ca52",
    BASE_DIR / "tokenizer.json": "9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
    BASE_DIR / "tokenizer_config.json": "4ec77d44f62efeb38d7e044a1db318f6a939438425312dfa333b8382dbad98df",
    BASE_DIR / "vocab.json": "82b84012e3add4d01d12ba14442026e49b8cbbaead1f79ecf3d919784f82dc79",
    ADAPTER_DIR / "adapter/adapter_config.json": "cdd5ba28454b43685eb1e6b0d6252280783e227e89c22f54815a4d9c3243343e",
}
ARMS = ("unadapted", "saved_rank8_lora", "english_variable_names")


def _file_under(root: Path, relative_path: str | Path) -> Path:
    file = root / relative_path
    if not file.resolve().is_relative_to(root):
        raise ValueError(f"{file.name} leaves its evidence workspace")
    return file


def _pinned_json(path: Path, expected_sha256: str) -> dict:
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != expected_sha256:
        raise ValueError(f"{path.name} does not match the pinned SHA-256")
    return json.loads(payload)


def _outcomes(report: dict) -> dict:
    outcomes = {}
    for name in ARMS:
        arm = report["arms"][name]
        outcomes[name] = (
            arm["overall"],
            arm["by_language"],
            arm["by_intent"],
            [
                (row["id"], row["language"], row["group"], row["expected_intent"], row["valid_reply"])
                for row in arm["predictions"]
            ],
        )
    return outcomes


def build_formatter(
    data_root: Path, project_root: Path, *, rerun_path: Path | None = None,
) -> dict:
    """Report historical results or reproduce them with the pinned local adapter."""
    data_root = data_root.resolve()
    project_root = project_root.resolve()
    panel = {
        "title": "Observation formatter",
        "status": "HOLD",
        "primary_value": "Evidence unavailable",
        "observations": [],
        "limit": (
            "Research classification of precipitation, water temperature, dissolved oxygen and chlorophyll. "
            "The model's confidence is uncalibrated."
        ),
        "source_receipts": [],
        "next_action": (
            "Require independent sources, scope controls and an abstention comparison against typed rules "
            "before admitting the formatter."
        ),
    }
    try:
        challenge_path = _file_under(project_root, CHALLENGE_PATH)
        challenge = _pinned_json(challenge_path, CHALLENGE_SHA256)
        archived_path = _file_under(project_root, RESULT_PATH)
        archived = _pinned_json(archived_path, RESULT_SHA256)
        training_path = _file_under(data_root, ADAPTER_DIR / "metrics.json")
        training = _pinned_json(training_path, TRAINING_SHA256)
        panel["source_receipts"] = [
            {"path": str(path), "sha256": pin}
            for path, pin in (
                (challenge_path, CHALLENGE_SHA256),
                (archived_path, RESULT_SHA256),
                (training_path, TRAINING_SHA256),
            )
        ]
        artifact_pins = challenge["checked_artifacts"]
        source_pins = challenge["public_source_sha256"]
        source_hashes = {name: item["sha256"] for name, item in source_pins.items()}
        if (
            archived["challenge_sha256"] != CHALLENGE_SHA256
            or archived["artifact_sha256"] != artifact_pins
            or archived["source_sha256"] != source_hashes
            or training["adapter_sha256"] != artifact_pins["adapter"]
            or training["train_sha256"] != artifact_pins["train"]
            or training["heldout_sha256"] != artifact_pins["old_holdout"]
        ):
            raise ValueError("formatter training and wording receipts disagree")
        data_pins = {
            **{path: artifact_pins[name] for name, path in ORIGINAL_ARTIFACTS.items()},
            **MODEL_COMPONENT_SHA256,
            **{item["path"]: item["sha256"] for item in source_pins.values()},
        }
        for relative_path, expected in data_pins.items():
            path = _file_under(data_root, relative_path)
            if digest(path) != expected:
                raise ValueError(f"{path.name} does not match the pinned SHA-256")
    except (KeyError, OSError, TypeError, ValueError):
        panel["observations"] = ["A required local formatter artifact was missing or failed verification."]
        return panel

    reproduction = "Pinned historical receipt verified. Local inference was not requested."
    if rerun_path is not None:
        try:
            evaluate_evidence_formatter.run(challenge_path, data_root, rerun_path)
            payload = rerun_path.read_bytes()
            rerun = json.loads(payload)
            if (
                rerun["challenge_sha256"] != CHALLENGE_SHA256
                or rerun["artifact_sha256"] != artifact_pins
                or rerun["source_sha256"] != source_hashes
                or rerun["training_completed_at_utc"] != archived["training_completed_at_utc"]
                or _outcomes(rerun) != _outcomes(archived)
            ):
                raise ValueError("offline wording results differ from the pinned receipt")
            panel["replay_sha256"] = sha256(payload).hexdigest()
        except (ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError):
            panel["observations"] = ["The requested offline replay failed or disagreed with the pinned outcomes."]
            return panel
        reproduction = "Local inference reproduced all three arms and their recorded case outcomes."

    lora = archived["arms"]["saved_rank8_lora"]
    counts = lora["overall"]
    english = lora["by_language"]["en"]
    portuguese = lora["by_language"]["pt"]
    template_count = training["after"]["overall"]
    panel.update(
        status="RESEARCH_ONLY",
        primary_value=f"{counts['correct_with_schema']}/{counts['supported']} supported prompts correct",
        observations=[
            (
                f"{counts['out_of_scope_valid_reply']}/{counts['out_of_scope']} out-of-scope prompts received a "
                f"category. {counts['high_confidence_wrong_or_out_of_scope']} wrong or out-of-scope replies "
                "had high confidence."
            ),
            (
                f"English {english['correct_with_schema']}/{english['supported']} and Portuguese "
                f"{portuguese['correct_with_schema']}/{portuguese['supported']} on the fixed wording challenge."
            ),
            (
                "SmolLM2 rank-8 LoRA scored "
                f"{template_count['correct_with_schema']}/{template_count['n']} on the original templates. "
                "Training completion date unrecorded."
            ),
            reproduction,
        ],
    )
    return panel
