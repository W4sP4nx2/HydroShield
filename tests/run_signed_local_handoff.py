"""Rehearse the signed fixture API with local retrieval and a pending review."""
from __future__ import annotations

import argparse
import json
import secrets
from dataclasses import replace
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.app.auth import Role, RoleAuthorizer
from backend.app.main import build_services, create_app
from backend.app.rag.presentation import PresentationSpec, present_scoped_evidence
from backend.app.rag.qdrant_store import QdrantEvidenceStore
from backend.app.schemas import EvidenceSearchRequest
from hydroshield.release_bundle import sign_bundle
from hydroshield.satellite_receipt import build_public_satellite_receipt, read_pinned_receipt
from run_signed_vision_rehearsal import write_revision
from signed_review_models import (
    EMBEDDER, MODEL, WEIGHTS, allowed_lines, file_hash, local_encoder, ollama_proposal, vetted_formatter,
)
from test_readiness import _record, _test_settings

RECEIPT = Path("configs/public_satellite_context.json")
PIN = "2cd08885620f5c8c844e143b0bcb36683c1b6466018666bc43180899aca7ac46"
SCOPE = {"basin_id": "basin-1", "jurisdiction": "utility-1"}
CASE = dict(**SCOPE, station_id="station-1", case_time_utc="2026-01-01T00:05:00Z")
POLICY = ("Review the synthetic turbidity sequence. Keep camera and satellite evidence "
          "separate. Do not draw operational conclusions.")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def verify_inputs(data_root):
    """Prove the portable context matches all the archived local source files."""
    expected = read_pinned_receipt(RECEIPT, PIN)
    root = data_root / "satellite/itajai_blumenau_research_aoi_v1"
    manifest = root / "receipts/satellite_source_manifest.json"
    check(file_hash(manifest) == expected.manifest_sha256, "Satellite manifest changed")
    check(build_public_satellite_receipt(root) == expected, "Public satellite receipt mismatch")
    return {item["path"]: item["sha256"] for item in json.loads(manifest.read_bytes())["artifacts"]}


def fixture(directory, encoder, embedding_model):
    # Start from the existing deterministic test bundle. Bind a real policy hash
    # and the simulated capture clock before signing inside the temporary folder.
    write_revision(directory, "signed-local-fixture")
    path = directory / "release_bundle.json"
    bundle = json.loads(path.read_bytes())
    for file in bundle["artifacts"]:
        if file["role"] not in {"vision_capture_index", "policy_snapshot"}:
            continue
        target = directory / file["path"]
        body = json.loads(target.read_bytes())
        if file["role"] == "vision_capture_index":
            for frame in body["frames"].values():
                frame["observed_at_utc"] = "2026-01-01T00:04:00Z"
        else:
            policy, = body["policies"]
            policy.update(content_sha256=sha256(POLICY.encode()).hexdigest(),
                          allowed_actions=[POLICY.split(". ")[0] + "."])
        target.write_text(json.dumps(body))
        file["sha256"] = file_hash(target)
    key = secrets.token_bytes(32)
    path.write_text(json.dumps(sign_bundle(bundle, key)))
    settings = replace(_test_settings(directory, path, key),
                       audit_ledger_path=directory / "demo.sqlite", approval_hmac_key=secrets.token_bytes(32),
                       public_satellite_receipt_path=RECEIPT, public_satellite_receipt_sha256=PIN)
    services = build_services(settings)
    check(services.release.ready, "Invalid fixture release")
    services.evidence = QdrantEvidenceStore(settings.qdrant_path, embedding_model, encoder)
    roles = (Role.ANALYST, Role.DATA_STEWARD, Role.VIEWER)
    tokens = {role: secrets.token_hex(32) for role in roles}
    services.authorizer = RoleAuthorizer.from_plaintext_for_tests(
        (token, role.value, [role]) for role, token in tokens.items()
    )
    return services, {role: {"Authorization": f"Bearer {token}"} for role, token in tokens.items()}


def camera_sample(client, services, directory):
    result = client.post("/v1/vision/analyze", json=CASE | {"frame_path": "synthetic_frame.png"})
    camera = result.raise_for_status().json()
    check(camera["status"] == "NEEDS_HUMAN_REVIEW" and camera["alert_card"] is None, "Unexpected alert")
    image = directory / "synthetic_frame.png"
    mask = services.segmenter.inspect_frame(image).water_mask
    capture = camera["capture"].copy()
    capture.pop("frame_bytes")
    check(mask.mean() == camera["vision"]["water_fraction"] and
          file_hash(image) == capture["frame_sha256"], "Frame or mask mismatch")
    record = dict(**capture, source_kind="camera", quality_status="valid",
                  mask_artifact_sha256=sha256(mask.tobytes()).hexdigest(),
                  model_revision=file_hash(directory / "synthetic_shoreline.onnx"),
                  decision_status=camera["status"])
    return record, {"water_fraction": float(mask.mean()), "shape": list(mask.shape), "reason": camera["reason"]}


def measure(client, camera, values, *, normal=False):
    ids = ["control-a", "control-b"] if normal else ["iot-a", "iot-b"]
    sensors = [_record(ids[0], values[0]) | {"observed_at_utc": "2026-01-01T00:00:00Z"},
               _record(ids[1], values[1])]
    data = CASE | {"case_id": "synthetic-normal" if normal else "synthetic-rise",
                   "records": [camera, *sensors]}
    case = client.post("/v1/cases/evaluate", json=data).raise_for_status().json()["case"]
    check(case["evidence_record_ids"] == {"camera": ["capture-1"], "iot": ids},
          "Unexpected evidence scope")
    check(case["vision_context_status"] == camera["decision_status"], "Camera hold lost")
    return case, sensors


def present(client, services, packet, encoder_name, adapter, stats):
    case = packet["case"]
    if not case["rag_eligible"]:
        return {"status": "skipped"}
    check(case["trigger_source_kinds"] == ["iot"] and case["trigger_record_ids"] == ["iot-a", "iot-b"],
          "Only the sustained sensor result may trigger this test")
    request = EvidenceSearchRequest(**SCOPE, query_text="Review synthetic turbidity and camera context",
                                    applicable_policy_ids=case["applicable_policy_ids"],
                                    case_time_utc=CASE["case_time_utc"])
    search = request.model_dump(mode="json")
    path = "/v1/evidence/search"
    foreign = client.post(path, json=search | {"basin_id": "other"})
    check(foreign.status_code == 403, "Cross-scope access")
    early = client.post(path, json=search | {"case_time_utc": "2024-01-01T00:00:00Z"})
    check(early.raise_for_status().json()["count"] == 0, "Policy date failure")
    match, = client.post(path, json=search).raise_for_status().json()["matches"]
    check(match["id"] == "sop-1" and match["payload"]["text"] == POLICY, "Unexpected procedure")
    spec = PresentationSpec(task="summary", language="en", provider="ollama", model=MODEL,
                            prompt_revision="policy-copy-v1", index_revision=encoder_name)

    def format_review(spec, evidence):
        check(len(evidence) == 1 and evidence[0].text == POLICY, "Retrieval mismatch")
        stats["calls"] += 1
        return vetted_formatter(packet, spec, evidence, stats, adapter)

    result = present_scoped_evidence(
        request, spec, release=services.release, store=services.evidence,
        evidence_receipt_sha256=digest(packet), formatter=format_review,
    )
    excerpt, = result.evidence
    check(excerpt.text == POLICY, "No eligible excerpt")
    return {"status": result.status, "excerpt": excerpt.model_dump(), "score": match["score"],
            "formatter_output": result.text.model_dump(mode="json") if result.text else None,
            "wrong_basin_http": foreign.status_code, "pre_effective_hits": 0}


def review(client, auth, packet, result):
    excerpt = result["excerpt"]
    content = result["formatter_output"] or excerpt
    proposal = {"record_type": "EVIDENCE_NOTE", "status": "NEEDS_HUMAN_REVIEW",
                "note": f"{content['text']} [{excerpt['chunk_id']}] Packet SHA-256 {digest(packet)}",
                "evidence_ids": [*packet["case"]["trigger_record_ids"], packet["camera"]["record_id"],
                                 excerpt["chunk_id"]]}
    body = dict(**SCOPE, review_id="synthetic-handoff", summary=" ".join(allowed_lines(packet)),
                proposed_record=proposal)
    path = "/v1/reviews"
    created = client.post(path, json=body).raise_for_status().json()
    again = client.post(path, json=body).raise_for_status().json()
    client.headers.update(auth[Role.VIEWER])
    read = client.get(path + "/" + body["review_id"]).raise_for_status().json()
    check(created == again == read and read["proposal_sha256"] == digest(proposal), "Review readback failure")
    check(read["approval"] is None and read["record"] is None, "Fixture must remain pending")
    return read


def run(directory, encoder, encoder_name, adapter):
    services, auth = fixture(directory, encoder, encoder_name)
    stats = {"calls": 0}
    with TestClient(create_app(services)) as client:
        client.headers.update(auth[Role.DATA_STEWARD])
        policy, = services.release.policies
        sop = {k: v for k, v in policy.items() if k not in {"content_sha256", "policy_id"}}
        sop.update(sop_id=policy["policy_id"], text=POLICY)
        client.post("/v1/evidence/sops", json=sop).raise_for_status()
        client.headers.update(auth[Role.ANALYST])
        satellite = client.get("/v1/research/satellite-context").raise_for_status().json()
        check(satellite["basin_id"] != CASE["basin_id"] and satellite["human_review"] == "NOT_REVIEWED",
              "Expected only separate public context")
        camera, view = camera_sample(client, services, directory)
        control, normal = measure(client, camera, (1.0, 1.1), normal=True)
        skipped = present(client, services, {"case": control}, encoder_name, adapter, stats)
        check(skipped["status"] == "skipped" and stats["calls"] == 0, "Normal case generated text")
        case, sensors = measure(client, camera, (3.0, 3.1))
        packet = {"case": case, "sensors": sensors, "camera": camera, "mask": view,
                  "satellite": satellite["sentinel_2"] | {"scope": satellite["scope"],
                                  "basin_id": satellite["basin_id"], "receipt_sha256": PIN,
                                  "joined_to_case": False},
                  "detector": json.loads((directory / "detector.json").read_bytes())["rules"][0]}
        result = present(client, services, packet, encoder_name, adapter, stats)
        check(stats["calls"] == 1, "Expected exactly one formatter attempt")
        item = review(client, auth, packet, result)
        return {"packet": packet, "packet_sha256": digest(packet), "retrieval": result,
                "formatter": stats, "review": item,
                "normal_control": {"sensors": normal, "trigger_ids": control["trigger_record_ids"],
                                   "rag_eligible": control["rag_eligible"], "formatter_calls": 0},
                "readback_as_viewer": True, "idempotent_retry": True, "temporary_database": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("../HydroShield-data"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    files = verify_inputs(args.data_root)
    with TemporaryDirectory(prefix="signed-fixture-") as temp:
        result = run(Path(temp) / "fixture", local_encoder(), EMBEDDER, ollama_proposal)
    result.update(scope="PUBLIC_CONTEXT_AND_SYNTHETIC_REHEARSAL", public_files=files,
                  encoder=EMBEDDER, ollama_model=MODEL, manifest_sha256=WEIGHTS,
                  versions={name: version(name) for name in (
                      "fastapi", "onnxruntime", "qdrant-client", "torch", "transformers", "httpx")})
    with args.output.open("x") as report:
        json.dump(result, report, allow_nan=False, indent=2, sort_keys=True)
        report.write("\n")
    print(result["retrieval"]["status"], result["review"]["proposed_record"]["status"])
    if result["retrieval"]["status"] != "formatted":
        raise SystemExit("Review saved with verified excerpt only. Check formatter.error_class in the output.")


if __name__ == "__main__":
    main()
