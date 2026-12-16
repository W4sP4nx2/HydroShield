"""The trained satellite model is served with a hash check and can never release a hold."""

import json
from hashlib import sha256

import httpx
import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper

pytest.importorskip("flask")
from backend.agents.app import create_app  # noqa: E402
from backend.agents.satellite import CONFIG, SatelliteModel  # noqa: E402


@pytest.fixture
def package(tmp_path):
    """A tiny graph: red above 0.5 is water."""
    half = helper.make_tensor("half", TensorProto.FLOAT, [1], [0.5])
    nodes = [
        helper.make_node("Split", ["rgb"], ["red", "green", "blue"], axis=1, num_outputs=3),
        helper.make_node("Sub", ["red", "half"], ["water"]), helper.make_node("Neg", ["water"], ["other"]),
        helper.make_node("Concat", ["other", "water"], ["logits"], axis=1)]
    graph = helper.make_graph(nodes, "water", [helper.make_tensor_value_info("rgb", TensorProto.FLOAT, [1, 3, 512, 512])],
                              [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2, 512, 512])], [half])
    (tmp_path / "scenes").mkdir()
    onnx.save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)], ir_version=10), tmp_path / "model.onnx")
    rgb, label = np.zeros((3, 512, 512), "uint16"), np.zeros((512, 512), "uint8")
    rgb[0, :256], label[:128], label[-1] = 3000, 1, 255
    np.savez_compressed(tmp_path / "scenes/SAT-01.npz", rgb=rgb, green=label.astype("uint16"), label=label,
                        swir=np.zeros((512, 512), "uint16"), title=np.array("a test"))
    digest = lambda name: sha256((tmp_path / name).read_bytes()).hexdigest()  # noqa: E731
    config = {"name": "test", "status": "RESEARCH_ONLY", "sha256": digest("model.onnx"), "held_out_water_iou": 0.17,
              "index_water_iou": 0.77, "scenes": {"SAT-01": digest("scenes/SAT-01.npz")},
              "hugging_face": {"repo_id": None, "revision": None}}
    (tmp_path / "config.json").write_text(json.dumps(config))
    return tmp_path


def client(package, transport=None):
    return create_app(transport=transport, state_dir=package / "state",
                      satellite=SatelliteModel(package, package / "config.json")).test_client()


def test_segmentation_and_reference_scores(package):
    result = client(package).post("/api/satellite", json={"scene_id": "SAT-01"}).json
    assert result["status"] == "RESEARCH_ONLY" and result["model_source"] == "local folder"
    assert result["model_water"] == pytest.approx(256 / 511) and result["reference"]["index_iou"] == 1
    assert result["reference"]["model_iou"] == pytest.approx(0.5)
    assert all(image["src"].startswith("data:image/png;base64,iVBOR") for image in result["images"])


def test_scene_review_always_stays_on_hold_and_hides_the_expert_label(package):
    seen = []

    def provider(request):
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={})
        seen.append(json.loads(request.content)["messages"][1]["content"])
        concern = "concerns" in json.loads(seen[-1])
        answer = {"cited_fact_ids": ["M4"], **({"concern": "NONE"} if concern else {
            "action": "SEND_TO_SATELLITE_ANALYST", "question_scope": "NO_QUESTION"})}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})

    browser = client(package, httpx.MockTransport(provider))
    browser.post("/api/key", json={"key": "sk-or-v1-" + "a" * 32})
    result = browser.post("/api/review", json={"case_id": "SAT-01"}).json
    assert (result["mode"], result["hold"], result["action"]) == ("AI_ASSISTED", True, "SEND_TO_SATELLITE_ANALYST")
    assert "expert" not in "".join(seen).lower()
    assert all(not json.loads(item).get("scenarios") for item in seen)


def test_a_scene_review_cannot_look_up_its_own_score(package):
    seen = []

    def provider(request):
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={})
        seen.append(request.content.decode())
        answer = {"action": "SEND_TO_SATELLITE_ANALYST", "cited_fact_ids": ["M4"], "question_scope": "NO_QUESTION", "reasons": [],
                  "next": "SEARCH_SCENARIOS", "search_text": "SAT-01 expert label score"}
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})

    browser = client(package, httpx.MockTransport(provider))
    browser.post("/api/key", json={"key": "sk-or-v1-" + "b" * 32})
    result = browser.post("/api/review", json={"case_id": "SAT-01"}).json
    assert (result["mode"], result["hold"]) == ("RULES_FALLBACK", True) and "SEARCH_SCENARIOS" not in "".join(seen)
    assert "expert" not in "".join(seen).lower()


def test_a2a_satellite_agent(package):
    reply = client(package).post("/agents/satellite/message:send", headers={"A2A-Version": "1.0"}, json={
        "message": {"role": "ROLE_USER", "parts": [{"data": {"case_id": "SAT-01"}}]}})
    assert reply.json["message"]["parts"][0]["data"]["facts"].keys() >= {"M1", "M2", "M3", "M4", "C1"}


def test_changed_model_is_refused_without_leaking_paths(package):
    (package / "model.onnx").write_bytes(b"changed")
    browser = client(package)
    reply = browser.post("/api/satellite", json={"scene_id": "SAT-01"})
    assert reply.status_code == 503 and str(package) not in reply.text
    assert browser.get("/api/state").json["satellite"]["status"] == "UNAVAILABLE"
    assert browser.post("/api/review", json={"case_id": "INTAKE-01"}).status_code == 200


@pytest.mark.parametrize("scene", ["SAT-99", "../config"])
def test_unknown_scenes_are_refused(package, scene):
    browser = client(package)
    assert browser.post("/api/satellite", json={"scene_id": scene}).status_code == 404


def test_hub_version_must_be_exact(package):
    config = json.loads((package / "config.json").read_text())
    config["hugging_face"] = {"repo_id": "someone/model", "revision": "main"}
    (package / "config.json").write_text(json.dumps(config))
    status = SatelliteModel(package, package / "config.json").status()
    assert status["status"] == "UNAVAILABLE" and "exact revision" in status["reason"]


def test_repository_config_is_research_only():
    assert json.loads(CONFIG.read_text())["status"] == "RESEARCH_ONLY"


def test_pinned_hub_version_is_used_and_checked(package, monkeypatch):
    hub = pytest.importorskip("huggingface_hub")
    pin = {"repo_id": "someone/model", "revision": "a" * 40}
    (package / "config.pin.json").write_text(json.dumps(pin))
    asked = []
    monkeypatch.setattr(hub, "hf_hub_download", lambda repo, name, **options: (
        asked.append((repo, name, options["revision"])), package / "model.onnx")[1])
    assert SatelliteModel(package, package / "config.json").status()["source"] == "Hugging Face"
    assert asked == [("someone/model", "model.onnx", "a" * 40)]
    (package / "model.onnx").write_bytes(b"changed")
    assert SatelliteModel(package, package / "config.json").status()["status"] == "UNAVAILABLE"
