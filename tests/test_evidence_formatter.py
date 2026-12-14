import json

import pytest

from hydroshield.pipelines.evaluate_evidence_formatter import Case, measure, variable_name_reply
from hydroshield.pipelines.train_evidence_formatter import (
    Example, check_splits, score, summarize,
)


def example(**updates):
    return Example.model_validate({
        "id": "1", "source": "test source", "group": "a", "observation": "Rainfall rate",
        "intent": "precipitation", **updates,
    })


@pytest.mark.parametrize("value", [
    '```json\n{"intent":"precipitation","confidence":1.0}\n```',
    '{"intent":"precipitation","intent":"chlorophyll","confidence":1.0}',
    '{"intent":"precipitation","confidence":NaN}',
])
def test_non_contract_json_cannot_score(value):
    result = score(example(), value)
    assert not result["valid_json"]
    assert not result["correct"]


def test_accuracy_and_schema_keep_different_denominators():
    responses = [
        '{"intent":"precipitation","confidence":1.0}',
        '{"intent":"chlorophyll","confidence":0.8}',
        '{"intent":"precipitation","confidence":"1.0"}',
        "plain text",
    ]
    results = summarize([score(example(), response) for response in responses])
    assert results["accuracy"] == 0.5
    assert results["valid_json_rate"] == 0.75
    assert results["schema_pass_rate"] == 0.5
    assert results["accuracy_on_schema"] == 0.5
    assert results["avg_confidence_valid"] == 0.9


def test_no_schema_rows_has_an_undefined_conditional_metric():
    result = summarize([score(example(), "plain text")])
    assert result["accuracy_on_schema"] is None
    assert result["avg_confidence_valid"] is None
    json.dumps(result, allow_nan=False)


def test_heldout_group_overlap_is_rejected():
    with pytest.raises(ValueError, match="groups overlap"):
        check_splits([example()], [example(id="2", observation="Another reading")])


def test_wording_challenge_counts_forced_answers_and_schema_failures():
    def case(id, intent):
        return Case(
            id=id, intent=intent, source="test", source_record=id, group="fixture",
            language="en", observation="Required evidence",
        )

    report = measure(
        [case("valid", "precipitation"), case("invalid", "precipitation"), case("forced", None)],
        ['{"intent":"precipitation","confidence":1.0}', '{"intent":"precipitation","confidence":"1"}',
         '{"intent":"chlorophyll","confidence":0.99}'],
    )["overall"]
    assert report == {
        "supported": 2,
        "valid_supported": 1,
        "correct_with_schema": 1,
        "out_of_scope": 1,
        "out_of_scope_valid_reply": 1,
        "high_confidence_wrong_or_out_of_scope": 1,
    }
    assert variable_name_reply("Dissolved oxygen and chlorophyll in a mixed reading.") == ""
