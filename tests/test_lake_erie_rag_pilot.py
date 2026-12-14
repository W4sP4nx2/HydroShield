import json

import pytest
from pydantic import ValidationError

from hydroshield.evaluation.lake_erie_rag_pilot import FieldLookup, _decode_answer, _lookup_answer


@pytest.mark.parametrize(
    ("answer", "citations", "accept"),
    [
        (None, [], True),
        ("BDL", ["record#chunk-0000"], True),
        ("0.14 ug/L", ["record#chunk-0000"], True),
        ("null", [], False),
        (" NULL ", ["record#chunk-0000"], False),
        (None, ["record#chunk-0000"], False),
        ("0.14 ug/L", [], False),
        ("0.14 ug/L", [""], False),
    ],
)
def test_typed_archive_answer_or_abstention(answer, citations, accept):
    content = json.dumps({"answer": answer, "citations": citations})
    result = _decode_answer(content, typed_answer=True)
    if accept:
        assert result == {"answer": answer, "citations": citations, "status": "generated"}
    else:
        assert result == {"content": content, "status": "schema_failure"}


def test_historical_replay_preserves_quoted_null_for_scoring():
    content = '{"answer":"null","citations":[]}'
    assert _decode_answer(content, typed_answer=False) == {
        "answer": "null",
        "citations": [],
        "status": "generated",
    }


@pytest.mark.parametrize(
    ("number", "qualifier", "representation", "expected"),
    [
        (0, "=", "measured_value", "0 ug/L"),
        (0.14, "=", "measured_value", "0.14 ug/L"),
        (None, "BDL", "measured_value", None),
        (None, "BDL", "reporting_flag", "BDL"),
        (0.14, "<", "measured_value", None),
        (0.14, "=", "reporting_flag", None),
        (None, "=", "measured_value", None),
    ],
)
def test_archive_lookup_checks_stored_qualifier(number, qualifier, representation, expected):
    field = "dissolved_microcystin"
    display = "BDL" if qualifier == "BDL" else f"{number} ug/L"
    record = {
        "chunk_id": "site-day#chunk-0000",
        "observations": {field: {"value": number, "qualifier": qualifier}},
        "values": {field: display},
    }
    request = FieldLookup(field=field, representation=representation)
    result = _lookup_answer(request, record, [record["chunk_id"]])
    assert result["answer"] == expected
    assert result["citations"] == ([record["chunk_id"]] if expected is not None else [])


@pytest.mark.parametrize("ranked", [[], ["other-day"], ["site-day", "other-day"]])
def test_archive_lookup_requires_only_the_scoped_visit(ranked):
    request = FieldLookup(field="ctd_temp", representation="measured_value")
    assert _lookup_answer(request, {"chunk_id": "site-day"}, ranked) == {
        "answer": None,
        "citations": [],
        "status": "scope_or_time_abstention",
    }


def test_unknown_or_unavailable_archive_field():
    record = {"chunk_id": "site-day", "observations": {}, "values": {}}
    request = FieldLookup(field="ctd_temp", representation="measured_value")
    for value in (None, request):
        assert _lookup_answer(value, record, ["site-day"]) == {
            "answer": None,
            "citations": [],
            "status": "field_value_unavailable",
        }
    with pytest.raises(ValidationError, match="unknown archive field"):
        FieldLookup(field="ecoli", representation="measured_value")
