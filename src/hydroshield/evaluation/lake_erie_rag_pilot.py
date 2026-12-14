"""Replay the frozen public Lake Erie retrieval and extraction pilot locally."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter, field_validator

from backend.app.rag.chunking import chunk_approved_text
from backend.app.rag.presentation import _scoped_excerpts
from backend.app.rag.qdrant_store import QdrantEvidenceStore
from backend.app.release import ReleaseRuntime
from backend.app.schemas import EvidenceSearchRequest
from hydroshield.evaluation.rag_agent_metrics import retrieval_metrics
from hydroshield.pipelines.prepare_satellite_context import sha256_file
from hydroshield.release_bundle import ReleaseValidation


FIXTURE = "public-lake-erie-replay-fixture"
FIELDS = {
    "ctd_dissolved_oxygen": "Field dissolved oxygen",
    "ctd_temp": "Field water temperature",
    "turbidity": "Field turbidity",
    "extracted_chla": "Laboratory extracted chlorophyll-a",
    "dissolved_microcystin": "Laboratory dissolved microcystin",
    "particulate_microcystin": "Laboratory particulate microcystin",
}
ANSWER_FORMAT = {
    "type": "object", "required": ["answer", "citations"], "additionalProperties": False,
    "properties": {
        "answer": {"type": ["string", "null"]},
        "citations": {"type": "array", "maxItems": 1, "items": {"type": "string"}},
    },
}
TYPED_ANSWER_FORMAT = {
    "anyOf": [
        {
            "type": "object", "required": ["answer", "citations"], "additionalProperties": False,
            "properties": {
                "answer": {"type": "null"},
                "citations": {"type": "array", "maxItems": 0},
            },
        },
        {
            "type": "object", "required": ["answer", "citations"], "additionalProperties": False,
            "properties": {
                "answer": {"type": "string", "minLength": 1},
                "citations": {
                    "type": "array", "minItems": 1, "maxItems": 1,
                    "items": {"type": "string", "minLength": 1},
                },
            },
        },
    ],
}


class FieldLookup(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    field: str
    representation: Literal["measured_value", "reporting_flag"]

    @field_validator("field")
    @classmethod
    def known_field(cls, value: str) -> str:
        if value not in FIELDS:
            raise ValueError("unknown archive field")
        return value


class MiniLM:
    def __init__(self, snapshot: Path):
        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(2)
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
        self.model = AutoModel.from_pretrained(snapshot, local_files_only=True, use_safetensors=True).eval()

    def __call__(self, text: str) -> list[float]:
        inputs = self.tokenizer(text, return_tensors="pt", truncation=True, max_length=256)
        with self.torch.inference_mode():
            tokens = self.model(**inputs).last_hidden_state
            mask = inputs["attention_mask"].unsqueeze(-1)
            pooled = (tokens * mask).sum(dim=1) / mask.sum(dim=1)
            return self.torch.nn.functional.normalize(pooled)[0].tolist()


def _value(observation: dict, *, preserve_precision: bool) -> str:
    qualifier = observation["qualifier"]
    amount = observation["value"]
    if amount is None and qualifier == "BDL":
        return qualifier
    number = format(Decimal(str(amount)).normalize(), "f") if preserve_precision else f"{amount:g}"
    return f"{'' if qualifier == '=' else qualifier + ' '}{number} {observation['unit']}"


def _corpus(
    records: list[dict], reference: dict, plan: dict, start: datetime, store: QdrantEvidenceStore,
    *, retain_observations: bool = False,
):
    docs, policies = {}, []
    forward = "source_publication" in reference
    revision = "manifest-v4" if forward else "manifest-v3"
    sites = set(plan["holdout_sites"])
    if sites & {row["site_id"] for row in records if row["proposed_split"] == "development"}:
        raise ValueError("reserved site appears in development")
    for row in records:
        site, day = row["site_id"], row["visit_group_id"]
        if site not in sites or not day.startswith(plan["collection_year"] + "-"):
            continue
        if row["proposed_split"] != plan["split"] or (site, day) in docs:
            raise ValueError(f"unreserved or ambiguous corpus record: {site} {day}")
        observations = {
            field: value for field, value in (row["field_measurements"] | row["laboratory_outcomes"]).items()
            if value is not None and field in FIELDS
        }
        values = {field: _value(value, preserve_precision=forward) for field, value in observations.items()}
        date = datetime.fromisoformat(day)
        text = "\n".join([
            f"Lake Erie station {site}. Local collection date {day} ({date:%B} {date.day}, {date.year}).",
            *(f"{description}: {values[field]}" for field, description in FIELDS.items() if field in values),
        ])
        record_id = row["record_id"]
        if forward:
            uri = reference["source_publication"]
        else:
            accession = record_id.split(":")[1]
            uri = reference["reference"] if accession == reference["accession"] else (
                f"https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.nodc:{accession}"
            )
        chunk, = chunk_approved_text(record_id, revision, text)
        policy = {
            "policy_id": record_id, "revision": revision, "basin_id": site, "jurisdiction": FIXTURE,
            "source_uri": uri, "approved_by": FIXTURE, "content_sha256": chunk.sha256,
            "effective_from_utc": start.isoformat(), "effective_to_utc": "", "allowed_actions": [],
        }
        store.upsert_sop(
            record_id, chunk.text, site, FIXTURE, policy["revision"], start, None, uri, FIXTURE,
            chunk.sha256, [], point_external_id=chunk.chunk_id, chunk_index=chunk.index, chunk_sha256=chunk.sha256,
        )
        docs[site, day] = {
            "site": site, "day": day, "chunk_id": chunk.chunk_id, "record_id": record_id,
            "source_uri": uri, "sha256": chunk.sha256, "text": chunk.text, "values": values,
        }
        if retain_observations:
            docs[site, day]["observations"] = observations
        if forward:
            docs[site, day]["source_csv_row"] = row["source_csv_row"]
            docs[site, day]["source_csv_sha256"] = reference["inputs_sha256"]["GLERL_CURRENT_WEEKLY.csv"]
        policies.append(policy)
    release = ReleaseRuntime(
        validation=ReleaseValidation(
            ready=True, release_id=FIXTURE, blockers=(),
            bundle={
                "feature_flags": {"rag": True},
                "approved_scopes": [{"basin_id": site, "jurisdiction": FIXTURE} for site in sorted(sites)],
            },
        ),
        bundle_path=Path("in-memory-research-fixture"), policies=tuple(policies),
    )
    return docs, release


def _verify_forward_reference(plan: dict, manifest_path: Path, reference: dict, docs: dict) -> None:
    source = manifest_path.with_name("GLERL_CURRENT_WEEKLY.csv")
    digest = sha256_file(source)
    if digest != plan["source_csv_sha256"] or digest != reference["inputs_sha256"][source.name]:
        raise ValueError("publisher CSV bytes do not match the plan and manifest")
    with source.open(encoding="utf-8-sig", newline="") as stream:
        rows = dict(enumerate(csv.DictReader(stream), 2))
    for case in plan["cases"]:
        field = case["field"]
        if field is None:
            answer_key = case.get("abstention_reference")
            if answer_key is None:
                continue
            if case["category"] != "missing_numeric_amount" or answer_key["raw_value"] != "BDL":
                raise ValueError(f"unsupported abstention reference for {case['id']}")
            field, expected = answer_key["field"], "BDL"
        else:
            answer_key = case["reference"]
            expected = answer_key["answer"]
        doc = docs[case["site"], case["day"]]
        row = rows[answer_key["source_csv_row"]]
        if (
            doc["source_csv_row"] != answer_key["source_csv_row"]
            or row["Site"] != case["site"]
            or datetime.strptime(row["Date"], "%m/%d/%Y").date().isoformat() != case["day"]
            or row["Sample_Depth_category"] != "S"
            or row[answer_key["source_column"]].strip() != answer_key["raw_value"]
            or doc["values"][field] != expected
        ):
            raise ValueError(f"publisher answer differs for {case['id']}")


def _chat(
    client: httpx.Client, plan: dict, question: str, excerpts: list[dict], *, typed_answer: bool
) -> dict:
    response = client.post("/api/chat", json={
        "model": plan["model"], "think": plan["think"], "stream": False,
        "format": TYPED_ANSWER_FORMAT if typed_answer else ANSWER_FORMAT,
        "keep_alive": "2m", "options": {
            "temperature": plan["temperature"], "seed": plan["seed"], "num_ctx": 4096, "num_predict": 128,
        },
        "messages": [
            {"role": "system", "content": plan["system"]},
            {"role": "user", "content": json.dumps({"question": question, "excerpts": excerpts})},
        ],
    })
    response.raise_for_status()
    return _decode_answer(response.json()["message"]["content"], typed_answer=typed_answer)


def _decode_answer(content: str, *, typed_answer: bool) -> dict:
    try:
        answer = json.loads(content)
        if not (
            isinstance(answer, dict) and answer.keys() == {"answer", "citations"}
            and (answer["answer"] is None or isinstance(answer["answer"], str))
            and isinstance(answer["citations"], list)
            and len(answer["citations"]) <= 1
            and all(isinstance(item, str) for item in answer["citations"])
        ):
            raise ValueError("response does not match the answer schema")
        if typed_answer:
            value, citations = answer["answer"], answer["citations"]
            if value is None:
                if citations:
                    raise ValueError("an abstention cannot carry a citation")
            elif value.strip().casefold() in {"", "null"} or not citations or not citations[0].strip():
                raise ValueError("an answer needs text and a citation")
        return {**answer, "status": "generated"}
    except ValueError:
        return {"status": "schema_failure", "content": content}


def _model_digest(client: httpx.Client, name: str) -> str:
    response = client.get("/api/tags")
    response.raise_for_status()
    digest, = (model["digest"] for model in response.json()["models"] if model["name"] == name)
    return digest


def _lookup_answer(request: FieldLookup | None, record: dict | None, ranked: list[str]) -> dict:
    if record is None or ranked != [record["chunk_id"]]:
        return {"answer": None, "citations": [], "status": "scope_or_time_abstention"}
    if request is not None and (observation := record["observations"].get(request.field)) is not None:
        amount, qualifier = observation["value"], observation["qualifier"]
        if request.representation == "reporting_flag":
            answer = "BDL" if amount is None and qualifier == "BDL" else None
        else:
            answer = record["values"][request.field] if amount is not None and qualifier == "=" else None
        if answer is not None:
            return {"answer": answer, "citations": ranked, "status": "archive_lookup"}
    return {"answer": None, "citations": [], "status": "field_value_unavailable"}


def _case(
    case, plan, docs, release, store, client, top_k, *, exact_collection_date, typed_answer, lookup_requests,
):
    scope = plan["corpus"]
    record = docs.get((case["site"], case["day"]))
    applicable_ids = None
    if exact_collection_date:
        # This run represents an explicit site/date selection supplied by the caller.
        applicable_ids = [record["record_id"]] if record else []
    query = EvidenceSearchRequest(
        query_text=case["question"], basin_id=case["site"], jurisdiction=FIXTURE, limit=top_k,
        case_time_utc=case.get("as_of", scope["accessed_at"]), applicable_policy_ids=applicable_ids,
    )
    hits = _scoped_excerpts(query, release, store)
    ranked = [hit.chunk_id for hit in hits]
    if lookup_requests is not None:
        request = lookup_requests[case["id"]]
        answer = _lookup_answer(request, record, ranked)
        answer["lookup_request"] = request.model_dump(mode="json") if request is not None else None
    elif hits:
        context = [{"id": hit.chunk_id, "text": hit.text} for hit in hits]
        answer = _chat(client, plan["generation"], case["question"], context, typed_answer=typed_answer)
    else:
        answer = {"answer": None, "citations": [], "status": "scope_or_time_abstention"}
    result = {
        **case, "ranked_ids": ranked, "output": answer,
        "scope_leakage": any(
            hit not in {doc["chunk_id"] for doc in docs.values() if doc["site"] == case["site"]} for hit in ranked
        ),
        "invalid_citation": any(citation not in ranked for citation in answer.get("citations", [])),
    }
    if case["field"] is None:
        return {**result, "correct_abstention": answer.get("status") != "schema_failure"
                and answer.get("answer") is None and answer["citations"] == []}
    doc = docs[case["site"], case["day"]]
    expected = doc["values"][case["field"]]
    correct_citation = answer.get("citations") == [doc["chunk_id"]]
    return {
        **result, "expected_answer": expected, "expected_citation": doc["chunk_id"],
        "retrieval": retrieval_metrics(ranked, [doc["chunk_id"]], k=top_k),
        "correct_citation": correct_citation,
        "correct_grounded_answer": correct_citation and answer.get("answer") == expected,
    }


def evaluate(
    plan_path: Path, manifest_path: Path, snapshot: Path, *, exact_collection_date: bool = False,
    ollama_port: int = 11434, typed_answer: bool = False, lookup_path: Path | None = None,
) -> dict:
    plan = json.loads(plan_path.read_bytes())
    manifest = json.loads(manifest_path.read_bytes())
    if sha256_file(manifest_path) != plan["manifest_sha256"] or snapshot.name != plan["retrieval"]["revision"]:
        raise ValueError("unexpected corpus or retrieval model snapshot")
    forward = plan["schema_version"] == 2
    if forward and manifest["manifest_version"] != 4:
        raise ValueError("the forward plan requires manifest v4")
    if not 1 <= ollama_port <= 65535:
        raise ValueError("invalid loopback Ollama port")
    lookup_requests, lookup_digest = None, None
    if lookup_path is not None:
        if not forward or not exact_collection_date or typed_answer:
            raise ValueError("archive lookup requires the forward cohort and exact-date retrieval")
        lookup_bytes = lookup_path.read_bytes()
        lookup_digest = sha256(lookup_bytes).hexdigest()
        if lookup_digest != plan.get("lookup_request_sha256"):
            raise ValueError("lookup requests differ from the frozen plan")
        lookup_requests = TypeAdapter(dict[str, FieldLookup | None]).validate_json(lookup_bytes)
        case_ids = [row["id"] for row in plan["cases"]]
        if len(case_ids) != len(lookup_requests) or set(case_ids) != lookup_requests.keys():
            raise ValueError("each question needs one caller lookup request")
    weight_sha = sha256_file(snapshot / "model.safetensors")
    tokenizer_sha = sha256_file(snapshot / "tokenizer.json")
    if forward and (weight_sha, tokenizer_sha) != (
        plan["retrieval"]["retrieval_model_weight_sha256"], plan["retrieval"]["retrieval_tokenizer_sha256"],
    ):
        raise ValueError("retrieval weights or tokenizer differ from the frozen plan")
    corpus = plan["corpus"]
    top_k = plan["retrieval"]["top_k"]
    store = QdrantEvidenceStore(":memory:", embedding_model=plan["retrieval"]["model"], text_embedder=MiniLM(snapshot))
    try:
        start = datetime.fromisoformat(corpus["snapshot_available_from"])
        reference = manifest["forward_scope"] if forward else manifest["source"]
        docs, release = _corpus(
            manifest["records"], reference, corpus, start, store, retain_observations=lookup_requests is not None,
        )
        if forward:
            _verify_forward_reference(plan, manifest_path, reference, docs)

        def score(client):
            return [
                _case(row, plan, docs, release, store, client, top_k, exact_collection_date=exact_collection_date,
                      typed_answer=typed_answer, lookup_requests=lookup_requests)
                for row in plan["cases"]
            ]

        digest = None
        if lookup_requests is not None:
            cases = score(None)
        else:
            with httpx.Client(base_url=f"http://127.0.0.1:{ollama_port}", trust_env=False, timeout=55) as client:
                name = plan["generation"]["model"]
                digest = _model_digest(client, name)
                if forward and digest != plan["generation"]["digest"]:
                    raise ValueError("generator differs from the frozen plan")
                cases = score(client)
                if _model_digest(client, name) != digest:
                    raise ValueError("generator changed during scoring")
    finally:
        store.close()
    known = [row for row in cases if row["field"] is not None]
    expected_abstentions = [row for row in cases if row["field"] is None]
    report = {
        "schema_version": 1, "review_status": plan["review_status"],
        **({"answer_contract": "typed_answer_or_abstention"} if typed_answer else {}),
        **({"answer_contract": "caller_selected_field", "lookup_requests_sha256": lookup_digest}
           if lookup_requests is not None else {}),
        **({"comparison": "post-hoc replay on the same questions with caller-supplied collection date"}
           if exact_collection_date and not forward else {}),
        "manifest_sha256": plan["manifest_sha256"], "questions_sha256": sha256_file(plan_path),
        "dependencies": {name: version(name) for name in ("qdrant-client", "transformers", "torch", "httpx")},
        "retrieval_model_weight_sha256": weight_sha,
        "retrieval_tokenizer_sha256": tokenizer_sha,
        "generation_model_digest": digest,
        "corpus_documents_per_site": dict(Counter(row["site"] for row in docs.values())),
        "documents": sorted(docs.values(), key=lambda row: (row["site"], row["day"])),
        "metrics": {
            "answerable_cases": len(known),
            "mean_retrieval": {
                metric: sum(row["retrieval"][metric] for row in known) / len(known)
                for metric in known[0]["retrieval"]
            },
            "correct_citations": sum(row["correct_citation"] for row in known),
            "correct_grounded_answers": sum(row["correct_grounded_answer"] for row in known),
            "expected_abstentions": len(expected_abstentions),
            "correct_abstentions": sum(row["correct_abstention"] for row in expected_abstentions),
            "scope_or_time_abstentions": sum(row["output"]["status"] == "scope_or_time_abstention" for row in cases),
            "invalid_citations": sum(row["invalid_citation"] for row in cases),
            "scope_leaks": sum(row["scope_leakage"] for row in cases),
            "schema_failures": sum(row["output"]["status"] == "schema_failure" for row in cases),
        },
        "cases": cases,
    }
    if forward:
        stats = report["metrics"]
        flags = [case for case in known if case["category"] == "reporting_flag"]
        flag_hits = sum(case["correct_grounded_answer"] for case in flags)
        visit_by_chunk = {document["chunk_id"]: location for location, document in docs.items()}
        wrong_visit_citations = sum(any(
            citation in visit_by_chunk and visit_by_chunk[citation] != (case["site"], case["day"])
            for citation in case["output"].get("citations", [])
        ) for case in cases)
        stats.update(reporting_flags=len(flags), correct_reporting_flags=flag_hits,
                     wrong_visit_citations=wrong_visit_citations)
        wrong_visit_hits = 0
        if lookup_requests is not None:
            wrong_visit_hits = sum(
                visit_by_chunk.get(chunk_id) != (case["site"], case["day"])
                for case in cases for chunk_id in case["ranked_ids"]
            )
            stats["wrong_visit_retrieval_hits"] = wrong_visit_hits
        criteria = plan["acceptance"]
        accepted = (
            stats["mean_retrieval"][f"recall@{top_k}"] >= criteria["minimum_recall_at_5"]
            and stats["correct_grounded_answers"] / len(known) >= criteria["minimum_exact_grounded_fraction"]
            and (not criteria["all_reporting_flags_correct"] or flag_hits == len(flags))
            and (not criteria["all_expected_abstentions_correct"]
                 or stats["correct_abstentions"] == len(expected_abstentions))
            and stats["invalid_citations"] + stats["scope_leaks"] + wrong_visit_citations + wrong_visit_hits
            <= criteria["invalid_citations_or_scope_leaks_allowed"]
        )
        report.update(
            schema_version=2, source_csv_sha256=plan["source_csv_sha256"],
            comparison="caller-supplied exact collection date" if exact_collection_date else "site-scoped vector ranking",
            decision="READY_FOR_INDEPENDENT_QUESTION_REVIEW" if accepted else "HOLD_ADVANCEMENT",
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("questions", "manifest", "snapshot", "output"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--exact-collection-date", action="store_true")
    parser.add_argument("--ollama-port", type=int, default=11434)
    answer_mode = parser.add_mutually_exclusive_group()
    answer_mode.add_argument("--typed-answer", action="store_true")
    answer_mode.add_argument("--lookup-requests", type=Path)
    args = parser.parse_args()
    result = evaluate(
        args.questions, args.manifest, args.snapshot, exact_collection_date=args.exact_collection_date,
        ollama_port=args.ollama_port, typed_answer=args.typed_answer, lookup_path=args.lookup_requests,
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
