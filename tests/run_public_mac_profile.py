"""Offline public sample QA using the same verified Mac model as the signed fixture.

The application default remains unchanged. This standalone process explicitly tests
a second, fixed model revision. It cannot serve other requests or publish results.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from signed_review_models import MODEL, WEIGHTS, isolated_ollama
from hydroshield.pipelines import local_review as workflow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=Path("../HydroShield-data"))
    args = parser.parse_args()
    out = args.out.resolve()
    if out.exists():
        raise FileExistsError(out)
    if workflow.MODEL != MODEL or WEIGHTS != "3b6225ff07117608fdd54a729806671494c57980272eab2b7e7dd2b972423c1c":
        raise ValueError("Unexpected Mac QA profile")
    default = workflow.MODEL_SHA
    with isolated_ollama() as client:
        # The context verifies the entire model cache, including every blob, before startup.
        # Use this specific, previously tested fixture revision independently of the default.
        if workflow._model_digest(client, MODEL) != WEIGHTS:
            raise ValueError("Unverified local model")
        try:
            workflow.MODEL_SHA = WEIGHTS
            receipt = workflow.run(args.data.resolve(strict=True), out, client.base_url.port)
        finally:
            workflow.MODEL_SHA = default
    profile = {
        "profile": "LOCAL_QA_ONLY", "application_default_sha256": default, "tested_sha256": WEIGHTS,
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "evidence_sha256": sha256((out / "evidence.json").read_bytes()).hexdigest(),
        "deployment_authorized": False, "application_default_modified_on_disk": False,
    }
    with (out / "profile.json").open("x") as f:
        json.dump(profile, f, indent=2, sort_keys=True)
        f.write("\n")
    normal, trigger = [receipt["runs"][k] for k in ("normal", "trigger")]
    rag = trigger["rag"]
    if (receipt["approval"] is not None or receipt["external_action"]
            or receipt["review"] != "PENDING_HUMAN_REVIEW"
            or normal["rag"]["ollama"]["attempted"]
            or trigger["case"]["trigger_source_kinds"] != ["iot"]
            or rag["ollama"].get("model_sha256") != WEIGHTS
            or rag["ollama"]["accepted"] is not True
            or rag["response"]["text"] != workflow.PROCEDURES["CHECK"]
            or list(rag["response"]["cited_chunk_ids"]) != ["CHECK@v1#chunk-0000"]):
        raise SystemExit("The local public-sample QA profile did not pass")
    print("Verified scoped local citation and pending disposition")


if __name__ == "__main__":
    main()
