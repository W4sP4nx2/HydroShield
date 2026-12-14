# HydroShield: Controlled Model Training Plan

> **Historical technical notes; not the current execution order.** We have since
> acquired public exploratory files, but no authorized target-utility dataset or
> trained target model. The canonical
> [phase review](PROJECT_PHASE_REVIEW.md), [data lifecycle](DATA_ENGINEERING_NEXT_STEPS.md)
> and [compute decision](ADR-001-COMPUTE-AND-NOTEBOOKS.md) take precedence over
> the older instructions below. In particular, we do not jointly train on BATADAL,
> lake monitoring and potability rows, and vision is conditional on demonstrated
> workflow value in the utility product. A separate public-data vision benchmark
> comes first, subject to dataset and checkpoint terms and an independent-test
> protocol; no utility outreach occurs until that benchmark is ready. Local CPU
> baselines are allowed; TPU, teacher models and SAM 2
> are optional research, not prerequisites. No Hub upload is authorized merely
> by this historical plan.

Reusable data, evaluation, training, and export hooks exist, as do audited public
datasets and exploratory baseline reports. No target-site model or utility result
is established. Use the current phase review for the evidence and next gates.

## 1. Rules

- Real model work runs on an authorized **Colab NVIDIA GPU**; Kaggle CUDA is an alternate. Never on the 8 GB Mac.
- Artifacts (ONNX, prototypes, reports) live on **Hugging Face Hub**.
- The Mac only does code, tiny wiring tests, ONNX inference and embedded Qdrant.
- Edge budget: 450 MB peak RSS, p95 120 ms. No `torch` in `backend/app/`.

## 2. Two kinds of data. Do not mix them.

| | Water-quality tables | Camera images + masks |
|---|---|---|
| Form | Rows: time, site, numbers | Pixels, one mask per image |
| Examples | BATADAL, Clear Lake CTD/met/stream, Kaggle and Data.gov water quality | Site cameras with water-edge masks |
| Feeds | Telemetry, alert context, anomaly checks | SegFormer-B0 waterline model |
| Can train segmentation? | **No** | Yes |

The Clear Lake zip holds tables and chart PNGs. The PNGs are plots, not camera frames.

## 3. What gets trained

| Model | Plan |
|---|---|
| SegFormer-B0 | **Fine-tune** on Colab or Kaggle CUDA. Export fixed-shape FP32 ONNX first with two outputs (logits, embedding), then measure any FP16 candidate rather than assuming its size or parity. |
| DINOv2-S, SigLIP-B, ConvNeXt-Tiny | Frozen teachers. Features only. |
| SAM-2 Tiny | Prompted with attention-peak points to make masks. Not trained. |
| qwen2.5:1.5b (Ollama) | Prompt only. Not trained. |

**Image training from scratch is costly and is not the chosen plan.** It needs far more images, GPU hours and labels. We start from pretrained weights.

## 4. Fake data

Tiny fake data may check wiring only: paths, schemas, tensor shapes, ONNX outputs, API calls.
It cannot create a model. It cannot validate one. Never report a metric from it.

## 5. Aligning the water datasets (tables)

Applies to BATADAL, Clear Lake, the Kaggle water-quality set and the Data.gov water-quality set. Do this before any joint use.

1. **Schema.** Write one column map per source into a common table: `site_id, timestamp_utc, variable, value, unit, source`.
2. **Units.** Convert each variable to one unit (for example temperature to °C, level to metres). Log every conversion.
3. **Time.** Parse each source's format (BATADAL uses `DATETIME` like `06/01/14 00`). Fix the time zone. Pick one resample step. Do not fill gaps silently.
4. **Site.** Give each station one `site_id`. Record lat/lon where the source has it. Sources from different places are different sites. Never treat them as one.
5. **Variables.** Keep a variable only if two or more sources measure it, or it ties to a camera site. Name mismatches are fixed in the column map, not by guessing.
6. **Checks.** Count rows, missing values and out-of-range values per source before and after. Save the report to `artifacts/reports/`.

## 6. Feature selection

1. Drop columns that are constant, mostly empty, or leak the label (for example `ATT_FLAG` as an input when predicting attacks).
2. Drop near-duplicate columns (high correlation). Keep one.
3. Rank the rest with a simple model's importance or mutual information. Run it **inside** each training fold only.
4. Keep the short list stable across sites. A feature that works at one site only is suspect.
5. Split by site or region (GroupKFold), never at random.

Selection for tables runs on Kaggle if the data is large. Small tables may be checked on the Mac.

## 7. Supervised and unsupervised together

| Step | Method | Job |
|---|---|---|
| 1 | Unsupervised: clustering (K-means prototypes) on frozen teacher features | Group similar patches. It does not say which group is water or non-water. That needs known support labels (a small labeled set) or human review. |
| 2 | Unsupervised: anomaly score on telemetry | Flag odd sensor rows. No labels needed. |
| 3 | Human check, or known support labels | Name each cluster (water or non-water). Review a sample of cluster and mask output. Fix errors. |
| 4 | Supervised: fine-tune SegFormer-B0 on the checked masks | The model that ships. |
| 5 | Supervised: calibrate the conformal gate (`qhat`) on held-out sites | Control when the system says "needs review". |

Unsupervised output is a label source, not truth. Supervised training only counts after the human check.

## 8. Stages and gates

| Stage | Where | Gate to pass |
|---|---|---|
| A. Collect frames and masks, with site and time | Any | Images and masks exist. Sites are listed. |
| B. Align tables (section 5) | Mac or Kaggle | Alignment report saved. |
| C. Splits, teacher features, prototypes | Kaggle T4 x2 | Splits use GroupKFold by site. |
| D. SAM-2 masks, human spot check | Kaggle | Sample reviewed. |
| E. SegFormer-B0 fine-tune and export | Colab or Kaggle CUDA, then human-reviewed artifact storage | ONNX has two outputs. |
| F. Local measure | Mac | RSS under 450 MB. p95 under 120 ms. |
| G. Calibrate gate, geographic holdout | Kaggle and Mac | Boundary F1 target of 0.82 or more is checked on held-out sites. |

Reports come only after G. Until then, no numbers.

## 9. Still outside the completed evidence

Dataset attachment, a real manifest audit, training runs, human mask review, artifact publication, and Mac runtime profiling remain later evidence-producing tasks. The repository code does not make those results exist.

## 10. References

- IBM machine learning: [https://www.ibm.com/think/topics/machine-learning](https://www.ibm.com/think/topics/machine-learning)
- IBM model training: [https://www.ibm.com/think/topics/model-training#1987760249](https://www.ibm.com/think/topics/model-training#1987760249)
- Kaggle water-quality dataset: [https://www.kaggle.com/datasets/downshift/water-quality-monitoring-dataset](https://www.kaggle.com/datasets/downshift/water-quality-monitoring-dataset)
- Data.gov water-quality (Clear Lake, CA): [https://catalog.data.gov/dataset/water-quality-wq-monitoring-program-for-clear-lake-ca](https://catalog.data.gov/dataset/water-quality-wq-monitoring-program-for-clear-lake-ca)

Clear Lake context: `data/raw/clear_lake/clear_lake_repo.zip` (CTD, meteorological, stream tables; no camera frames).

See also: `docs/CURRENT_LIMITATIONS_AND_NEXT_STEPS.md`.
