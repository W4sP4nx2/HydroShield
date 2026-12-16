"""Two small checks that prove a key, a model and the data pipeline work. Only fixed synthetic facts are sent."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from flask import Flask, Response, jsonify
from pydantic import SecretStr

from hydroshield.byok import ByokFailure, OpenRouterByok
from hydroshield.cli.openrouter_smoke import EVIDENCE_ID, FIXTURE_FACTS, CoverageOrder
from hydroshield.public_indicator_advisory import DEFAULT_FOCUS, STUDY_GAPS
from hydroshield.public_indicator_receipt import read_public_indicators

from .http_input import RequestError, read_body
from .openrouter import ProviderError
from .providers import Providers


def _enum(**fields: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(fields),
            "properties": {name: {"type": "string", "enum": values} for name, values in fields.items()}}


def direct_smoke(router: Providers, key: SecretStr) -> dict:
    answer, usage = router.choose(
        key, system="Choose which of the two supplied facts to state first. Return only the JSON fields in the schema.",
        packet={"source_id": EVIDENCE_ID, "facts": FIXTURE_FACTS},
        schema=_enum(source_id=[EVIDENCE_ID], lead=list(FIXTURE_FACTS)))
    try:
        result = CoverageOrder.model_validate(answer).render()
    except ValueError:
        raise ProviderError("The model's answer did not match the fixed schema.") from None
    return {"route": "strict", "summary": result.summary, "source_id": result.source_id, "resolved_model": usage["model"],
            "reported_provider": usage["provider"], "total_tokens": usage["tokens"], "latency_ms": usage["latency_ms"]}


def direct_focus(router: Providers, key: SecretStr, digest: str) -> dict:
    gaps = dict(STUDY_GAPS)
    try:
        answer, usage = router.choose(
            key, system="Choose one public evidence gap for human review. Return only the JSON fields in the schema.",
            packet={"packet_sha256": digest, "options": gaps}, schema=_enum(packet_sha256=[digest], focus=list(gaps)))
        if answer.get("packet_sha256") != digest or answer.get("focus") not in gaps:
            raise ProviderError("The model's answer did not match the fixed options.")
    except ProviderError as error:
        return {"status": "FALLBACK", "focus": DEFAULT_FOCUS, "reason": error.code, "hint": str(error)}
    return {"status": "ACCEPTED", "focus": answer["focus"], "reason": "VALIDATED_FOCUS",
            "resolved_model": usage["model"], "latency_ms": usage["latency_ms"]}


def register(app: Flask, router: Providers, byok: OpenRouterByok, paid_key: Callable[[], SecretStr],
             count: Callable[[str], None]) -> None:
    @app.post("/api/live-test")
    def live_test() -> Response:
        """Order two fixed synthetic facts, to prove the key and the model route work."""
        route = read_body({"route"}).get("route", "strict")
        if route not in ("strict", "free"):
            raise RequestError(400, "Choose the strict or free route.")
        value = paid_key()
        try:
            smoke = direct_smoke(router, value) if router.find(value) is not router.openrouter else byok.smoke(value.get_secret_value(), route)
            result = {"status": "PASS", **smoke}
        except ByokFailure as failure:
            result = {"status": "FAIL", "reason": failure.reason, "hint": failure.hint}
        except ProviderError as error:
            result = {"status": "FAIL", "reason": error.code, "hint": str(error)}
        count(f"live_test.{result['status']}")
        return jsonify(result)

    @app.post("/api/review-focus")
    def review_focus() -> Response:
        """Pick one fixed gap in the public study. No readings are sent."""
        read_body(set())
        path = Path(os.getenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", "outputs/HydroShield-public-study-v5.json"))
        try:
            packet = read_public_indicators(path)
        except (OSError, ValueError):
            raise RequestError(409, "The public study is not available on this server.") from None
        actions = {card["id"]: card["next_action"] for card in packet["indicators"]}
        actions["buoy_transfer"] = "Validate the Queensland forecast on an independent series of turbidity rises."
        value, digest = paid_key(), packet["evidence_sha256"]
        result = (direct_focus(router, value, digest) if router.find(value) is not router.openrouter
                  else byok.review_focus(value.get_secret_value(), digest))
        count(f"review_focus.{result['status']}")
        return jsonify({**result, "next_action": actions.get(result["focus"])})
