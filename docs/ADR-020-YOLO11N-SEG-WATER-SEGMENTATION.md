# ADR-020: YOLO11n-seg Water Segmentation Candidate and Pure-ONNX Edge Adapter

- **Status:** Accepted (research prototype; target-site release pending full `v3_fixed` river validation and human sign-off)
- **Date:** 2026-12-16
- **Related:** [ADR-004](ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md), [ADR-011](ADR-011-DEPLOYMENT-PROFILES-AND-GOVERNED-AGENTS.md), [ADR-012](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md), [ADR-019](ADR-019-SEGFORMER-OPTICAL-TRAINING.md)

## Context

The SegFormer-B0 optical baseline established dense per-pixel segmentation contracts (`512x512` ImageNet-normalized inputs, 4D `logits` output, and optional encoder `embedding`). To evaluate an anchor-based instance-segmentation architecture capable of lower CPU latency and explicit bounding-box suppression on dry scenes, the team trained a `YOLO11n-seg` model (`384x512` rectangular input, unit `[0.0, 1.0]` scaling) across marine (`MaSTr1325`), river (`RIWA`), and dry negative (`RDD2022` / non-water) frames.

## Decision

1. **Pure-ONNX Multi-Architecture Adapter (`backend/app/vision/`):**
   - Extend `PreprocessConfig` and `SpatialTransform` in `backend/app/vision/preprocess.py` to support rectangular `(384, 512)` letterboxing (`pad_value=114`) and unit `[0.0, 1.0]` RGB scaling alongside existing `512x512` ImageNet normalization.
   - Extend `OnnxSegmenter` in `backend/app/vision/onnx_segmenter.py` to auto-detect `YOLO11n-seg` ONNX graphs (`output0` detections/mask coefficients and `output1` 32-channel mask prototypes), perform pure-NumPy confidence filtering, NMS, and prototype mask reconstruction, and pool `output1` into a 32-dimensional unit-norm embedding for Qdrant visual precedent queries.
   - Keep `backend/app/` completely free of `torch`, `ultralytics`, and `transformers` dependencies.
2. **Dataset & Split Governance:**
   - Keep raw datasets, `.pt` checkpoints, and training archives in the sibling `HydroShield-data/` directory outside Git.
   - Enforce grouped split isolation across `MaSTr1325` duplicate review groups before promoting river/marine weights, and require `RIWA` training split verification (`riwa_train > 0`) before freezing `v3` test metrics.
3. **Claim & Serving Ceiling:**
   - `YOLO11n-seg` estimates visible surface water fraction and shoreline row (`waterline_y_px`) as contextual evidence only; it cannot diagnose water contamination, declare potability, or trigger plant actions without validated sensor/laboratory rules and a signed release bundle.

## Measured Edge Runtime Benchmark (`yolo11n_seg_water_v3.onnx`)

Measured locally on CPU (`ONNX Runtime`, `CPUExecutionProvider`, `cpu_threads=4`, `384x512` input):
- **Steady-state latency (50 runs):** `20.1 ms` p50, `22.5 ms` p95 (within the `120 ms` p95 edge target)
- **Peak process RSS:** `183.1 MB` (within the `450 MB` edge memory ceiling)
- **Pre-fix `v3` locked test metrics:** `MaSTr1325` `0.9744` water IoU (`129` images), dry negatives `59/61` (`96.7%`) zero-FP, `RIWA` `0.2238` water IoU (`323` images; awaiting `v3_fixed` retraining with `RIWA` training split included)

## Consequences

- Both `SegFormer-B0` and `YOLO11n-seg` ONNX models share the same `OnnxSegmenter`, conformal scoring, shoreline extraction, capture SHA-256 verification, and HMAC-signed `release_bundle.json` gates.
- Upgrading from the rehearsal bundle to a target-site release requires replacing the `.onnx` artifact, generating target hardware/parity receipts via `hydroshield-release build-vision-target`, and obtaining independent release sign-off.