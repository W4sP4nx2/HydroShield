"""Read back the stored Mac sample and check evidence, defaults, retrieval and propagation."""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "outputs/Local-review/public"


def check(ok):
    if not ok:
        raise ValueError("Local sample failed verification")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify():
    d = json.loads((HERE / "profile.json").read_bytes())
    check(d["tested_sha256"] == "3b6225ff07117608fdd54a729806671494c57980272eab2b7e7dd2b972423c1c")
    check(d["deployment_authorized"] is d["application_default_modified_on_disk"] is False)
    check(d["runner_sha256"] == digest(ROOT / "tests/run_public_mac_profile.py"))
    check(d["evidence_sha256"] == digest(HERE / "evidence.json"))
    p = json.loads((HERE / "evidence.json").read_bytes())
    check(p["approval"] is None and not p["external_action"] and p["review"] == "PENDING_HUMAN_REVIEW")
    check(p["runs"]["normal"]["rag"]["ollama"]["attempted"] is False)
    check(p["runs"]["trigger"]["case"]["trigger_source_kinds"] == ["iot"])
    rag = p["runs"]["trigger"]["rag"]
    check(rag["ollama"]["model_sha256"] == d["tested_sha256"] and rag["ollama"]["accepted"] is True)
    eligible = {e["chunk_id"]: e["text"] for e in rag["excerpts"]}
    check(set(eligible) == {"CHECK@v1#chunk-0000", "CAMERA@v1#chunk-0000", "CLOUD@v1#chunk-0000"})
    citation, = rag["response"]["cited_chunk_ids"]
    check(citation == "CHECK@v1#chunk-0000" and eligible[citation] == rag["response"]["text"])
    check(p["optical"]["satellite"]["scene_estimate"] is None)
    check(d["evidence_sha256"] in (HERE / "review.html").read_text())
    for name, value in p["files"].items():
        check(Path(name).name == name and digest(HERE / name) == value)
    metrics = p["optical"]["benchmark"]["overall"]["methods"]
    report = json.loads((ROOT / "outputs/Sentinel-test/scores.json").read_bytes())["pooled"]["metrics"]
    for method, original in report.items():
        key = "OmniWaterMask v2" if method.startswith("Omni") else method
        for label in ("true_positive", "false_positive", "false_negative", "true_negative", "valid_pixels", "water_iou"):
            check(metrics[key][label] == original[label])
    print("Verified Mac handoff, retrieval, masks and pooled comparison")


if __name__ == "__main__":
    verify()
