# Kaggle MVP runbook

> **Hold before executing real-data commands.** This is an implementation
> reference. The existing receipt covers the pinned MaSTr1325/SegFormer
> noncommercial thesis experiment. Complete the duplicate review and
> verify the exact reviewed bundle in the runtime before gradients.
> FloodNet, RIWA and commercial use require separate source, checkpoint,
> provenance and evaluation review under
> [ADR-006](ADR-006-PUBLIC-VISION-DATA-AUDIT.md).
> Bounded customer discovery may run in parallel, but it must not request
> utility records, imply procurement or claim readiness. Public training does
> not require utility records and is not an operator study.

This runbook orchestrates reusable modules. It does not copy training logic into notebook cells. Full dataset attachment, mask audit, model download, zero-shot evaluation, overfit, warm training, and export run on Kaggle CUDA. The 8 GB Mac runs only the ten-pair smoke probe and later the fixed ONNX runtime profile.

## 1. Prepare the environment

Use the same accepted duplicate decision, refrozen dataset and input digest
checks as the [Colab runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md). Attach the
bound project, dataset and authorization to the Kaggle session. Install the project research dependencies from its declared environment. Add ONNX export/runtime packages only in the export session. Record the Kaggle image, GPU type, package lock or resolved versions, and dataset revisions in the run report.

Do not put tokens in the notebook. Read private Hub credentials from Kaggle Secrets only when an approved artifact is ready to publish.

## 2. Build and audit manifests

Run `build-image` once per real sequence/split so `group_id` remains the actual
leakage unit. Record authorization status, label provenance and split rationale;
the builder computes image and mask SHA-256 digests. Concatenate the resulting
CSVs in Kaggle, then audit the combined manifest. Real manifests remain in the
controlled run dossier, not Git.

```bash
python -m hydroshield.manifest audit \
  --manifest /kaggle/working/manifest.csv \
  --contract configs/data_contract.yaml \
  --check-duplicates \
  --output /kaggle/working/manifest_audit.json
```

Stop if the command exits nonzero. Inspect warnings rather than converting unknown condition tags into guessed labels.

## 3. Pull the ten-pair local smoke slice

Copy only ten selected training image-mask pairs, their manifest rows, `configs/data_contract.yaml`, and the research package to the Mac research environment. Do not use the PyTorch-free edge environment for this test.

```bash
python -m hydroshield.pipelines.train_segformer_mvp smoke \
  --manifest smoke_test/manifest.csv \
  --contract configs/data_contract.yaml \
  --config configs/kaggle_train.yaml \
  --output-dir smoke_test/report
```

The shape-only probe expects normalized pixels `[10, 3, 512, 512]`, binary/ignored letterboxed targets `[10, 512, 512]`, and finite raw two-class logits `[10, 2, 128, 128]`. Valid target content is `0/1`; letterbox padding is `255` and ignored. It does not load SegFormer and it proves no model quality.

## 4. Run the mapped ADE baseline on Kaggle

After independent review of the ADE class names in `configs/kaggle_train.yaml`:

```bash
python -m hydroshield.pipelines.evaluate_ade_zero_shot \
  --manifest /kaggle/working/manifest.csv \
  --contract configs/data_contract.yaml \
  --config configs/kaggle_train.yaml \
  --device cuda \
  --output /kaggle/working/ade_zero_shot_report.json
```

With the supplied configuration, the command samples 100 rows labeled `test` from each of MaSTr1325 and FloodNet with a fixed seed. It records separate reports and the resolved checkpoint revision and class IDs. **Hold this command** until both source licenses and checkpoint terms are approved, provenance and grouping are verified, and an independent test is frozen. It is not suitable for development iteration on the final test set. The two sources, sample count and `calibration` or `test` split are configurable; the supplied defaults do not establish that FloodNet is permissible or the samples are independent. Use only sources whose terms are approved and reserve the final test from development iteration. Do not infer utility-site performance from its scores.

## 5. Run the ten-image overfit gate on Kaggle

```bash
python -m hydroshield.pipelines.train_segformer_mvp overfit \
  --manifest /kaggle/working/manifest.csv \
  --contract configs/data_contract.yaml \
  --config configs/kaggle_train.yaml \
  --device cuda \
  --authorization /kaggle/working/RUN_AUTHORIZATION.json \
  --output-dir /kaggle/working/overfit
```

The code disables augmentation for this gate, checks finite nonzero gradients, and records trivial all-background/all-water comparisons. Before continuing, save and inspect the ten inputs, targets, initial predictions, and final predictions. “High IoU” is not a complete gate without visual confirmation that the water/background convention is correct.

## 6. Warm-train and export a candidate

```bash
python -m hydroshield.pipelines.train_segformer_mvp train \
  --manifest /kaggle/working/manifest.csv \
  --contract configs/data_contract.yaml \
  --config configs/kaggle_train.yaml \
  --device cuda \
  --authorization /kaggle/working/RUN_AUTHORIZATION.json \
  --overfit-report /kaggle/working/overfit/overfit_report.json \
  --export-onnx \
  --output-dir /kaggle/working/candidate
```

After the preceding authority, protocol and overfit gates pass, the first artifact is fixed-shape, self-contained FP32 ONNX. Run the [locked evaluator](COLAB_GPU_SEGMENTATION_RUNBOOK.md#run-order) with the same inputs and `--run-dir /kaggle/working/candidate`. Inspect its `logits` and `embedding` output names. Save PyTorch and ONNX outputs for the same frozen input, then run:

```bash
python -m hydroshield.evaluation.onnx_parity \
  --reference /kaggle/working/pytorch_outputs.npz \
  --candidate /kaggle/working/onnx_outputs.npz \
  --atol MEASURED_FP32_TOLERANCE \
  --output /kaggle/working/parity_report.json
```

The tolerance must be chosen and recorded for this export and provider before looking at the held-out test. A later FP16 candidate receives its own report and mask-quality regression.

## 7. Return only approved small artifacts to the Mac

After human release review, pull the ONNX candidate, configuration, manifest audit, evaluation report, parity report, and artifact digests. Do not pull full public datasets. Use the existing `backend/app/vision/onnx_segmenter.py` and API path for CPU profiling; do not introduce a second local inference implementation.
