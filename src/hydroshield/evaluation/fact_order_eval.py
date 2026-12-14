"""Evaluate presentation order on a frozen synthetic case set."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal
from hashlib import sha256
import json
import math
from statistics import median
from time import perf_counter_ns
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, ValidationError

from hydroshield.cli.openrouter_smoke import request_body
from hydroshield.evaluation.fact_order_cases import CASES, FactOrderCase, Lead

if TYPE_CHECKING:
    from openai import OpenAI

# Route limits in USD per million tokens.
PRICE_LIMITS = {"prompt": 0.5, "completion": 2}
MAX_COMPLETION_TOKENS = 80
SYSTEM_PROMPT = (
    "Order two fictional satellite-evidence facts for a reviewer performing the stated task. "
    "Lead with the fact that most changes the next review action. Distinguish missing evidence "
    "that blocks the task from optional missing material and observed conflicts that require "
    "independent review. Return only the exact source_id and the label of the fact to lead with. "
    "The caller will include both facts."
)


class FactOrderResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: str
    lead: Lead


@dataclass
class ProviderAttempt:
    status: str
    latency_ms: float | None = None
    http_status: int | None = None
    failure: str | None = None
    response_id: str | None = None
    reported_model: str | None = None
    reported_provider: str | None = None
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None
    accepted_lead: Lead | None = None


def evaluation_request(case: FactOrderCase, model: str, provider: str) -> dict:
    body = request_body(model, provider, fact_order=True)
    body["max_completion_tokens"] = MAX_COMPLETION_TOKENS
    body["extra_body"]["usage"] = {"include": True}
    body["extra_body"]["provider"]["max_price"] = PRICE_LIMITS.copy()
    body["response_format"]["json_schema"]["schema"]["properties"]["source_id"][
        "enum"
    ] = [case.case_id]
    body["messages"] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "source_id": case.case_id,
                    "task": case.task,
                    "facts": {"observed": case.observed, "missing": case.missing},
                }
            ),
        },
    ]
    return body


def elapsed_ms(started: int) -> float:
    return round((perf_counter_ns() - started) / 1_000_000, 6)


def request_order(
    client: OpenAI, case: FactOrderCase, model: str, provider: str
) -> ProviderAttempt:
    from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError

    body = evaluation_request(case, model, provider)
    started = perf_counter_ns()
    try:
        completion = client.chat.completions.create(**body)
    except APIStatusError as exc:
        return ProviderAttempt(
            "FAILED",
            elapsed_ms(started),
            http_status=exc.status_code,
            failure=f"HTTP_{exc.status_code}",
        )
    except APITimeoutError:
        return ProviderAttempt("FAILED", elapsed_ms(started), failure="TIMEOUT")
    except APIConnectionError:
        return ProviderAttempt(
            "FAILED", elapsed_ms(started), failure="CONNECTION_ERROR"
        )
    except APIError:
        return ProviderAttempt("FAILED", elapsed_ms(started), failure="API_ERROR")

    usage = completion.usage
    cost = getattr(usage, "cost", None)
    billed_cost = (
        float(cost)
        if type(cost) in (float, int) and math.isfinite(cost) and cost >= 0
        else None
    )
    attempt = ProviderAttempt(
        "FAILED",
        response_id=completion.id,
        reported_model=completion.model,
        reported_provider=getattr(completion, "provider", None),
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
        cost_usd=billed_cost,
    )
    if completion.choices:
        choice = completion.choices[0]
        attempt.finish_reason = choice.finish_reason
        if (
            choice.finish_reason != "stop"
            or not choice.message.content
            or choice.message.tool_calls
            or getattr(choice.message, "refusal", None)
        ):
            attempt.failure = "INCOMPLETE_OR_REFUSED"
        else:
            try:
                result = FactOrderResponse.model_validate_json(choice.message.content)
            except ValidationError:
                attempt.failure = "INVALID_SCHEMA"
            else:
                if result.source_id != case.case_id:
                    attempt.failure = "WRONG_SOURCE_ID"
                elif completion.model != model or (
                    attempt.reported_provider
                    and attempt.reported_provider.casefold() != provider.casefold()
                ):
                    attempt.failure = "ROUTE_MISMATCH"
                else:
                    attempt.status = "ACCEPTED"
                    attempt.accepted_lead = result.lead
    else:
        attempt.failure = "NO_CHOICES"
    attempt.latency_ms = elapsed_ms(started)
    return attempt


def evaluate(client: OpenAI, model: str, provider: str) -> dict:
    rows = []
    global_failure = None
    for case in CASES:
        started = perf_counter_ns()
        baseline = case.wording("missing")
        baseline_action = case.first_fact_action("missing")
        fixed_latency = elapsed_ms(started)
        attempt = (
            ProviderAttempt("UNATTEMPTED", failure=f"STOP_AFTER_{global_failure}")
            if global_failure
            else request_order(client, case, model, provider)
        )
        if attempt.http_status in {401, 402, 403, 404, 429}:
            global_failure = attempt.failure
        lead = attempt.accepted_lead or "missing"
        action = case.first_fact_action(lead)
        rows.append(
            {
                "case_id": case.case_id,
                "task": case.task,
                "reference_action": case.reference_action,
                "full_evidence_action_changed": False,
                "fixed": {
                    "wording": baseline,
                    "first_fact_action": baseline_action,
                    "reference_match": baseline_action == case.reference_action,
                    "latency_ms": fixed_latency,
                    "cost_usd": 0,
                },
                "openrouter": {
                    **asdict(attempt),
                    "displayed_wording": case.wording(lead),
                    "fallback_used": attempt.accepted_lead is None,
                    "first_fact_action": action,
                    "reference_match": action == case.reference_action,
                    "first_fact_action_changed": action != baseline_action,
                },
            }
        )
    inputs = [evaluation_request(case, model, provider) for case in CASES]
    return {
        "schema_version": 1,
        "study": "SYNTHETIC_FIRST_FACT_PROXY",
        "model": model,
        "provider": provider,
        "provider_controls": inputs[0]["extra_body"]["provider"],
        "max_completion_tokens": MAX_COMPLETION_TOKENS,
        "cache_used": False,
        "sdk_max_retries": 0,
        "protocol_sha256": sha256(
            json.dumps(
                {
                    "inputs": inputs,
                    "rubric": [asdict(case) for case in CASES],
                },
                sort_keys=True,
            ).encode()
        ).hexdigest(),
        "results": summarize(rows),
        "cases": rows,
    }


def latency_summary(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "p50_ms": None, "p95_ms": None}
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "p50_ms": median(ordered),
        "p95_ms": ordered[math.ceil(0.95 * len(ordered)) - 1],
    }


def summarize(rows: list[dict]) -> dict:
    remote = [row["openrouter"] for row in rows]
    attempted = [arm for arm in remote if arm["status"] != "UNATTEMPTED"]
    billed = [arm["cost_usd"] for arm in attempted if arm["cost_usd"] is not None]
    accepted_rows = [row for row in rows if row["openrouter"]["status"] == "ACCEPTED"]
    return {
        "case_count": len(rows),
        "fixed_matches": sum(row["fixed"]["reference_match"] for row in rows),
        "openrouter_matches_with_fallback": sum(
            arm["reference_match"] for arm in remote
        ),
        "fixed_matches_on_accepted_pairs": sum(
            row["fixed"]["reference_match"] for row in accepted_rows
        ),
        "openrouter_matches_on_accepted_pairs": sum(
            row["openrouter"]["reference_match"] for row in accepted_rows
        ),
        "first_fact_actions_changed": sum(
            arm["first_fact_action_changed"] for arm in remote
        ),
        "improved": sum(
            not row["fixed"]["reference_match"] and row["openrouter"]["reference_match"]
            for row in rows
        ),
        "regressed": sum(
            row["fixed"]["reference_match"] and not row["openrouter"]["reference_match"]
            for row in rows
        ),
        "full_evidence_actions_changed": sum(
            row["full_evidence_action_changed"] for row in rows
        ),
        "openrouter_attempted": len(attempted),
        "openrouter_accepted": len(accepted_rows),
        "openrouter_failed": len(attempted) - len(accepted_rows),
        "openrouter_unattempted": len(rows) - len(attempted),
        "failures": dict(
            Counter(arm["failure"] for arm in attempted if arm["failure"])
        ),
        "known_openrouter_cost_usd": float(sum(Decimal(str(value)) for value in billed))
        if billed
        else None,
        "cost_unreported_count": len(attempted) - len(billed),
        "fixed_latency": latency_summary([row["fixed"]["latency_ms"] for row in rows]),
        "openrouter_latency": latency_summary([arm["latency_ms"] for arm in attempted]),
    }
