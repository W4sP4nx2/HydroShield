# HydroShield optional-vision pain points

> Historical scope note: these gaps remain relevant if the optional camera
> module is pursued. They are not the immediate thesis blocker. The current
> blocker is permissioned multi-source utility data plus frozen pilot outcomes.

Status: no results exist. Every target below is unproven.

## Main chain

no camera images -> no masks -> no real training -> no validation metrics -> no trusted ONNX model

## Verdict

1. Data is the first bottleneck.
2. Pipeline code is the second.

Code on empty data proves nothing.

## Current state

- `data/raw` holds BATADAL sensor CSVs, a 30,894-row Brisbane monitoring file,
  an unverified Clear Lake archive, three Kaggle tabular sources and no camera
  pixel masks. These are separate telemetry, EDA and language sources; none
  enters the active vision run.
- No camera frames. No masks.
- `artifacts/models` holds only `.gitkeep`. No ONNX model.
- Missing: pipeline scripts 01-04, the benchmark suite, `kaggle_train.yaml`.
- Missing: DINOv2-S and SigLIP-B in `src/hydroshield/backbones.py`.
- Backend server side exists: ten modules, nine test files, fail-closed audit gate. It has never run on a real model.

## Vague inputs (must be fixed before work)

| Input | Open question |
|---|---|
| Camera source | Which cameras or datasets? |
| Sites | Which sites, and how many? |
| Count | How many frames per site? |
| License | May we train on and ship from it? |
| Capture rate | Frames per minute or hour? |
| Mask rules | Who draws masks, and by what rule? |
| Waterline meaning | Water/land edge, wet mark, or gauge line? |
| Camera calibration | Pixel to real height: how? |
| Telemetry links | Which sensor belongs to which camera? |
| Time joins | Clock source, tolerance, time zone? |
| Target labels | What does each model predict? |
| Alert event | What exactly counts as an alert? |
| Held-out sites | Which sites are never trained on? |

## Valid targets per data type

| Data | Valid target | Not valid |
|---|---|---|
| Camera images | Waterline mask or contour; waterline position | Water quality, alerts |
| Water-quality tables | Anomaly or event flag per time window | Waterline position |
| Weather tables | Context features, rain/flood risk | Waterline position |
| SOP documents | Cited answer passages (retrieval) | Any numeric prediction |

Weather and sensor tables are not image labels. BATADAL is attack/anomaly data, not flood data.

## Missing data

Segmentation:
- Camera frames, binary masks, site and time metadata.
- Geographic split (GroupKFold by site, not random).

Telemetry:
- Sensor series tied to a camera and a site.
- Time-aligned to frames, with labeled alert events.

## Missing metric definitions

Define each one before any run: formula, unit, data split, threshold.

| Group | Metric |
|---|---|
| Model | mIoU, Boundary F1 (tolerance in pixels), waterline error in pixels |
| Calibration | ECE, conformal coverage (95%), singleton rate, qhat |
| Review load | Share of results sent to NEEDS_HUMAN_REVIEW |
| Runtime | p95 latency, peak RSS, on the target Mac |

## Current targets (UNPROVEN)

| Target | Value | Measured? |
|---|---|---|
| Boundary F1 | >= 0.82 | No |
| p95 latency | < 120 ms | No |
| Peak RSS | < 450 MB | No |

## Pain points

- No images, so nothing downstream can run.
- Qdrant size is fixed by the first vector. A wrong-width vector means deleting `data/qdrant`.
- `onnx_segmenter.py` needs two ONNX outputs (logits and embedding). One output makes every result NEEDS_HUMAN_REVIEW.
- Grounding gate needs a singleton label set. Tuning qhat can fight the 95% coverage target.
- The gate does not check waterline position accuracy.
- `configs/edge_runtime.yaml` is reference only. `settings.py` reads `HYDROSHIELD_*` env vars.
- `AGENTS.md` paths (`backend/configs/...`) differ from disk.

## Hard limits

- Local Mac: 8 GB RAM. Control plane only. No full downloads, no SAM-2, no SegFormer training.
- GPU work runs on Kaggle T4 x2. Artifacts go to Hugging Face Hub.
- `backend/app` imports no `torch` or `transformers`.
- Only SegFormer-B0 is fine-tuned. Export fixed-shape FP32 ONNX first; measure the size and parity of any later FP16 candidate. Teachers stay frozen. The LLM is prompt-only.

## Ordered path

1. Define the task: waterline meaning, alert event, target labels.
2. Fix the vague inputs above. Pick sources and check licenses.
3. Get frames. Record sites, times, and capture rate.
4. Define metrics and the held-out site split.
5. Make masks by a written rule, and check a sample by hand.
6. Join telemetry to frames by time.
7. Build pipelines 01-04.
8. Train on Kaggle. Export an ONNX with both outputs.
9. Calibrate qhat and check the singleton rate.
10. Evaluate on held-out sites.
11. Measure p95 latency and peak RSS locally.
