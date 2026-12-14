"""Optional LangGraph orchestration for the controlled SegFormer pipeline."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal, TypedDict
from zipfile import BadZipFile, ZipFile

import yaml

from hydroshield.colab_handoff import verify_colab_input_hashes
from hydroshield.data_contract import DataContract
from hydroshield.manifest import audit_manifest
from hydroshield.pipelines.colab_cuda_runtime import verify_manifest
from hydroshield.pipelines.vision_graph_execution import VisionExecution, VisionPlan, stage_execution
from hydroshield.reviewed_bundle import sha256_file, verify_reviewed_bundle


@dataclass(frozen=True)
class VisionJob:
    bundle: Path
    contract: Path
    config: Path
    authorization: Path
    output: Path
    registry: Path | None = None
    project_archive: Path | None = None
    data_archive: Path | None = None

    @property
    def manifest(self) -> Path:
        return self.bundle / "manifest.csv"


class PipelineState(TypedDict, total=False):
    status: Literal["HOLD", "AWAITING_APPROVAL", "RUNNING", "RESEARCH_CANDIDATE"]
    stages: list[str]
    plan_sha256: str
    reason: str
    test_report: str
    onnx_candidate: str
    onnx_verification: str
    release_permitted: Literal[False]


def _plan(job: VisionJob) -> VisionPlan:
    if job.registry is None or job.project_archive is None or job.data_archive is None:
        raise ValueError("provide the Colab registry and both frozen archives")
    checks = verify_colab_input_hashes(
        registry_path=job.registry, project_archive=job.project_archive,
        data_archive=job.data_archive, authorization_receipt=job.authorization,
    )
    if not all(check.matches_registered_hash for check in checks):
        raise ValueError("Colab input hashes do not match the registry")
    archive_bindings = (
        (job.data_archive, "exploratory-bundle/manifest.csv", job.manifest),
        (job.data_archive, "exploratory-bundle/POST_REVIEW_REFREEZE.json", job.bundle / "POST_REVIEW_REFREEZE.json"),
        (job.project_archive, "HydroShield/configs/data_contract.yaml", job.contract),
        (job.project_archive, "HydroShield/configs/kaggle_train.yaml", job.config),
    )
    for archive_path, entry, local in archive_bindings:
        with ZipFile(archive_path) as archive:
            if sha256(archive.read(entry)).hexdigest() != sha256_file(local):
                raise ValueError(f"local input differs from registered archive: {entry}")
    if job.output.exists():
        raise FileExistsError(f"choose a new run output directory: {job.output}")
    verify_manifest(job.manifest, job.config, job.authorization, "exploratory_learnability")
    profile = yaml.safe_load(job.config.read_bytes())
    if any("lora_rank" in profile.get(stage, {}) for stage in ("overfit_gate", "warm_training")):
        raise ValueError("bind one shared LoRA rank for both training stages")
    project, data, authorization = (check.actual_sha256 for check in checks)
    return VisionPlan(project, data, authorization, sha256_file(job.manifest), job.output)


def _train(job: VisionJob, approved_digest: str) -> None:
    from hydroshield.device import choose_device

    plan = _plan(job)
    if plan.digest != approved_digest or job.project_archive is None or job.data_archive is None:
        raise ValueError("the inputs changed after approval")
    choose_device("cuda")
    run = stage_execution(plan, project=job.project_archive, data=job.data_archive, authorization=job.authorization)
    runtime = "hydroshield.pipelines.colab_cuda_runtime"
    run.run(runtime, "preflight", str(job.output / "CUDA_RESUME_PREFLIGHT.json"))
    module = "hydroshield.pipelines.train_segformer_mvp"
    common = run.common_args
    authorized = ["--authorization", str(run.authorization)]
    run.run(module, "smoke", *common, "--output-dir", str(job.output / "smoke"))
    run.run(module, "overfit", *common, *authorized, "--output-dir", str(job.output / "overfit"),
            "--checkpoint-dir", str(job.output / "checkpoints/overfit"))
    run.run(module, "train", *common, *authorized, "--output-dir", str(job.output / "train"),
            "--checkpoint-dir", str(job.output / "checkpoints/train"), "--overfit-report",
            str(job.output / "overfit/overfit_report.json"), "--export-onnx")


def _evaluate(job: VisionJob) -> Path:
    run = VisionExecution(job.output)
    run.run("hydroshield.pipelines.evaluate_segformer_candidate", "--run-dir", str(job.output / "train"),
            *run.common_args, "--authorization", str(run.authorization))
    return job.output / "train/locked_test_report.json"


def _check_export(job: VisionJob) -> Path:
    run = VisionExecution(job.output)
    report = job.output / "train/onnx_verification/report.json"
    try:
        run.run("hydroshield.pipelines.verify_segformer_export", "--run-dir", str(job.output / "train"),
                "--manifest", str(run.manifest))
    except subprocess.CalledProcessError as error:
        raise ValueError(f"ONNX export verification failed. Inspect {report}") from error
    return report


def build_vision_pipeline(job: VisionJob, *, checkpointer):
    """Compile a fixed graph with a human interrupt before GPU work."""

    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    def collect(_: PipelineState) -> PipelineState:
        try:
            verify_reviewed_bundle(job.bundle)
        except (OSError, ValueError) as error:
            return {"status": "HOLD", "stages": [], "reason": str(error), "release_permitted": False}
        return {"status": "RUNNING", "stages": ["data"], "release_permitted": False}

    def validate(state: PipelineState) -> PipelineState:
        try:
            digest = _plan(job).digest
            audit = audit_manifest(job.manifest, DataContract.from_yaml(job.contract),
                                   check_duplicates=True, asset_splits={"train", "calibration"})
            if not audit.ok:
                raise ValueError("manifest authority, file, mask, or grouped split audit failed")
        except (OSError, RuntimeError, ValueError, KeyError, BadZipFile) as error:
            return {"status": "HOLD", "reason": str(error)}
        return {"status": "AWAITING_APPROVAL", "stages": [*state["stages"], "validate"], "plan_sha256": digest}

    def approve(state: PipelineState) -> PipelineState:
        response = interrupt({"action": "approve_gpu_research_run", "plan_sha256": state["plan_sha256"]})
        if response != state["plan_sha256"]:
            return {"status": "HOLD", "reason": "human approval did not match the frozen plan"}
        try:
            unchanged = _plan(job).digest == state["plan_sha256"]
        except (OSError, RuntimeError, ValueError, KeyError, BadZipFile) as error:
            return {"status": "HOLD", "reason": str(error)}
        if not unchanged:
            return {"status": "HOLD", "reason": "the inputs changed after approval"}
        return {"status": "RUNNING"}

    def train(state: PipelineState) -> PipelineState:
        try:
            _train(job, state["plan_sha256"])
        except (OSError, RuntimeError, ValueError, KeyError, BadZipFile, subprocess.CalledProcessError) as error:
            return {"status": "HOLD", "reason": str(error), "release_permitted": False}
        return {"stages": [*state["stages"], "train"]}

    def evaluate(state: PipelineState) -> PipelineState:
        try:
            report = _evaluate(job)
        except Exception as error:
            return {"status": "HOLD", "reason": str(error)}
        return {
            "status": "RESEARCH_CANDIDATE",
            "onnx_candidate": str(job.output / "train" / "model_fp32.onnx"),
            "stages": [*state["stages"], "evaluate"],
            "test_report": str(report),
        }

    def export(state: PipelineState) -> PipelineState:
        try:
            report = _check_export(job)
        except Exception as error:
            return {"status": "HOLD", "reason": str(error)}
        return {
            "status": "RUNNING",
            "stages": [*state["stages"], "export"],
            "onnx_verification": str(report),
            "release_permitted": False,
        }

    def next_if_ready(state: PipelineState) -> Literal["continue", "stop"]:
        return "stop" if state["status"] == "HOLD" else "continue"

    graph = StateGraph(PipelineState)
    for name, node in (("data", collect), ("validate", validate), ("approve", approve),
                       ("train", train), ("evaluate", evaluate), ("export", export)):
        graph.add_node(name, node)
    graph.add_edge(START, "data")
    for previous, following in (("data", "validate"), ("validate", "approve"),
                                ("approve", "train"), ("train", "export")):
        graph.add_conditional_edges(previous, next_if_ready, {"continue": following, "stop": END})
    graph.add_conditional_edges("export", next_if_ready, {"continue": "evaluate", "stop": END})
    graph.add_edge("evaluate", END)
    return graph.compile(checkpointer=checkpointer)


class SatelliteState(TypedDict, total=False):
    receipt_path: str
    status: str
    rainfall_pixel_coverage: bool


def build_satellite_pipeline(
    config_path: Path, output: Path, *, imerg_evidence: Path | None = None,
):
    """Collect and validate public satellite context independently of vision training."""

    from langgraph.graph import END, START, StateGraph
    from hydroshield.executive_benchmark import observation_from_satellite_receipts
    from hydroshield.pipelines.prepare_satellite_context import prepare

    def download(_: SatelliteState) -> SatelliteState:
        output.mkdir(parents=True, exist_ok=False)
        collected = prepare(config_path, output, imerg_evidence=imerg_evidence)
        return {"receipt_path": collected["receipt_path"]}

    def validate(state: SatelliteState) -> SatelliteState:
        path = Path(state["receipt_path"])
        status = json.loads(path.read_bytes()).get("status")
        if status == "REAL_SENTINEL_AND_GPM_PIXELS_PROCESSED":
            observation = observation_from_satellite_receipts(
                path, path.with_name("satellite_source_manifest.json")
            )
            return {"status": status, "rainfall_pixel_coverage": not observation.missing_layers}
        if status == "REAL_SENTINEL_PIXELS_PROCESSED_GPM_METADATA_ONLY":
            return {"status": status, "rainfall_pixel_coverage": False}
        raise ValueError("unexpected public satellite receipt status")

    graph = StateGraph(SatelliteState)
    graph.add_node("download", download)
    graph.add_node("validate", validate)
    graph.add_edge(START, "download")
    graph.add_edge("download", "validate")
    graph.add_edge("validate", END)
    return graph.compile()


def main() -> None:
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import Command

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bundle", type=Path)
    source.add_argument("--satellite-config", type=Path)
    parser.add_argument("--imerg-evidence", type=Path, help="Validate saved public IMERG responses for the satellite branch.")
    parser.add_argument("--contract", type=Path, default=Path("configs/data_contract.yaml"))
    parser.add_argument("--config", type=Path, default=Path("configs/kaggle_train.yaml"))
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--project-archive", type=Path)
    parser.add_argument("--data-archive", type=Path)
    parser.add_argument("--approve-plan", help="Exact digest issued by a reviewed preflight; starts a CUDA run.")
    args = parser.parse_args()
    if args.satellite_config is not None:
        if any((args.authorization, args.registry, args.project_archive, args.data_archive, args.approve_plan)):
            parser.error("the satellite collection branch takes only its config and output")
        graph = build_satellite_pipeline(
            args.satellite_config.resolve(), args.output.resolve(),
            imerg_evidence=args.imerg_evidence,
        )
        print(json.dumps(graph.invoke({}), indent=2))
        return
    if args.authorization is None:
        parser.error("the vision branch requires --authorization")
    if args.imerg_evidence is not None:
        parser.error("--imerg-evidence requires --satellite-config")
    paths = vars(args).copy()
    paths.pop("satellite_config")
    paths.pop("imerg_evidence")
    approval = paths.pop("approve_plan")
    job = VisionJob(**{name: path.resolve() if path else None for name, path in paths.items()})
    graph = build_vision_pipeline(job, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": str(job.output)}}
    result = graph.invoke({}, config=config)
    if result.get("__interrupt__") and approval is not None:
        result = graph.invoke(Command(resume=approval), config=config)
    result.pop("__interrupt__", None)
    print(json.dumps(result, indent=2))
    if result["status"] == "HOLD":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
