"""CLI for the dry-run executive-agent walkthrough and future benchmark."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import yaml

from hydroshield.executive_agent import GovernanceAction
from hydroshield.executive_benchmark import (
    Adjudication,
    BenchmarkProtocol,
    observation_from_mapping,
    observation_from_satellite_receipts,
    run_benchmark,
    run_walkthrough,
    write_receipt,
)
from hydroshield.executive_models import (
    ExecutiveDecisionModel,
    GeminiExecutiveModel,
    OllamaExecutiveModel,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the HydroShield executive-agent research sandbox"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/executive_agent.yaml"),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    walkthrough = subparsers.add_parser(
        "walkthrough", description="Run one non-statistical satellite rehearsal"
    )
    walkthrough.add_argument("--cleaning-receipt", type=Path, required=True)
    walkthrough.add_argument("--source-manifest", type=Path, required=True)
    walkthrough.add_argument("--output", type=Path, required=True)
    walkthrough.add_argument(
        "--arm",
        choices=("deterministic", "gemini", "ollama", "all"),
        default="deterministic",
    )

    benchmark = subparsers.add_parser(
        "benchmark", description="Score frozen cases only with an approved protocol"
    )
    benchmark.add_argument("--cases", type=Path, required=True)
    benchmark.add_argument("--adjudications", type=Path, required=True)
    benchmark.add_argument("--output", type=Path, required=True)
    benchmark.add_argument(
        "--arm",
        choices=("deterministic", "gemini", "ollama", "all"),
        default="all",
    )

    args = parser.parse_args()
    config = _load_yaml(args.config)
    models = _models(args.arm, config)
    if args.command == "walkthrough":
        observation = observation_from_satellite_receipts(
            args.cleaning_receipt,
            args.source_manifest,
        )
        payload = run_walkthrough(observation, models)
    else:
        observations = _load_cases(args.cases)
        adjudications = _load_adjudications(args.adjudications)
        payload = run_benchmark(
            observations,
            adjudications,
            protocol=_load_protocol(config),
            models=models,
        )
    write_receipt(payload, args.output)
    print(json.dumps({"status": payload["status"], "output": str(args.output)}))


def _models(
    arm: str,
    config: dict[str, Any],
) -> dict[str, ExecutiveDecisionModel]:
    selected = {"gemini", "ollama"} if arm == "all" else {arm}
    selected.discard("deterministic")
    providers = config.get("providers", {})
    if not isinstance(providers, dict):
        raise ValueError("providers configuration must be an object")
    result: dict[str, ExecutiveDecisionModel] = {}
    if "gemini" in selected:
        gemini = providers.get("gemini", {})
        if not isinstance(gemini, dict):
            raise ValueError("Gemini configuration must be an object")
        environment_name = str(
            gemini.get("model_from_environment", "HYDROSHIELD_GEMINI_MODEL")
        )
        model = os.environ.get(environment_name)
        result["rules_plus_gemini"] = (
            GeminiExecutiveModel(model_revision=model)
            if model
            else _UnavailableModel("gemini", "MODEL_NOT_CONFIGURED")
        )
    if "ollama" in selected:
        ollama = providers.get("ollama", {})
        if not isinstance(ollama, dict):
            raise ValueError("Ollama configuration must be an object")
        result["rules_plus_ollama"] = OllamaExecutiveModel(
            model_revision=str(ollama.get("model", "qwen2.5:1.5b")),
            endpoint=str(
                ollama.get("endpoint", "http://127.0.0.1:11434/api/generate")
            ),
            timeout_seconds=float(ollama.get("timeout_seconds", 60)),
        )
    return result


class _UnavailableModel:
    def __init__(self, provider: str, reason: str) -> None:
        self.provider = provider
        self.model_revision = "unconfigured"
        self.unavailability_code = reason

    def propose(self, observation: object) -> Any:
        del observation
        raise RuntimeError(self.unavailability_code)


def _load_protocol(config: dict[str, Any]) -> BenchmarkProtocol:
    value = config.get("benchmark_protocol")
    if not isinstance(value, dict):
        raise ValueError("benchmark_protocol configuration is required")
    return BenchmarkProtocol(
        status=str(value.get("status", "DRAFT")),
        case_count_rule=_optional_string(value.get("case_count_rule")),
        class_coverage_rule=_optional_string(value.get("class_coverage_rule")),
        adjudication_method=_optional_string(value.get("adjudication_method")),
    )


def _load_cases(path: Path) -> tuple[Any, ...]:
    payload = _load_json(path)
    cases = payload.get("cases")
    if not isinstance(cases, list) or not all(isinstance(item, dict) for item in cases):
        raise ValueError("cases file must contain an object list")
    return tuple(observation_from_mapping(item) for item in cases)


def _load_adjudications(path: Path) -> tuple[Adjudication, ...]:
    payload = _load_json(path)
    records = payload.get("adjudications")
    if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
        raise ValueError("adjudications file must contain an object list")
    result: list[Adjudication] = []
    for item in records:
        try:
            action = GovernanceAction(item["expected_action"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("adjudication expected_action is invalid") from exc
        rationale = item.get("rationale_codes")
        if not isinstance(rationale, list) or not all(
            isinstance(value, str) for value in rationale
        ):
            raise ValueError("adjudication rationale_codes must be a string list")
        result.append(
            Adjudication(
                case_id=_required_string(item, "case_id"),
                expected_action=action,
                rationale_codes=tuple(rationale),
                reviewer_role=_required_string(item, "reviewer_role"),
                revision=_required_string(item, "revision"),
            )
        )
    return tuple(result)


def _load_yaml(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("configuration must be a YAML object")
    return payload


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("JSON input must be an object")
    return payload


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("protocol fields must be non-empty strings or null")
    return value


if __name__ == "__main__":
    main()
