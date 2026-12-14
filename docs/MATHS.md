# What HydroShield should measure

## Equation implementation status

HydroShield uses equations as a measurement contract. A formula is considered
implemented only when its source table, numerator, denominator, code function,
test and decision role are named.

| Equation family | Code | Test evidence | Current use |
| --- | --- | --- | --- |
| Missingness, completeness and contract validity | `hydroshield.evaluation.data_quality.data_quality_rates` | `tests/test_data_engineering_math.py` | Target intake receipt; fixture-tested, target run missing |
| Group leakage | `group_split_leakage` and manifest validation | data-engineering maths and manifest tests | Required zero-leakage gate |
| Population stability index | `population_stability_index` | data-engineering maths tests | Diagnostic for station/season comparison; no universal threshold |
| Revision-bound pre-training equation receipt | `build_pretraining_equation_receipt`, `validate_pretraining_equation_receipt` | thesis-contract and pre-training review tests | Required aggregate/tamper gate before a production training approval |
| Robust median/MAD telemetry rule | `hydroshield.telemetry.evaluate_rules` | readiness and API tests | Frozen IoT/SCADA trigger path |
| Acknowledgement delay and relative median reduction | `acknowledgement_time_summary`, `acknowledgement_time_comparison` | metric and data-engineering maths tests | Primary pilot outcome; target baseline/pilot missing |
| Review burden | `false_reviews_per_station_day` | metric and API tests | Primary burden outcome with independent denominator |
| Agent review trajectory conformance | `hydroshield.agentic_workflow.evaluate_trajectory` | agentic-workflow tests | Optional engineering-process evaluation only; not a product or impact indicator |
| Segmentation, boundary and calibration metrics | `hydroshield.evaluation.metrics` | segmentation metric tests | Optional camera release path only |

The executable walkthrough is
[`notebooks/hydroshield_data_engineering_math.ipynb`](notebooks/hydroshield_data_engineering_math.ipynb),
and the full equation-to-lifecycle contract is
[`product_thesis_eq.md`](product_thesis_eq.md). Paper-level attribution and
adaptation boundaries are in the
[`mathematical equation source map`](research/MATH_EQUATION_SOURCES.md).
The data-, model- and service-readiness checklist and accessible lifecycle
diagrams are in
[`THESIS_READINESS_WALKTHROUGH.md`](THESIS_READINESS_WALKTHROUGH.md).

The two product-level MVP indicators are defined before any optional model
metric. For acknowledged case \(i\), with anomaly onset \(O_i\) and authenticated
operator acknowledgement \(A_i\),

\[
T_i=(A_i-O_i)/60,\qquad
M_{ack}=\operatorname{median}_{i\in\mathcal A}(T_i),\qquad
C_{ack}=|\mathcal A|/|\mathcal C|.
\]

The report always includes median, p90, acknowledged count, unacknowledged
count, total cases and coverage. Missing acknowledgements remain in
\(|\mathcal C|\). The difference and relative reduction are HydroShield-defined
operational outcomes. [Kaplan and Meier (1958)](https://doi.org/10.1080/01621459.1958.10501452)
supports the warning that incomplete time-to-event observations cannot simply
be discarded; it is not claimed as the source of HydroShield's outcome.

For pre-registered eligible station-days \(D_{eligible}\),

\[
F_{review}=N_{false}/|D_{eligible}|.
\]

An eligible station-day is a named station and UTC date with an expected
monitoring opportunity. Only documented planned outages may be excluded. The
report also names total reviews, reviews per station-day and missed events.
This incidence rate is project-defined. The related
[CANARY water-event study](https://doi.org/10.1039/D2VA00014H) supports balancing
event sensitivity against false alarms, not HydroShield's exact denominator.

For a future authorised paired study, the same frozen incident case is reviewed
through the current workflow and the HydroShield evidence view. Define

\[
d_i=T_{current,i}-T_{HydroShield,i}.
\]

Report the median paired difference, case count, acknowledgement coverage and an
interval when the sample supports it. Counterbalance order where practical and
retain unacknowledged cases. Public or synthetic rehearsal data can test this
calculation but cannot estimate a field effect.

The optional agent-review trial has a separate engineering measure:

\[
C_{trajectory}=\frac{N_{conforming\ events}}{N_{recorded\ events}},
\]

where a conforming event matches the approved review step, candidate revision,
evidence-manifest hash and tool policy. The numerator and denominator are always
reported. A value of one means only that the recorded path followed the declared
contract; it does not prove factual correctness, customer value or climate
impact. Compare the deterministic review and agent-assisted review on the same
frozen receipts, and also report unsupported citations, sensitive-data exposure,
latency, cost and human overrides.

The full product-lifecycle equations, including hard data/model/service gates,
robust telemetry scoring and pilot impact, are in
[`product_thesis_eq.md`](product_thesis_eq.md). This page retains the detailed
optional-vision metric reference.

If the camera module is justified by an outcome ablation, use **water–land
Boundary F1 at 3 pixels** as its technical release gate on a fixed target-site
test resolution. It is not the North Star or a climate-impact measure. Also
report water IoU and false positives on scenes with no water. Preserve the test
geography after all model and threshold choices. The equations below define
future reports; the project has no trained student or measured scorecard.

## Training objective and the gradient check

Use a two-class head. For pixel i let pᵢ be the water channel of the softmax over the two logits, and yᵢ be 0 for background or 1 for visible water. Omit uncertain pixels (mask value 255) from both terms. Over valid pixels V use mean cross-entropy plus soft Dice loss.

```text
CE = −sum[yᵢ log(pᵢ) + (1−yᵢ) log(1−pᵢ)] / |V|
Dice loss = 1 − (2 sum(pᵢ yᵢ) + ε) / (sum(pᵢ) + sum(yᵢ) + ε)
L = CE + Dice loss
```

Compute cross-entropy from logits with PyTorch's stable implementation. Skip batches with zero valid pixels. Start with the decoder trainable and the encoder frozen. Compare fine-tuning the encoder at a lower learning rate. Ten reviewed images with visible boundaries, fixed transforms and augmentation disabled should be learnable. Log initial and final loss, nonzero finite gradient norms, intended parameter changes and prediction overlays. Inspect them before spending the free GPU budget on a full run. [SegFormer](https://arxiv.org/abs/2105.15203)

The deferred TensorFlow ablation is a different objective: binary cross-entropy
from a single logit, without Dice. Within each batch it divides weighted loss
by the sum of valid-pixel weights; ignored pixels and letterbox padding have
zero weight. Samples with no valid pixels after preprocessing are rejected.
This requires a Keras runtime supporting `mean_with_sample_weight`; older
runtimes stop instead of silently using an incompatible denominator. Keras
epoch loss aggregates batch results and is not necessarily the pooled
valid-pixel loss across the entire dataset; use the frozen, independent metric
evaluation for the scorecard. Gradient accumulation combines gradients from
microbatch means, so batches with different valid-pixel counts do not in
general equal one pooled large-batch gradient. Record the batch configuration.
See the [Keras loss reduction documentation](https://keras.io/api/losses/).
Start fresh overfit reports and checkpoint directories after this change;
existing reports and resumed checkpoints do not establish this loss contract.

The overlap coefficient is attributed to
[Dice (1945)](https://doi.org/10.2307/1932409), and differentiable Dice-based
segmentation training is related to
[V-Net](https://arxiv.org/abs/1606.04797). Neither paper establishes the proposed
HydroShield loss weights or target-site performance.

## Mask and waterline quality

| Question | Definition and reporting rule |
| --- | --- |
| How much predicted water overlaps real water? | Water IoU = TP/(TP+FP+FN). Dice = 2TP/(2TP+FP+FN). TP, FP and FN count valid water pixels across the slice. Report background IoU separately and two-class mIoU as their mean. |
| How accurately do we trace the observed shore? | Annotate the visible water–land interface and mask unobservable and image-border edges. Boundary precision is the fraction of predicted interface pixels within 3 px of the reference. Boundary recall reverses the direction. Boundary F1 = 2PR/(P+R). Map both to original image coordinates and report resolution per site. |
| How far is the waterline displaced? | At fixed visible reference columns in the site ROI, compute mean absolute vertical displacement in pixels against the human trace. Report how many reference columns have a prediction and how often the entire line is missed. |
| Is the reported height usable? | For a validated fixed-camera mapping, Δh = (reference row − detected row) × metres per pixel. Fit an affine mapping from synchronized gauge pairs with a named datum. On separate events report event-average MAE in metres, signed bias = mean(predicted − reference), worst absolute error and the supported row interval. With missing scale, drift or inadequate gauge pairs, report pixel error only. [Offline stage study](evaluation_contract.md#camera-to-gauge-stage-study) |

Exclude ignored pixels in every denominator. A missing prediction against a visible interface counts as a miss. If both water masks or both interfaces are empty, mark the corresponding overlap metric undefined and report the empty-scene count separately. On verified dry scenes report the fraction with any predicted water at the frozen mask threshold. Publish scene counts, valid pixel counts and per-site results. Report uncertainty across independent sites or sequences when enough groups exist.

Distance-tolerant boundary correspondence follows the evaluation family of
[Martin et al. (2001)](https://doi.org/10.1109/ICCV.2001.937655) and
[Martin et al. (2004)](https://www.math.ucdavis.edu/~saito/data/image-segmentation/martin-fowlkes-malik.pdf).
The three-pixel tolerance remains a HydroShield proposal.

## Calibration and review load

The current edge implementation averages the highest-scoring tenth of pixels to form a frame-level water-presence score p. For class water use p, for non-water use 1−p. Compute each frame's true-label nonconformity score sᵢ = 1−p(true class). The offline camera study takes the maximum of sᵢ within each approved calibration event. For n events at error level α, take rank k = ceil((n+1)(1−α)) among the event maxima in ascending, one-based order. When k exceeds n, the full set is the conservative bound and the study holds before evaluation. Include each class whose nonconformity score is at most the fitted quantile. Record the score definition, model and threshold with the fit.

Apply exchangeability to complete events sampled under the same protocol. In that case the marginal target is coverage of all sampled labels in a new event. A new camera, basin or sampling process can violate that assumption. Report observed event and frame coverage, singleton fraction, review fraction and accepted-case error separately. Coverage at 95% is a project target. Check support by camera and class. Conditional slice estimates may need more events. For expected calibration error use a declared binning rule, for example ten equal-width bins on predicted-class confidence, and sum each bin's frequency times the absolute accuracy–confidence gap. [Conformal prediction](https://arxiv.org/abs/2107.07511) · [Offline study commands](evaluation_contract.md#camera-confidence-study)

The Brier score is from
[Brier (1950)](https://doi.org/10.1175/1520-0493%281950%29078%3C0001%3AVOFEIT%3E2.0.CO%3B2),
bin-based calibration reporting is related to
[Guo et al. (2017)](https://proceedings.mlr.press/v70/guo17a.html), and the
split-conformal basis is supported by
[Lei et al. (2018)](https://doi.org/10.1080/01621459.2017.1307116).

## Rare telemetry events and operational costs

For a labeled replay, define the event interval, alarm threshold and matching window on development data. Match each alarm episode to at most one reference event and vice versa. Report event precision = matched episodes / emitted episodes, recall = matched events / true events, false episodes per station-day, and time from onset to first detection. For ranked window scores report average precision, AP = sum over thresholds of (increase in recall × precision), with positive prevalence and window duration alongside it. Missing a true event and generating a false page have different operational costs. Let the duty operator set the acceptable false-page budget and choose the validation threshold with the best recall inside it. Report the frozen threshold on test. Accuracy alone hides missed rare events.

## Resource and decision evidence

Record training minutes per run and peak GPU memory on Kaggle. On the named 8 GB Mac record input resolution, sample count, concurrency, provider, model digest and Qdrant size. Measure p95 as the 95th percentile of warm request durations through deterministic vision and retrieval. Record cold start and complete requests with Ollama separately. Measure peak resident memory of the edge process and whole-machine memory pressure during synthesis separately. The project targets at most 120 ms p95 and 450 MB peak edge RSS. No run currently demonstrates those limits.

Project targets also include 0.86 water mIoU, 0.78 hard-negative mIoU and 0.82 boundary F1. The historical label “water mIoU” is ambiguous. For the first scorecard, propose pooled foreground IoU ≥0.86 on all eligible held-out frames and two-class mIoU ≥0.78 on the predefined mixed hard-negative slice. Have the evaluation owner record agreement on that interpretation before running the test. Publish both foreground IoU and two-class mIoU. Name each hard-negative slice. Only promote a candidate after reviewing misses, calibration, ONNX parity and held-out performance together. [Implementation gates](../implementation.md)
