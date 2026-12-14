"""Send one fixed synthetic research-summary request to OpenRouter."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter, time
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

if TYPE_CHECKING:
    from openai import OpenAI


BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-4.1-mini"
DEFAULT_PROVIDER = "azure"
FREE_FIXTURE_MODEL = "openrouter/free"
EVIDENCE_ID = "hydroshield-synthetic-coverage-v1"
CACHE_TTL_SECONDS = 86_400
FIXTURE_FACTS = {
    "observed": "The synthetic study processed radar and optical observations.",
    "missing": "Audited rainfall coverage is missing.",
}


class SmokeError(ValueError):
    """An OpenRouter failure safe to print without provider response text."""


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    summary: str

    @field_validator("source_id")
    @classmethod
    def require_fixture_source(cls, value: str) -> str:
        if value != EVIDENCE_ID:
            raise ValueError("source ID does not match the fixture")
        return value


    @field_validator("summary")
    @classmethod
    def require_short_text(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 300:
            raise ValueError("summary must contain 1 to 300 characters")
        return value


class CoverageOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: Literal["hydroshield-synthetic-coverage-v1"]
    lead: Literal["observed", "missing"]

    def render(self) -> Summary:
        second = "missing" if self.lead == "observed" else "observed"
        return Summary(
            source_id=self.source_id,
            summary=f"{FIXTURE_FACTS[self.lead]} {FIXTURE_FACTS[second]}",
        )


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response_id: str
    resolved_model: str
    allowed_provider: str | None
    zero_data_retention_required: bool = True
    reported_provider: str | None = None
    total_tokens: int | None = None
    latency_ms: float
    result: Summary


def request_body(
    model: str, provider: str, *, free_fixture: bool = False, fact_order: bool = False,
) -> dict:
    if free_fixture and fact_order:
        raise ValueError("fact ordering requires the strict pinned route")
    schema = Summary.model_json_schema()
    schema["properties"]["source_id"]["enum"] = [EVIDENCE_ID]
    body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Summarize only the supplied synthetic evidence in one short English sentence. "
                    "Preserve the missing rainfall coverage. Return a JSON object with exactly "
                    f'these fields: {{"source_id":"{EVIDENCE_ID}","summary":"SUMMARY"}}. '
                    "Replace SUMMARY with your sentence and copy the source_id unchanged."
                ),
            },
            {
                "role": "user",
                "content": f"{EVIDENCE_ID}: A fictional study processed radar and optical observations. It has no audited rainfall pixels.",
            },
        ],
        "max_completion_tokens": 120,
        "temperature": 0,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "hydroshield_summary",
                "strict": True,
                "schema": schema,
            },
        },
        "extra_body": {
            "provider": {
                "only": [provider],
                "allow_fallbacks": False,
                "require_parameters": True,
                "zdr": True,
                "data_collection": "deny",
            }
        },
    }
    if free_fixture:
        body["model"] = FREE_FIXTURE_MODEL
        body.pop("max_completion_tokens")
        body["max_tokens"] = 256
        body["response_format"] = {"type": "json_object"}
        body["extra_body"] = {"reasoning": {"enabled": False}}
    if fact_order:
        schema = CoverageOrder.model_json_schema()
        schema["properties"]["source_id"]["enum"] = [EVIDENCE_ID]
        schema["properties"]["source_id"].pop("const", None)
        body["response_format"]["json_schema"].update(
            name="hydroshield_coverage_order", schema=schema,
        )
        body["messages"][0]["content"] = (
            "Choose which of the supplied facts should lead a short brief for a reviewer "
            "deciding what evidence to request next. Return only the fixed source_id and "
            "one lead label. The caller renders both facts."
        )
        body["messages"][1]["content"] = json.dumps(
            {"source_id": EVIDENCE_ID, "facts": FIXTURE_FACTS}
        )
    return body


def request_summary(client: OpenAI, body: dict, *, fact_order: bool = False) -> Receipt:
    from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError

    started = perf_counter()
    try:
        completion = client.chat.completions.create(**body)
    except APITimeoutError:
        raise SmokeError("OpenRouter request timed out.") from None
    except APIConnectionError:
        raise SmokeError("Could not connect to OpenRouter.") from None
    except APIStatusError as error:
        accounts = {
            401: "Check OPENROUTER_API_KEY.",
            402: "Check the balance and credit limit.",
            403: "Check account permissions and routing rules.",
            404: "Check the model slug and eligible provider endpoints.",
            429: "Check the rate limit before retrying.",
        }
        detail = accounts.get(error.status_code, "Check OpenRouter service and routing status.")
        raise SmokeError(f"OpenRouter returned HTTP {error.status_code}. {detail}") from None
    except APIError:
        raise SmokeError("OpenRouter returned an invalid or unexpected response.") from None

    choices = getattr(completion, "choices", None)
    if (
        not choices or choices[0].finish_reason != "stop" or not choices[0].message.content
        or getattr(choices[0].message, "tool_calls", None)
    ):
        raise SmokeError("OpenRouter did not return a complete summary.")
    routing = body["extra_body"].get("provider", {})
    allowed = routing.get("only", [])
    try:
        content = choices[0].message.content
        result = (
            CoverageOrder.model_validate_json(content).render()
            if fact_order else Summary.model_validate_json(content)
        )
        return Receipt(
            response_id=completion.id,
            resolved_model=completion.model,
            allowed_provider=allowed[0] if allowed else None,
            zero_data_retention_required=routing.get("zdr", False),
            reported_provider=getattr(completion, "provider", None),
            total_tokens=completion.usage.total_tokens if completion.usage else None,
            latency_ms=round((perf_counter() - started) * 1_000, 1),
            result=result,
        )
    except ValidationError:
        raise SmokeError("OpenRouter returned a summary with an invalid schema or source ID.") from None


def cache_path(cache_dir: Path, body: dict) -> Path:
    canonical = json.dumps({"url": BASE_URL, "request": body}, sort_keys=True).encode()
    return cache_dir / f"{hashlib.sha256(canonical).hexdigest()}.json"


def read_cache(path: Path) -> Receipt | None:
    try:
        if time() - path.stat().st_mtime >= CACHE_TTL_SECONDS:
            return None
        return Receipt.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return None


def write_cache(path: Path, receipt: Receipt) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(receipt.model_dump_json())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL, help="OpenRouter model slug")
    parser.add_argument("--provider", default=DEFAULT_PROVIDER, help="One allowed provider slug")
    parser.add_argument(
        "--free-fixture", action="store_true",
        help="Send the fixed synthetic fixture through the free router without requiring ZDR.",
    )
    parser.add_argument(
        "--fact-order", action="store_true",
        help="Use the pinned route to order two synthetic facts and render the wording locally.",
    )
    parser.add_argument("--cache-dir", type=Path, help="Optional local cache for this fixture")
    args = parser.parse_args()
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("Set OPENROUTER_API_KEY using a key from https://openrouter.ai/keys", file=sys.stderr)
        return 2
    if args.free_fixture and (args.model != DEFAULT_MODEL or args.provider != DEFAULT_PROVIDER):
        parser.error("--free-fixture selects the free router and cannot be combined with model or provider overrides")
    if args.free_fixture and args.fact_order:
        parser.error("--fact-order requires the pinned route")
    body = request_body(args.model, args.provider, free_fixture=args.free_fixture, fact_order=args.fact_order)
    path = cache_path(args.cache_dir, body) if args.cache_dir else None
    receipt = read_cache(path) if path else None
    if args.fact_order and receipt is not None:
        canonical = [CoverageOrder(source_id=EVIDENCE_ID, lead=order).render()
                     for order in ("observed", "missing")]
        if receipt.result not in canonical:
            receipt = None
    cache_hit = receipt is not None
    if receipt is None:
        try:
            from openai import OpenAI
        except ImportError:
            print("Install the OpenAI Python SDK or use uv run --with openai.", file=sys.stderr)
            return 2
        try:
            with OpenAI(base_url=BASE_URL, api_key=api_key, timeout=20, max_retries=0) as client:
                receipt = request_summary(client, body, fact_order=args.fact_order)
        except SmokeError as error:
            print(error, file=sys.stderr)
            return 1
        if path:
            try:
                write_cache(path, receipt)
            except OSError:
                print("OpenRouter succeeded but the local cache could not be written.", file=sys.stderr)
    print(json.dumps({"evidence_class": "synthetic_fixture", "cache_hit": cache_hit, **receipt.model_dump()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
