# Satellite evaluation on one held-out flood event

**Decision on 14 December 2026 — keep the optical model in research.** On the US event of 22 May 2019, MNDWI found more labeled water and traced its boundaries more accurately than the RGB models. The SegFormer-B0 LoRA candidate failed both comparisons in the [study protocol](ADR-019-SEGFORMER-OPTICAL-TRAINING.md). The model has no serving route or authority over intake reviews.

[Phase review](PROJECT_PHASE_REVIEW.md) · [Camera results](BASELINE.md) · [Sources and limits](../cites/README.md) · [Aggregate scores](../tests/fixtures/optical/scores.json)

## What the experiment measured

The [Sen1Floods11](https://github.com/cloudtostreet/Sen1Floods11) hand labels cover open water, including water already present before the flood. HydroShield selected paired Sentinel-2 Level-1C images and hand masks from events with same-day optical and radar acquisitions. The team split entire events in time order and kept previously inspected Bolivia and Ghana examples outside this experiment. This differs from the published chip split.

| Role | Events | Pairs | Kept | Excluded |
| --- | --- | ---: | ---: | ---: |
| Training | India 2016 and Pakistan 2017 | 96 | 85 | 11 |
| Validation | Paraguay 2018 | 67 | 65 | 2 |
| Test | USA 2019 | 69 | 67 | 2 |

The [split ledger](../tests/fixtures/optical/splits.csv) excludes chips with less than 50% valid coverage. [Preparation](../src/hydroshield/pipelines/sen1_optical.py) requires matching grids, valid labels and positive, usable pixels across all selected bands. It checks duplicates and geographic overlap between splits. No separate cloud mask was available for these chips.

The [trainer](../src/hydroshield/cli/train_sen1.py) initialized a two-class decoder on the published ADE20K SegFormer-B0 encoder. Both fits used 256 × 256 RGB inputs, eight epochs, batch size four, seed 42 and a 0.5 water threshold. The [LoRA fit](../tests/fixtures/optical/lora.json) also trained 32,768 adapter parameters in 16 attention projections. It selected epoch seven by validation IoU. The [decoder-only fit](../tests/fixtures/optical/decoder.json) selected epoch eight. The [test plan](../tests/fixtures/optical/test-plan.json) fixes the model comparison, test IDs and run digest.

## Results

All six methods used the same 17,415,398 valid pixels. Water IoU, precision and recall pool the confusion counts. Boundary F1 averages chip scores with a three-pixel tolerance at the original 512 × 512 resolution.

| Method | Water IoU | Mean boundary F1 | Water precision | Water recall |
| --- | ---: | ---: | ---: | ---: |
| MNDWI | 76.54% | 83.62% | 83.14% | 90.60% |
| NDWI | 52.94% | 63.61% | 98.03% | 53.51% |
| Decoder only | 18.46% | 7.98% | 31.14% | 31.20% |
| SegFormer-B0 with LoRA | 17.14% | 10.23% | 23.17% | 39.72% |
| Published ADE20K | 7.21% | 0.97% | 29.97% | 8.67% |
| RGB logistic regression | 5.50% | 12.53% | 7.15% | 19.30% |

**LoRA confusion matrix.** Rows show reference pixels. Columns show predictions.

| Reference | Predicted non-water | Predicted water |
| --- | ---: | ---: |
| Non-water | 15,579,854 | 1,043,320 |
| Water | 477,530 | 314,694 |

The [mask audit](../tests/fixtures/optical/audit.json) checked 402 chip and method combinations. LoRA missed all labeled water on 24 chips. It recovered more water than the decoder-only fit across the test event, but the additional false positives reduced its IoU. Only 4.55% of test pixels represented water. Always predicting background would exceed 95% pixel accuracy while finding no water.

## Reproduce the table

From a checkout with Python 3.12, run this offline check. It needs no credentials, model files or imagery.

```sh
PYTHONPATH=src python3 -m hydroshield.evaluation.optical_report
```

The [recount](../src/hydroshield/evaluation/optical_report.py) checks the stored score, plan, [run lock](../tests/fixtures/optical/lock.json) and fit digests. It then rebuilds the table from [402 rows of chip counts](../tests/fixtures/optical/chips.csv). The source checkout can verify the arithmetic. Verifying predictions against original masks requires the local data workspace.

On the original Mac, see `outputs/Training/rerun.md`. The frozen run uses the version of `evaluation/local_optical.py` in the model's `replay-src` folder. A later optional output-shape argument changed the current source hash. Keep the original lock intact. The local replay verified the locked code, weights, saved masks and error counts without refitting.

## What changes next

MNDWI uses a shortwave infrared band, while NDWI uses near infrared. The RGB models had neither band. This experiment cannot isolate the effect of architecture, spectral information, land cover or season. The 67 chips come from one event and share scene conditions. They provide no estimate of performance at a Brazilian intake.

Reserve unseen events before comparing RGB, RGB plus NIR, and RGB plus NIR and SWIR at equal budgets. Keep the US event out of tuning. Report performance by event, cloud support and shoreline complexity. A flood-change study would also need a dated pre-event baseline and independent inundation labels. A utility study separately needs authorized observations, incident adjudication and human review measures.

