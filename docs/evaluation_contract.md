# HydroShield evaluation contract

This contract separates metric definitions from release thresholds. No metric value in this document is a measured model result.

## Required mask reports

For valid pixels only (`truth != 255`), report the confusion counts and:

```text
Water IoU = TP / (TP + FP + FN)
Background IoU = TN / (TN + FP + FN)
mIoU = mean of the defined class IoUs
Water Dice = 2TP / (2TP + FP + FN)
```

The evaluator reports pooled overlap, per-sample records, and the dry-scene
false-positive rate. A frame enters the dry-scene denominator when its
evaluated region has at least one valid reference pixel and zero labeled
water pixels. Fully ignored masks are reported separately. The dry-scene
rate is the fraction of eligible dry frames with at least one predicted
water pixel in the valid region. When there are zero eligible dry frames,
the rate is undefined (`null`).

## Boundary F1

The implementation extracts the water/background interface while excluding the outer image border and ignored pixels. Predicted interface pixels match reference pixels within a declared Chebyshev-radius tolerance. Precision, recall, and F1 use the matched boundary pixels.

The default is three pixels because the project documents that convention. It is not yet an acceptance threshold. Every report must record:

- the evaluated image resolution;
- the tolerance in pixels;
- whether masks were evaluated in resized or original coordinates;
- the number of defined and undefined boundary cases.

A one-pixel tolerance at 512 pixels is not physically equivalent to one pixel in an original 4K frame. The evaluation owner must justify a frozen tolerance before comparing releases.

The CUDA warm trainer uses `target_boundary_f1`. Before fitting, it freezes
the ordered calibration IDs whose reference masks have an interface on the
unaugmented scoring grid. Each epoch scores that same set, including a
zero for any missed reference boundary. If the set is empty, the trainer
stops before fitting. The report names the supported samples and group
count. It also counts masks with valid pixels where an interface was
predicted despite having no reference interface. Read that count alongside
the dry-scene false-positive rate, which also detects all-water predictions
on dry frames.

The historical `mean_boundary_f1` field averages defined values across masks
where the reference or prediction has an interface. Its denominator can
vary with the prediction. Locked reports and existing artifact readers
continue to use that field.

## Pixel waterline error

For every column with visible reference water, take the first reference water row and the first predicted water row. Report mean absolute vertical displacement over comparable columns, reference column count, comparable count, missed count, and miss rate. Missing predicted water in a visible reference column is a miss and is not dropped from the report.

Metres are a separate site-calibration result. A scalar or homography must be validated for the named camera before reporting physical error.

### Camera-to-gauge stage study

The target vision API reports the shoreline in native pixels. It returns
`water_level_delta_m: null`. The legacy reference row and scale fields
still parse for the signed synthetic rehearsal, where any illustrative
metre value carries `water_level_delta_basis: "synthetic_fixture"`. Vision
retrieval uses the water fraction and, when available, the pixel row.

Use the offline study to compare the serving shoreline estimator with
independent, quality-accepted gauge readings for the same water reach.
The owner approves one fixed camera pose and native frame geometry, one
gauge and datum, the input digests, a maximum timestamp difference and
error limits before fitting. Changes to the installation, lens, view or
gauge datum require fresh evidence. The capture index supplies source
revision and custody. The approved plan records the pose, whose stability
the study owner verifies. [USGS camera and gauge comparison](https://pubs.usgs.gov/publication/70261771) · [Gauge datum and leveling](https://pubs.usgs.gov/publication/tm3A19)

Prepare separate calibration and validation pair rosters using the
`StageRoster` schema. Each pair names one capture, event, sequence,
duplicate group and one gauge reading ID with its observed time, level in
metres and accepted quality. The study checks scope, UTC timestamps,
consistent gauge provenance and overlap before opening camera frames.
It runs the digest-bound ONNX graph for both roles and rejects unexpected
decoded dimensions and missing, degraded or non-visible shorelines.
The fitted map uses the serving image-wide shoreline median. A site
where that median moves for reasons other than water stage needs a
different estimator and an independently validated study.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.camera_stage_calibration \
  --plan "$stage_plan" --approved-plan-sha256 "$stage_plan_sha256" \
  --model "$onnx_model" --vision-calibration "$mask_calibration" \
  --calibration-pairs "$calibration_pairs" --calibration-captures "$calibration_capture_index" \
  --validation-pairs "$validation_pairs" --validation-captures "$validation_capture_index" \
  --data-root "$data_root" --output "$stage_study_dir"
```

Use a fresh output directory. The study fits the relation
`stage_m = intercept_m − meters_per_pixel × shoreline_row_px`, weighting
calibration events equally. It checks event-average absolute error and
signed bias, worst absolute pair error, tested support and out-of-range
counts on validation. A passing report records the row interval spanned
by independent validation within the fit range. Any validation pair
outside the fit range holds the study. The report is offline measurement
evidence. A utility release needs approved, per-capture geometry binding
before showing its estimates to operators.

## Calibration and conformal review load

Pixel calibration reports ten-bin expected calibration error and Brier score using water probabilities. The bin count is recorded. ECE below any proposed value is not a release gate until a baseline and evaluation owner establish it.

Frame-level conformal reporting includes empirical coverage, singleton rate, rejection/review rate, observed error among accepted singleton cases, and the sample count and grouping assumptions.

Target-site serving returns `uncalibrated` and routes the frame to human
review. The signed target metrics cover mask quality and runtime. Enabling
target-site conformal decisions requires a model-bound threshold fitted on
an authorized calibration cohort with distinct capture groups and a
coverage and accepted-error report from an independent cohort. The local
signed synthetic rehearsal uses a fixture threshold to exercise both
branches of the review gate.

### Camera confidence study

Use a frozen ONNX graph and independently adjudicated whole-frame water
presence. A dry mask can contain ignored regions, so it takes a whole-frame
adjudication to establish `non_water`. The raw score is the mean of the
highest-scoring tenth of pixels after reconstruction to the original grid.
The signed mask threshold remains a binding input to the graph rehearsal.

The fit uses the maximum true-label nonconformity score in each calibration
event. It then takes the one-based rank `ceil((n + 1) × (1 − alpha))`
among the `n` event maxima, without interpolation. With `alpha = 0.05`,
at least 19 independent calibration events are needed for a rank inside
the sample. An unavailable rank or a threshold of 1 holds the study before
it opens evaluation data. Under exchangeability of complete events with the
same frame selection protocol, the coverage target applies to all sampled
frames of the next event together. Camera or weather changes can break
that assumption. [Split conformal reference](https://arxiv.org/abs/2107.07511)

The study owner freezes the plan JSON and records its approved SHA-256.
Its fields are defined by `ConfidencePlan`. It names the source authority,
approved station and cameras, thread count, model, mask calibration,
development inventory, both roster digests and the error level. Set
`evaluation_claim_directory` to a pre-existing absolute directory under the
owner's control, with one shared directory for the study's evaluators. Each
roster binds its capture index and records the capture, event, sequence,
duplicate group, adjudication ID and binary label for every eligible frame.
The evaluation reserves the exact roster digest in that directory before
reading it, including when a copy of the fit is supplied.

Run the two phases from the project directory. The output directories must
be fresh. The values for the plan pin and fit pin are recorded by the owner
before those inputs are consumed.

```sh
export PYTHONPATH=src:.
module=hydroshield.evaluation.camera_confidence
.venv/bin/python -m "$module" fit \
  --plan "$plan" --approved-plan-sha256 "$plan_sha256" \
  --roster "$calibration_roster" --capture-index "$calibration_captures" \
  --development-inventory "$development_inventory" --data-root "$data_root" \
  --model "$onnx_model" --vision-calibration "$mask_calibration" --output "$fit_dir"

.venv/bin/python -m "$module" evaluate \
  --plan "$plan" --approved-plan-sha256 "$plan_sha256" \
  --fit "$fit_dir/confidence_fit.json" --approved-fit-sha256 "$fit_sha256" \
  --roster "$evaluation_roster" --capture-index "$evaluation_captures" \
  --development-inventory "$development_inventory" --data-root "$data_root" \
  --model "$onnx_model" --vision-calibration "$mask_calibration" --output "$evaluation_dir"
```

The evaluation checks file hashes and event, sequence, duplicate and RGB
overlap against the frozen development inventory and scored calibration
rows. A degraded eligible frame fails the attempt so the measured
denominator cannot silently shrink. The report shows all-frame event
coverage, per-frame coverage, empty and two-label sets, singleton and
review rates, and error among accepted frames and events. An accepted
event has at least one singleton. Its accepted result is counted as
wrong if any of its singletons is wrong. Class and camera slices report
their own counts. Conditional error is unavailable when nothing was accepted.

The reports are offline study evidence. Target serving still uses human
review. Run the two-role generated ONNX rehearsal with
`PYTHONPATH=src:. .venv/bin/python -m pytest -q tests/test_camera_confidence_cli.py`.

## ONNX parity

The edge artifact contract is fixed:

```text
input:      pixel_values [1, 3, 512, 512], float32 for the first export
output 1:   logits       [1, classes, h, w]
output 2:   embedding    [1, dimensions]
names:      exactly logits and embedding
provider:   CPUExecutionProvider for the current Mac runtime
```

`compare_outputs` rejects name and shape drift, non-finite values, and deltas beyond the recorded absolute/relative tolerance. The first export is FP32. FP16 or INT8 promotion requires a separate measured tolerance, mask-quality regression, artifact size, latency, and RSS report.

Compare saved reference and candidate arrays without loading a model:

```bash
python -m hydroshield.evaluation.onnx_parity \
  --reference pytorch_outputs.npz \
  --candidate onnx_outputs.npz \
  --atol MEASURED_TOLERANCE \
  --output parity_report.json
```

Evaluate a saved mask archive containing `truth`, `prediction`, optional `water_probability`, and optional `sample_id` arrays:

```bash
python -m hydroshield.evaluation.evaluator \
  --archive predictions.npz \
  --boundary-tolerance 3 \
  --output evaluation_report.json
```

Synthetic arrays in unit tests prove arithmetic and contracts only. Deployment evidence additionally needs reviewed masks, worst-case overlays, a target-site test, and human release review.

## Reviewed MaSTr1325 calibration baselines

The fixed rules predict all background, all water, water in the lower half
of the letterboxed image, and water where blue exceeds red and green.
They use the trainer's unaugmented calibration grid, label mapping and ignore
mask. No rule parameters are fitted. The command verifies the post-review
refreeze and the selected image and mask checksums. It opens only the
calibration images and masks.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.camera_calibration_baselines \
  --bundle "$reviewed_bundle" --contract configs/data_contract.yaml \
  --training-config configs/kaggle_train.yaml --output "$baseline_receipt"
```

Use the exact data contract and training configuration for the candidate.
Append `--candidate-run "$train_run"` after supervised training. The command
verifies the dossier, configuration, refreeze, sample order and valid-pixel
count before comparing scores. The report records pooled water IoU,
historical mean Boundary F1, reference-supported Boundary F1 and
their differences in absolute metric units. The reference-supported
difference requires per-sample boundary counts and identical support IDs
across the candidate and baselines. The separate locked test retains its own reservation.
Calibration agreement on these public similarity groups supports an
engineering comparison. Capture independence and field transfer require
independent target evidence.

## Calibration scoring in camera pixels

The local diagnostic runs one parity-verified ONNX graph on the frozen
calibration pairs. It verifies the dossier, ONNX export and parity report,
manifest, configuration and data contract. It checks the reviewed refreeze
when the data is MaSTr1325. The tool reads the matched image and mask bytes
only for calibration and writes a new JSON receipt outside the run and
reviewed bundle.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.calibration_geometry \
  --run-dir "$train_run" --manifest "$reviewed_bundle/manifest.csv" \
  --contract "$data_contract" --config "$training_config" \
  --variant fp32 --output "$geometry_receipt"
```

The same ONNX logits feed all three measurements. Each reports its own
valid-pixel count, grouped sample IDs and boundary tolerance.

| Receipt field | Pixel coordinates and probability calculation |
| --- | --- |
| `model_grid` | The padded model canvas. Resize logits before softmax and ignore label padding. |
| `native_from_model_grid` | The original image. Restore the model-grid probabilities to show the effect of cropping and resampling on the score. |
| `native_serving` | The original image. Compute softmax before the serving probability restoration. |

Compare the two native results on their shared valid pixels to quantify
the effect of softmax ordering. The tolerance is expressed in the pixels
of each grid. For an image reduced to half size, a three-pixel error on
the model canvas can correspond to six pixels on the camera image.
The diagnostic reports the resulting differences without changing
checkpoint selection, threshold or the locked evaluation.
Generated geometry checks (`outputs/HydroShield-rank8-qa/calibration-geometry/README.md`)

## Fixed baselines in the one-time ONNX evaluation

The locked test reservation records four fixed masks before scoring. They are
all background, all water, the lower half of the original frame, and pixels
whose blue channel exceeds both red and green. Eligible ONNX exports and
fixed masks use the same original image grid, valid label pixels, frame IDs
and group IDs. The checkpoint diagnostics keep their own letterboxed grid.

Read `onnx_baselines` in `locked_test_report.json` for the per-frame
metrics. The report's `onnx_baseline_deltas` gives each ONNX export's
pooled water-IoU and mean Boundary F1 margin over each fixed mask. A positive
margin favors the candidate for that metric. Undefined scores stay null.
Use calibration to choose the model and threshold. Use the locked report
to assess the frozen choice, with separate target-site evidence for release.

The evaluator verifies image and mask bytes against the manifest at decode
time. A failed attempt keeps the `STARTED` reservation for investigation.
[Frozen evaluation runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md)

## Mapped ADE zero-shot baseline

`evaluate_ade_zero_shot.py` resolves the configured semantic names against the checkpoint's own `id2label` map and records the resolved class IDs, labels, and checkpoint revision. The current proposed natural/open-water mapping is `water`, `sea`, `river`, and `lake`. A reviewer must approve that semantic choice before the run. The decision rule maps the 150-class ADE argmax to binary water; it does not replace the checkpoint head and call the result zero-shot.

With the supplied configuration, the evaluator selects 100 rows labeled `test` from each of MaSTr1325 and FloodNet and reports them separately; it refuses to run without CUDA. The source list, sample count and `calibration` or `test` split are configurable. These defaults do not validate the license, source grouping or independence of those rows. Hold execution until the exact dataset and checkpoint terms are approved and group, duplicate and pretraining overlap are audited under [ADR-006](ADR-006-PUBLIC-VISION-DATA-AUDIT.md). Freeze the independent test before evaluation; do not use it for repeated development. Scores must not be pooled into a utility-site claim.
