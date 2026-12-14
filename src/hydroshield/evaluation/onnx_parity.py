from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Literal, Mapping, get_args

import numpy as np


OnnxVariant = Literal["fp32", "fp16_weights", "int16_weights"]
ONNX_VARIANTS = get_args(OnnxVariant)
COMPACT_REPORT_KEYS: dict[OnnxVariant, str] = {
    "fp16_weights": "compact_export",
    "int16_weights": "int16_export",
}


@dataclass(frozen=True)
class OutputParity:
    name: str
    shape: tuple[int, ...]
    max_absolute_delta: float
    mean_absolute_delta: float
    allclose: bool


@dataclass(frozen=True)
class ParityReport:
    passed: bool
    absolute_tolerance: float
    relative_tolerance: float
    outputs: tuple[OutputParity, ...]

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["outputs"] = [asdict(output) for output in self.outputs]
        return payload


def compare_outputs(
    reference: Mapping[str, np.ndarray],
    candidate: Mapping[str, np.ndarray],
    *,
    absolute_tolerance: float,
    relative_tolerance: float = 0.0,
) -> ParityReport:
    if absolute_tolerance < 0 or relative_tolerance < 0:
        raise ValueError("parity tolerances must be non-negative")
    if set(reference) != set(candidate):
        missing = sorted(set(reference) - set(candidate))
        unexpected = sorted(set(candidate) - set(reference))
        raise ValueError(f"output names differ; missing={missing}, unexpected={unexpected}")
    reports: list[OutputParity] = []
    for name in sorted(reference):
        expected = np.asarray(reference[name], dtype=np.float32)
        actual = np.asarray(candidate[name], dtype=np.float32)
        if expected.shape != actual.shape:
            raise ValueError(
                f"output {name!r} shapes differ: {expected.shape} != {actual.shape}"
            )
        if not np.isfinite(expected).all() or not np.isfinite(actual).all():
            raise ValueError(f"output {name!r} contains non-finite values")
        delta = np.abs(expected - actual)
        reports.append(
            OutputParity(
                name=name,
                shape=tuple(int(value) for value in expected.shape),
                max_absolute_delta=float(delta.max(initial=0.0)),
                mean_absolute_delta=float(delta.mean()) if delta.size else 0.0,
                allclose=bool(
                    np.allclose(
                        expected,
                        actual,
                        atol=absolute_tolerance,
                        rtol=relative_tolerance,
                    )
                ),
            )
        )
    return ParityReport(
        passed=all(output.allclose for output in reports),
        absolute_tolerance=absolute_tolerance,
        relative_tolerance=relative_tolerance,
        outputs=tuple(reports),
    )


def run_onnx_parity(
    model_path: Path,
    pixel_values: np.ndarray,
    reference_runner: Callable[[np.ndarray], Mapping[str, np.ndarray]],
    *,
    absolute_tolerance: float,
    relative_tolerance: float = 0.0,
    provider: str = "CPUExecutionProvider",
) -> ParityReport:
    values = np.asarray(pixel_values, dtype=np.float32)
    if values.shape != (1, 3, 512, 512):
        raise ValueError("edge parity input must have fixed shape [1, 3, 512, 512]")
    try:
        import onnxruntime as ort
    except ImportError as exc:
        raise RuntimeError("onnxruntime is required to execute ONNX parity") from exc
    session = ort.InferenceSession(str(model_path), providers=[provider])
    output_names = [output.name for output in session.get_outputs()]
    if "logits" not in output_names or "embedding" not in output_names:
        raise ValueError("ONNX artifact must expose named logits and embedding outputs")
    candidate_values = session.run(None, {session.get_inputs()[0].name: values})
    candidate = dict(zip(output_names, candidate_values))
    reference = reference_runner(values)
    return compare_outputs(
        reference,
        candidate,
        absolute_tolerance=absolute_tolerance,
        relative_tolerance=relative_tolerance,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare saved reference and ONNX outputs")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--atol", type=float, required=True)
    parser.add_argument("--rtol", type=float, default=0.0)
    args = parser.parse_args()
    with np.load(args.reference, allow_pickle=False) as archive:
        reference = {name: archive[name] for name in archive.files}
    with np.load(args.candidate, allow_pickle=False) as archive:
        candidate = {name: archive[name] for name in archive.files}
    report = compare_outputs(
        reference,
        candidate,
        absolute_tolerance=args.atol,
        relative_tolerance=args.rtol,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report.to_dict(), indent=2))
    if not report.passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
