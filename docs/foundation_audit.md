# HydroShield foundation audit

Status date: 2026-11-27. This audit records repository evidence. It does not claim a trained model, dataset score, ONNX artifact, or Mac runtime result.

## Outcome

The reusable data-contract, shared preprocessing, segmentation-evaluation,
parity and accelerator training-hook foundations now exist. The next
evidence-producing action is an audit of a permitted public mask dataset in the
canonical Colab GPU notebook. The edge API remains the authority for deployed
inference; no second API or inference module was added.

## Current evidence

| Area | State | Repository evidence |
| --- | --- | --- |
| Edge API and request rules | Existing | `backend/app/main.py`, `backend/app/schemas.py` |
| Edge ONNX preprocessing and inference | Existing authority | `backend/app/vision/onnx_segmenter.py` |
| Shared NumPy/OpenCV preprocessing | Implemented in one train/serve module | `backend/app/vision/preprocess.py`, `docs/PREPROCESSING.md` |
| Scoped RAG gate | Existing | `backend/app/rag/grounding_gate.py`, `backend/app/rag/qdrant_store.py` |
| Data schema and mask rules | Implemented | `src/hydroshield/data_contract.py`, `configs/data_contract.yaml` |
| Manifest builder and auditor | Implemented | `src/hydroshield/manifest.py` |
| Group and duplicate leakage checks | Implemented | `src/hydroshield/data_contract.py`, `src/hydroshield/manifest.py` |
| Segmentation and calibration metrics | Implemented | `src/hydroshield/evaluation/metrics.py`, `evaluator.py` |
| ONNX output parity comparison | Implemented | `src/hydroshield/evaluation/onnx_parity.py` |
| SegFormer training and export hooks | Implemented, not executed on real data | `src/hydroshield/pipelines/train_segformer_mvp.py` |
| ADE mapped zero-shot evaluator | Implemented, not executed on real data | `src/hydroshield/pipelines/evaluate_ade_zero_shot.py` |
| Finite-gradient and trivial-baseline checks | Implemented | `src/hydroshield/pipelines/checks.py` |
| Offline unit suite | Passing | Run `uv run pytest -q`; synthetic arrays and fixtures test wiring only |
| Accelerator data audit | Not run | No Kaggle- or Colab-audited manifest or dataset report exists |
| Ten-image overfit gate | Not run | Requires ten permitted image-mask pairs on an authorized Colab/Kaggle CUDA runtime |
| Colab GPU hardware run | Not run | The checked CUDA runner and notebook exist, but this Mac cannot prove GPU execution or throughput |
| Warm-start checkpoint | Missing | No trained checkpoint in `artifacts/models/` |
| Fixed ONNX artifact and measured parity | Missing | No model export or parity report exists |
| Mac p50, p95, RSS | Missing | No runtime profile exists |
| Target-site validity | Missing | No target fixed-camera frames or reviewed masks exist |

## Drift resolved

- The manifest contract records source revision, license, site, sequence, and group ownership. Condition tags are warnings when unavailable rather than invented facts.
- Image masks map through an explicit dataset rule and fail on unknown source labels. The normalized values are only `0`, `1`, and `255`.
- Groups cannot cross train, calibration, and test splits. Optional duplicate auditing detects byte-identical and dHash-identical frames crossing splits.
- The training hook exports a fixed input contract of `1 × 3 × 512 × 512` with named `logits` and `embedding` outputs, matching the current edge loader.
- FP32 is the first export target. Artifact size and parity tolerance are fields to measure and record, not assumed properties of FP16.
- Boundary F1 at three pixels is a reported convention, not a proven acceptance threshold. Reports must include input resolution and tolerance.

## Ownership boundary

| Decision or artifact | Owner |
| --- | --- |
| Dataset permission, source revision, and license record | Data owner and release owner |
| Mask mapping and reviewed ground truth | Model/evaluation owner plus human reviewer |
| Train/calibration/test grouping | Evaluation owner |
| Kaggle/Colab orchestration | ML engineer; reusable logic stays in `src/hydroshield/` |
| Model promotion and Hub publication | Human release owner |
| Operational escalation | Duty operator |

## Verification command

The normal project command remains:

```bash
uv run pytest -q
```

The local suite verifies deterministic contracts only. A passing local test run
does not substitute for the missing Colab GPU execution, grouped public test,
ONNX parity or Mac resource reports.
