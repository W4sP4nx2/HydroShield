# SegFormer-B0 camera baseline

This report covers camera images. See the separate [satellite evaluation](SATELLITE_EVALUATION.md) for MNDWI and SegFormer results on flood imagery.

[Project](../README.md) · [Architecture](ARCHITECTURE.md) · [Frozen aggregate report](../tests/fixtures/public/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json) · [One-frame results](../tests/fixtures/segformer_example.json)

## What we evaluated

We measured **liquid water versus ice or snow inside the annotated lake surface**. The published RGB model is `nvidia/segformer-b0-finetuned-ade-512-512` at revision `489d5cd81a0b59fab9b7ea758d3548ebe99677da`. The [loader](../src/hydroshield/models/segformer.py) verifies the local weights, configuration and processor against [pinned hashes](../src/hydroshield/evaluation/photi_lakeice_ade20k.py). It uses the original 150-class head, resizes logits to input resolution, then counts water, sea, river and lake as water. We did no fitting for this evaluation.

The separate supervised experiment will replace the head with background and water classes. The earlier partial CPU model remains quarantined. Qwen can help select cited wording in an optional local replay. YOLO and SAM are possible later comparisons. None of these three supplies the reported mask.

## Example and pooled evidence

The one-frame run used `Cam0/Winter17-18/StMoritz_Cam0_2017_1203_11_43` from Photi-LakeIce. Before inference, we selected the first sorted eligible mask with at least 10% of each reference class. Of 391,716 pixels, 126,241 were excluded. The reference shows water across the upper part of the frame. The prediction shifts much of that area onto ice and misses 66,276 of 73,520 water pixels.

The aggregate figures below come from the pinned 11 December report. It contains 2,917 image-mask pairs. The evaluator excluded 820 non-RGB masks and one with unmapped colors. Of 2,096 scored frames, 808 have liquid water and 1,288 have only ice or snow on the scored surface. The single image is included in that set. The two rows of results answer different questions.

**Confusion matrices in pixels.** Rows are reference labels. Columns are predictions.

| Scope | Reference | Predicted non-water | Predicted water |
| --- | --- | ---: | ---: |
| One input | Non-water | 137,635 | 54,320 |
| One input | Water | 66,276 | 7,244 |
| All scored frames | Non-water | 370,058,993 | 88,717,798 |
| All scored frames | Water | 148,521,283 | 103,007,239 |

| Scope | Valid pixels | Pixel accuracy | Water IoU | Water F1 | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One input | 265,475 | 54.57% | 5.67% | 10.73% | 11.77% | 9.85% |
| Pooled | 710,305,313 | 66.60% | 30.27% | 46.48% | 53.73% | 40.95% |

Pixel accuracy counts correct pixels of both classes. Water IoU divides true water detections by the union of predicted and labeled water. Water F1 is the Dice score. Precision asks how often predicted water was correct. Recall asks how much labeled water was found. The pooled scores sum counts before computing ratios, so large valid masks carry more weight.

An all-background prediction gets 64.59% accuracy and 0% water IoU. SegFormer improves accuracy by 2.01 percentage points, yet predicts at least one false water pixel in 611 of 1,288 dry frames. A pixel mistake does not directly imply a false operator alert. The dashboard needs its own event-level evaluation.

## Repeat locally

From the source root, use the prepared Python 3.12 environment and the approved local snapshot. The command verifies the archive and uses a new destination directory. Increment the run name if that folder already exists. Inference needs no network or API key.

```sh
DATA="../HydroShield-data"
export HF_HUB_OFFLINE=1
uv run --no-sync python -m hydroshield.cli.score_frame \
  --photi-archive "$DATA/data/raw/photi-lakeice/Dataset.tar.xz" \
  --model-dir "$DATA/models/segformer-b0-pretrained" \
  --reference tests/fixtures/public/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json \
  --output "$DATA/reports/segformer-b0/repeat-01"
```

To rerun a single example, replace `--photi-archive` and its argument with `--image path/to/input.png --mask path/to/reference.png`. Use an aligned, single-channel mask with 0 for non-water, 1 for water and 255 for ignore. The CLI saves `input.png`, `reference.png`, `prediction.png` and `scores.json`. Raw mask values are class IDs. Use the local scorecard for colors. Accuracy needs a reference mask. An unlabelled photo alone cannot establish accuracy.

## Technical limits and next steps

1. **Resolve overlap before fitting.** A reviewer must resolve [22 possible duplicate groups covering 63 MaSTr1325 frames](MASTR1325_DUPLICATE_REVIEW_GATE.md). Freeze a grouped split and record the accepted data, code and authorization hashes. Keep neighboring views together.
2. **Check learnability.** After authorization, train the [two-class SegFormer candidate](../src/hydroshield/pipelines/train_segformer_mvp.py) on the approved marine data. Map source 0 and 2 to background, 1 to water and 4 or 255 to ignore. Verify finite nonzero gradients and the existing ten-image overfit gate of water IoU at least 0.95. This tests the pipeline only.
3. **Evaluate transfer.** Choose settings on calibration data, then score locked test frames once. Compare against the frozen model on identical pixels. Report by camera, season, glare, ice and water presence. Collect independent local labels before making claims about a Brazilian intake. Repeated views of one Alpine lake cannot establish performance there.
4. **Measure the edge system.** Verify ONNX parity and measure end-to-end latency, peak memory and failure behavior on the named Mac. Keep the model and embedding workers separate if memory is tight. Show the cited excerpt when synthesis times out.
5. **Validate operator value separately.** With authorization, compare the existing process with read-only review. Track median acknowledgment time, missed events, false reviews per eligible station-day, unsupported citations and overrides. Keep the human decision and record each reason. No automated intervention follows from these scores.

[Training decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) · [Training runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md) · [Pilot protocol](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md)
