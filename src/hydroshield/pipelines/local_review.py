"""Build a local-only, pending human review from the ADR-017 public samples."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from dataclasses import asdict
from datetime import datetime, UTC
from hashlib import sha256
import json
from importlib.metadata import version
import os
from pathlib import Path
from time import perf_counter

import httpx

from backend.app.rag.presentation import (
    PresentationSpec,
    PresentationText,
    present_scoped_evidence,
)
from backend.app.rag.qdrant_store import QdrantEvidenceStore
from backend.app.schemas import EvidenceSearchRequest
from hydroshield.evaluation.lake_erie_rag_pilot import (
    MiniLM,
    _model_digest,
)
from hydroshield.evaluation import local_optical
from hydroshield.pipelines.local_cases import (
    FIXTURE,
    PROCEDURES,
    assemble,
    build_release,
    observations,
)

MODEL = "qwen3.5:4b"
MODEL_SHA = "7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13"
ENCODER = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
ENCODER_SHA = "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db"
QUESTION = "Which procedure applies to a persistent turbidity flag from the sensor? Return the full sentence or sentences from the text field in answer and the source id in citations."
SYSTEM = (
    "Offline test with unrelated samples. Select the procedure for the sensor flag. "
    "Copy one matching excerpt verbatim into answer. Copy that excerpt's exact id "
    "into citations as a one-element list. No interpretation or extra text. "
    "If absent, return null and empty citations."
)


def encode(record):
    return json.dumps(record, sort_keys=True, allow_nan=False, indent=2).encode()


def chat(client, packet, excerpts, audit):
    audit["attempted"] = True
    if _model_digest(client, MODEL) != MODEL_SHA:
        raise ValueError("unverified model digest")
    audit["model_sha256"] = MODEL_SHA
    prompt = dict(
        sample=packet,
        question=QUESTION,
        excerpts=[{"id": x.chunk_id, "text": x.text} for x in excerpts],
    )
    audit["prompt_sha256"] = sha256(encode(prompt)).hexdigest()
    # Constrain each field to retrieved material, while preserving an abstention.
    schema = {
        "type": "object",
        "required": ["answer", "citations"],
        "additionalProperties": False,
        "properties": {
            "answer": {"enum": [e.text for e in excerpts] + [None]},
            "citations": {
                "type": "array",
                "maxItems": 1,
                "items": {"type": "string", "enum": [e.chunk_id for e in excerpts]},
            },
        },
    }
    response = client.post(
        "/api/chat",
        json={
            "model": MODEL,
            "stream": False,
            "think": False,
            "keep_alive": 0,
            "format": schema,
            "options": {
                "temperature": 0,
                "seed": 42,
                "num_ctx": 2048,
                "num_predict": 140,
            },
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(prompt)},
            ],
        },
    )
    response.raise_for_status()
    result = response.json()
    if (
        result.get("model") != MODEL
        or not result.get("done")
        or result.get("done_reason") != "stop"
    ):
        raise ValueError("incomplete generation")
    audit.update(
        generated=True,
        output_tokens=result.get("eval_count"),
        duration_ns=result.get("total_duration"),
    )
    return json.loads(result["message"]["content"])


def retrieve(item, release, store, client):
    case = item["case"]
    audit = dict(model=MODEL, attempted=False, generated=False, accepted=False)
    if not case["rag_eligible"]:
        return dict(status="skipped", reason="No eligible case", ollama=audit)
    if case["trigger_source_kinds"] != ["iot"]:
        raise ValueError("Expected only a sensor trigger")
    records = item["replay_input"]["records"]
    packet = {
        "scope": "simulated, separate sites and dates, no combined event",
        "sensor_FNU": [r["value"] for r in records if r["source_kind"] == "iot"],
        "flagged_readings": len(case["trigger_record_ids"]),
        "camera": case["vision_context_status"],
        "satellite_event": "INDETERMINATE",
        "satellite_usable_fraction": next(
            r["value"] for r in records if r["source_kind"] == "climate"
        ),
        "camera_example_water_fraction": item["camera_example_water_fraction"],
    }
    request = EvidenceSearchRequest(
        query_text=QUESTION,
        basin_id=case["basin_id"],
        jurisdiction=case["jurisdiction"],
        case_time_utc=case["case_time_utc"],
        applicable_policy_ids=case["applicable_policy_ids"],
        limit=3,
    )
    spec = PresentationSpec(
        task="summary",
        language="en",
        provider="ollama-loopback",
        model=MODEL,
        prompt_revision=sha256(SYSTEM.encode()).hexdigest(),
        index_revision=FIXTURE,
    )

    def extract(spec, evidence):
        allowed = {
            f"{k}@v1#chunk-0000": PROCEDURES[k] for k in case["applicable_policy_ids"]
        }
        if any(
            allowed.get(e.chunk_id) != e.text for e in evidence
        ) or "CHECK@v1#chunk-0000" not in {e.chunk_id for e in evidence}:
            raise ValueError("ineligible policy text")
        try:
            answer = chat(client, packet, evidence, audit)
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            audit["error"] = type(error).__name__
            raise
        # This fixture has a known expected instruction. Never display arbitrary model prose.
        if answer != {
            "answer": PROCEDURES["CHECK"],
            "citations": ["CHECK@v1#chunk-0000"],
        }:
            audit["error"] = "unsupported answer or citation"
            raise ValueError(audit["error"])
        return PresentationText(
            task=spec.task,
            language=spec.language,
            text=answer["answer"],
            cited_chunk_ids=tuple(answer["citations"]),
        )

    result = present_scoped_evidence(
        request,
        spec,
        release=release,
        store=store,
        evidence_receipt_sha256=sha256(encode(item)).hexdigest(),
        formatter=extract,
    )
    if any(e.text != PROCEDURES.get(e.chunk_id.split("@")[0]) for e in result.evidence):
        raise ValueError("Unexpected procedure encountered")
    audit["accepted"] = result.text is not None
    return dict(
        status=result.status,
        query=QUESTION,
        packet=packet,
        ollama=audit,
        excerpts=[e.model_dump() for e in result.evidence],
        response=result.text.model_dump() if result.text else None,
    )


def replay(data, optical, store, client):
    source, samples, rule = observations(data)
    release = build_release(store, rule)
    runs = {}
    for branch in ("normal", "trigger"):
        item = assemble(branch, samples[branch], optical, release)
        item["camera_example_water_fraction"] = optical["camera"]["water_fraction"]
        expected = branch == "trigger"
        if item["case"]["rag_eligible"] != expected:
            raise ValueError("Detector or policy gate differed from the frozen fixture")
        item["rag"] = retrieve(item, release, store, client)
        runs[branch] = item
    return dict(sensor=source, rule=asdict(rule), policies=release.policies, runs=runs)


def _prepare(data, out):
    snapshot = (
        Path.home()
        / ".cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots"
        / REVISION
    )
    local_optical.verify(snapshot / "model.safetensors", ENCODER_SHA)
    optical = local_optical.run(data, out)
    encoder = MiniLM(snapshot)
    # This replay has a fixed corpus and one permitted question. Never embed arbitrary text.
    vectors = {text: encoder(text) for text in (*PROCEDURES.values(), QUESTION)}
    return optical, vectors


def run(data: Path, out: Path, port: int):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid loopback port")
    os.environ.update(
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TRANSFORMERS_OFFLINE="1",
        PROJ_NETWORK="OFF",
        TOKENIZERS_PARALLELISM="false",
    )
    t = perf_counter()
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    # The child releases the ONNX, Torch and MiniLM allocations before Ollama loads.
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as worker:
        optical, vectors = worker.submit(_prepare, data, out).result()
    store = QdrantEvidenceStore(
        out / "qdrant", embedding_model=ENCODER, text_embedder=vectors.__getitem__
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            follow_redirects=False,
            timeout=150,
        ) as client:
            packet = replay(data, optical, store, client)
            packet["qdrant"] = dict(
                encoder=ENCODER,
                revision=REVISION,
                encoder_sha256=ENCODER_SHA,
                index=store.index_status(),
            )
    finally:
        store.close()
    packet.update(
        schema_version=1,
        dependencies={
            p: version(p)
            for p in (
                "numpy",
                "torch",
                "rasterio",
                "onnxruntime",
                "transformers",
                "qdrant-client",
                "httpx",
                "segmentation-models-pytorch",
            )
        },
        source_code_sha256={
            p.name: local_optical.sha256_file(p)
            for p in (
                Path(__file__),
                Path(__file__).with_name("local_cases.py"),
                Path(__file__).with_name("local_review_page.py"),
                Path(local_optical.__file__),
                Path(local_optical.sentinel_water.__file__),
            )
        },
        fixture=FIXTURE,
        external_action=False,
        approval=None,
        review="PENDING_HUMAN_REVIEW",
        optical=optical,
        warning="Unrelated samples on a simulated clock. No common event or operating authority.",
        runtime_seconds=perf_counter() - t,
        generated_utc=datetime.now(UTC).isoformat(),
        files={
            p.name: local_optical.sha256_file(p) for p in out.iterdir() if p.is_file()
        },
    )
    raw = encode(packet)
    digest = sha256(raw).hexdigest()
    (out / "evidence.json").write_bytes(raw)
    from hydroshield.pipelines.local_review_page import render

    (out / "review.html").write_text(render(packet, digest), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(out),
                "evidence_sha256": digest,
                "review": packet["review"],
                "ollama": packet["runs"]["trigger"]["rag"]["ollama"],
            },
            indent=2,
        )
    )
    return packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data", type=Path, default=Path.home() / "Desktop/HydroShield-data"
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="A new local output directory"
    )
    parser.add_argument(
        "--port", type=int, default=11489, help="Ollama on IPv4 loopback only"
    )
    args = parser.parse_args()
    result = run(args.data.resolve(strict=True), args.out.resolve(), args.port)
    if not result["runs"]["trigger"]["rag"]["ollama"]["accepted"]:
        raise SystemExit("Human review saved without a validated local model response")


if __name__ == "__main__":
    main()
