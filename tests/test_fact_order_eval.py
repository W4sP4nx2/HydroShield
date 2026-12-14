import json

import httpx
import pytest

from hydroshield.cli.openrouter_smoke import BASE_URL, DEFAULT_MODEL, DEFAULT_PROVIDER


def mock_client(handler):
    sdk = pytest.importorskip("openai")
    return sdk.OpenAI(
        api_key="test-only-key",
        base_url=BASE_URL,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def completion(case_id, lead="observed", *, finish="stop", extra=None):
    return httpx.Response(
        status_code=200,
        json={
            "id": "gen-fake",
            "model": DEFAULT_MODEL,
            "provider": "Azure",
            "created": 1,
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish,
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {"source_id": case_id, "lead": lead, **(extra or {})}
                        ),
                    },
                }
            ],
            "usage": {
                "prompt_tokens": 130,
                "completion_tokens": 12,
                "total_tokens": 142,
                "cost": 0.0001,
            },
        },
    )


def test_paired_scoring_preserves_facts_and_reference_actions():
    from hydroshield.evaluation.fact_order_cases import CASES, ReviewAction
    from hydroshield.evaluation.fact_order_eval import evaluate

    calls = []

    def handle(request):
        body = json.loads(request.content)
        assert str(request.url) == f"{BASE_URL}/chat/completions"
        assert body["provider"]["only"] == [DEFAULT_PROVIDER]
        assert body["provider"]["allow_fallbacks"] is False
        assert body["provider"]["require_parameters"] is True
        assert body["provider"]["zdr"] is True
        assert body["provider"]["data_collection"] == "deny"
        assert body["provider"]["max_price"] == {"prompt": 0.5, "completion": 2}
        assert body["max_completion_tokens"] == 80
        assert "tools" not in body and body["usage"]["include"] is True
        packet = json.loads(body["messages"][1]["content"])
        case = CASES[len(calls)]
        assert packet == {
            "source_id": case.case_id,
            "task": case.task,
            "facts": {"observed": case.observed, "missing": case.missing},
        }
        assert body["response_format"]["json_schema"]["schema"]["properties"][
            "source_id"
        ]["enum"] == [case.case_id]
        calls.append(case.case_id)
        if case.case_id == "syn-optical-mask":
            # A valid model response can still lead with the wrong fact.
            return completion(case.case_id, "observed")
        if case.case_id == "syn-rain-trend":
            return completion(case.case_id, "observed", extra={"summary": "invented"})
        choice = (
            "missing"
            if case.reference_action == ReviewAction.REQUEST_MISSING_EVIDENCE
            else "observed"
        )
        return completion(case.case_id, choice)

    with mock_client(handle) as client:
        report = evaluate(client, DEFAULT_MODEL, DEFAULT_PROVIDER)
    result = report["results"]
    assert len(calls) == result["openrouter_attempted"] == 12
    assert result["fixed_matches"] == 5
    assert result["openrouter_matches_with_fallback"] == 10
    assert result["first_fact_actions_changed"] == 7
    assert result["improved"] == 6 and result["regressed"] == 1
    assert result["openrouter_accepted"] == 11
    assert result["openrouter_failed"] == 1
    assert result["failures"] == {"INVALID_SCHEMA": 1}
    assert result["known_openrouter_cost_usd"] == 0.0012
    assert result["cost_unreported_count"] == 0
    assert result["full_evidence_actions_changed"] == 0
    for case in report["cases"]:
        assert sorted(case["fixed"]["wording"]) == sorted(
            case["openrouter"]["displayed_wording"]
        )


def test_auth_failure_stops_batch_and_cost_stays_unknown():
    from hydroshield.evaluation.fact_order_eval import evaluate

    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            401, json={"error": {"message": "untrusted upstream detail"}}
        )

    with mock_client(handle) as client:
        report = evaluate(client, DEFAULT_MODEL, DEFAULT_PROVIDER)
    result = report["results"]
    assert len(calls) == 1
    assert result["failures"] == {"HTTP_401": 1}
    assert result["openrouter_unattempted"] == 11
    assert result["openrouter_matches_with_fallback"] == 5
    assert result["known_openrouter_cost_usd"] is None
    assert result["cost_unreported_count"] == 1
    assert "untrusted upstream detail" not in json.dumps(report)


@pytest.mark.parametrize(
    ("case_id", "lead", "finish", "failure"),
    [
        ("wrong-case", "missing", "stop", "WRONG_SOURCE_ID"),
        ("syn-rain-pixels", "unexpected", "stop", "INVALID_SCHEMA"),
        ("syn-rain-pixels", "missing", "length", "INCOMPLETE_OR_REFUSED"),
    ],
)
def test_failed_completion_retains_reported_cost_without_using_output(
    case_id, lead, finish, failure
):
    from hydroshield.evaluation.fact_order_cases import CASES
    from hydroshield.evaluation.fact_order_eval import request_order

    with mock_client(lambda _: completion(case_id, lead, finish=finish)) as client:
        attempt = request_order(client, CASES[0], DEFAULT_MODEL, DEFAULT_PROVIDER)
    assert attempt.failure == failure
    assert attempt.accepted_lead is None
    assert attempt.cost_usd == 0.0001
