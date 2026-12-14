# HydroShield product-thesis equations

Status: lifecycle contract, 2026-11-27  
Claim level: implemented equations and proposed gates; no field-effect result

Equation attribution: [`research/MATH_EQUATION_SOURCES.md`](research/MATH_EQUATION_SOURCES.md)

## 1. Purpose and claim discipline

These equations connect the data-engineering, model-development, release and
pilot lifecycles. They do not turn an exploratory public dataset into field
evidence. Every reported value must be labelled **proposed**, **exploratory**,
**validation**, **held-out test**, or **pilot measured**, and must name its data,
site, period, revision and denominator.

HydroShield does not learn one multimodal weighted score. IoT, SCADA,
laboratory, climate and camera records retain separate contracts and meanings.
The first product detector is an operator-approved rule set plus a per-station
robust baseline. Laboratory measurements and responsible humans retain the
authority to confirm contamination, compliance and public-health implications.

## 2. Hard readiness gates

Readiness is a logical conjunction, not an average:

\[
G_{data}=I(A\land P\land S\land U\land T\land O),
\]

where \(A\) is written authorization, \(P\) provenance, \(S\) valid source
schemas, \(U\) units/methods, \(T\) facility-and-time grouping, and \(O\)
outcome definitions and adjudication. Any false term makes \(G_{data}=0\).

\[
G_{model}=G_{data}\,I(F\land C\land E\land H),
\]

where \(F\) is a frozen detector or model, \(C\) calibration, \(E\) grouped
evaluation and \(H\) human release approval.

\[
G_{service}=G_{model}\,I(B\land R\land Q),
\]

where \(B\) is a valid signed release bundle, \(R\) runtime compatibility and
\(Q\) an approved exact scope and effective policy snapshot. Analysis is
enabled only when \(G_{service}=1\); health diagnostics remain available when
it is zero.

Security is a cross-cutting conjunction, not an averaged model score:

\[
G_{CIA}=I(C_{confidentiality}\land I_{integrity}\land A_{availability}).
\]

At each lifecycle stage, the relevant CIA evidence must pass alongside the
stage gate. Confidentiality includes least-privilege access, approved data
location and environment-only secrets. Integrity includes immutable source
hashes, explicit quarantine, equation-receipt digests, clean code revisions and
signed artifacts. Availability includes health-only degraded behavior,
deterministic operation without a Gemini dependency, recovery procedures and
measured resource budgets. \(G_{CIA}\) is a governance formalization, not a
claim of NIST certification. The detailed evidence mapping is in
[`THESIS_READINESS_WALKTHROUGH.md`](THESIS_READINESS_WALKTHROUGH.md), using the
[NIST SP 800-53 control catalog](https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final)
as a tailoring reference.

## 3. Data-engineering equations

These equations are implemented in
`hydroshield.evaluation.data_quality`. Each function returns counts alongside
rates so a thesis table cannot publish a percentage without its denominator.
The expected-observation registry is defined independently of received rows;
otherwise missing records would disappear from the calculation.

The quality dimensions and measurement workflow are related to
[Batini et al. (2009)](https://doi.org/10.1145/1541880.1541883); the exact
expected-observation denominators below are HydroShield operational definitions.

For feature \(j\) over \(n\) expected observations, missingness is

\[
M_j=\frac{1}{n}\sum_{i=1}^{n}I(x_{ij}\text{ is missing}),
\qquad C_j=1-M_j.
\]

Completeness \(C_j\) is not validity. After unit, range, calibration, method and
quality checks, define

\[
V_j=\frac{\#\{x_{ij}:x_{ij}\text{ passes its source contract}\}}
          {\#\{x_{ij}:x_{ij}\text{ was expected}\}}.
\]

HydroShield reports both values by station, source and period. It records
missingness rather than silently forward-filling it. Suspect physical readings
are retained with quality status instead of being deleted as statistical
outliers.

### Duplicate and split leakage

For group \(g\) and split assignment \(s(g)\), leakage is

\[
L=\sum_g I\bigl(|\{s: g\in s\}|>1\bigr).
\]

Release requires \(L=0\). A group is the largest defensible dependency unit:
facility and time block for telemetry; site, camera, sequence and incident for
vision. Byte-identical and visually identical images must also remain on one
side of a split.

The zero-leakage count is project-defined. Its blocked validation rationale is
supported by [Roberts et al. (2017)](https://doi.org/10.1111/ecog.02881).

### Distribution shift

Using bins fixed on training data, population stability index is

\[
PSI=\sum_{b=1}^{B}(q_b-p_b)\log\frac{q_b+\epsilon}{p_b+\epsilon},
\]

where \(p_b\) and \(q_b\) are training and comparison proportions. PSI is a
diagnostic, not an automatic release rule. A site/season shift triggers slice
review and possible recalibration; it is never used to erase difficult cases.
This use follows the limitations discussed by
[Becker and Becker (2021)](https://doi.org/10.1016/j.procs.2021.09.112); no
generic PSI threshold is adopted.

### Revision-bound pre-training receipt

`build_pretraining_equation_receipt` evaluates completeness, validity, group
leakage and PSI from frozen inputs, records the source-specific thresholds and
binds the aggregate result to a candidate revision with SHA-256. The
deterministic pre-training review recomputes the receipt digest and its derived
rates and booleans instead of trusting reported `PASS` fields.

The hard mathematical gate is

\[
G_{math}=I(C_j\ge C_j^{min})\,
         I(V_j\ge V_j^{min})\,
         I(L=0).
\]

The source contract supplies (C_j^{min}) and (V_j^{min}) before the target
audit. PSI is deliberately absent from (G_{math}): it is reported for slice
investigation and cannot gain release authority from a universal scorecard
heuristic. A passing synthetic receipt proves only arithmetic and tamper
detection. It cannot satisfy (G_{data}) without authorized target evidence.

## 4. Core public satellite-context equations

Satellite context is now core to the thesis ablation under
[`ADR-005`](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md), but it remains context:
it cannot identify a contaminant or confirm potability. For GPM precipitation
rate (r_t) in millimetres per hour and explicit duration (Delta t_t),

\[
P_{a:b}=\sum_{t=a}^{b}r_t\Delta t_t,
\qquad
C_P=\frac{\sum_t I(r_t\ valid\land\Delta t_t>0)}{N_{expected}}.
\]

Missing intervals are excluded and exposed through (C_P); they are never
silently converted to zero rainfall. A baseline anomaly is defined only when
the median absolute deviation is non-zero:

\[
z_P=\frac{P-\widetilde P_{base}}
          {1.4826\,MAD(P_{base})}.
\]

For Sentinel-2 Level-2A surface reflectance, the implemented optical indices are

\[
NDWI=\frac{Green-NIR}{Green+NIR},\qquad
MNDWI=\frac{Green-SWIR}{Green+SWIR}.
\]

NDWI is attributed to [McFeeters (1996)](https://doi.org/10.1080/01431169608948714)
and MNDWI to [Xu (2006)](https://doi.org/10.1080/01431160600589179). A paper
defines the index, not a universal water threshold or a HydroShield result.

Let \(q_i\) be a quality-mask decision and \(\tau\) a threshold frozen on
development data. The valid and water fractions are

\[
Q_{valid}=\frac{\sum_i I(q_i=1\land x_i\ finite)}{N},\qquad
f_w=\frac{\sum_i I(q_i=1\land x_i>\tau)}
          {\sum_i I(q_i=1\land x_i\ finite)}.
\]

The change and aligned cross-sensor disagreement diagnostics are

\[
\Delta f_w=f_w(t)-\operatorname{median}(f_w^{base}),\qquad
D_{S1,S2}=|f_{S1}-f_{S2}|.
\]

No universal \(Q_{valid}\), \(\tau\), \(z_P\), \(\Delta f_w\) or
\(D_{S1,S2}\) cutoff is adopted. They must be fixed for the named AOI, product,
processing revision and operator question. Low coverage, undefined scale or
unresolved radar/optical disagreement routes to review.

The implementation in `hydroshield.ndwi` and
`hydroshield.satellite_context` passes synthetic fixtures, and the controlled
`itajai_blumenau_research_aoi_v1` receipt binds NDWI/MNDWI to real Sentinel-2
pixels and aligns real Sentinel-1 RTC VV/VH arrays. Those values prove execution
only: the 0.0 index thresholds are exploratory and uncalibrated. GPM has 48
pinned real CMR granule records, but pixel values and accumulation remain
**undefined for the thesis study**, not zero. Remaining evidence is an
Earthdata-authorized GPM subset, independent scene/alignment review,
development-frozen thresholds, spatial-temporal leakage audit, event reference
and paired context-hidden/context-shown operator ablation.

## 5. Telemetry-first detector

For measurement \(x_t\) at one station, estimate the training-period median
\(m\) and median absolute deviation:

\[
MAD=\operatorname{median}(|x_i-m|).
\]

When \(MAD>0\), the robust score is

\[
z_t=\frac{x_t-m}{1.4826\,MAD}.
\]

The constant makes the scale comparable with a standard deviation under a
normal distribution, but no normality assumption is required for ranking.
When \(MAD=0\), HydroShield does not invent an epsilon: the rule must include
an operator-approved physical limit or an absolute change threshold tied to
sensor resolution.

The normalized MAD and 1.4826 consistency factor are attributed to the robust
scale literature, including
[Rousseeuw and Croux (1993)](https://doi.org/10.1080/01621459.1993.10476408).

A record breaches rule \(r\) when

\[
b_{t,r}=I(x_t<\ell_r\;\lor\;x_t>u_r\;\lor\;|z_t|\ge\tau_r
\;\lor\;|x_t-m|\ge d_r),
\]

using only configured terms. For \(k_r\) required breaches among \(n_r\)
observations,

\[
A_r=I\left(\sum_{t=1}^{n_r}b_{t,r}\ge k_r\right).
\]

The persistence window, limits and threshold are developed on training replay,
approved by the operator, frozen before test and stored in the signed release
bundle. A laboratory record is evidence, not a feature used to train the
telemetry detector. Record presence is not an incident. A laboratory trigger
requires a valid result, explicit `ABNORMAL` interpretation, and a method and
decision basis approved for the named scope. A normal result remains context.

### Operational threshold selection

Let \(B_{operator}\) be the written review budget. Select the development
threshold by constrained optimization:

\[
\tau^*=\arg\max_{\tau}\operatorname{EventRecall}(\tau)
\quad\text{subject to}\quad
\operatorname{FalseReviewsPerStationDay}(\tau)\le B_{operator}.
\]

The frozen \(\tau^*\) is evaluated once on untouched facility/event/time
groups. Accuracy is not the selection objective because rare missed events and
false reviews have different costs.

The related [CANARY study](https://doi.org/10.1039/D2VA00014H) supports the
event-sensitivity/false-alarm trade-off; HydroShield's constrained objective,
review budget and thresholds remain project-specific.

## 6. Optional foundation-assisted vision and SegFormer-B0

The literature synthesis and component-status boundary are documented in
[`research/LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md`](research/LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md).
HydroShield is not itself a foundation model. DINOv2, SigLIP and SAM 2 are
proposed offline teacher or mask-drafting components; ConvNeXt-Tiny is a
pretrained convolutional comparator; SegFormer-B0 is the compact proposed edge
student. No target-site result exists for any of them.

### Implemented prototype and ensemble baseline

For frozen encoder \(f_m\), normalize the embedding

\[
h_m(x)=\frac{f_m(x)}{\max(\lVert f_m(x)\rVert_2,\epsilon)}.
\]

For support set \(S_y\), the implemented single class prototype, cosine score
and temperature-scaled probability are

\[
c_{m,y}=\operatorname{normalize}\left(
\frac{1}{|S_y|}\sum_{i\in S_y}h_m(x_i)\right),
\qquad s_{m,y}(x)=h_m(x)^\top c_{m,y},
\]

\[
p_m(y\mid x;T_m)=
\frac{\exp(s_{m,y}(x)/T_m)}
{\sum_{y'}\exp(s_{m,y'}(x)/T_m)}.
\]

The implemented soft vote is

\[
\bar p(y\mid x)=\sum_{m=1}^{M}w_m p_m(y\mid x;T_m),
\qquad w_m\ge0,\quad\sum_mw_m=1.
\]

Prototype classification is related to
[Snell et al. (2017)](https://proceedings.neurips.cc/paper_files/paper/2017/hash/cb8da6767461f2812ae4290eac7cbc42-Abstract.html),
and temperature fitting is related to
[Guo et al. (2017)](https://proceedings.mlr.press/v70/guo17a.html).
The current code implements a single normalized class mean for supported
pretrained backbones. DINOv2, SigLIP, five spherical prototypes per class and
SAM-2 drafting remain proposed experiments.

### Model weights, comparisons and environmental bias

Three different meanings of “weight” must not be mixed:

1. neural parameters \(\theta\), learned by minimizing the training loss;
2. loss coefficients, currently one for cross-entropy and one for Dice; and
3. ensemble coefficients \(w_m\), which combine calibrated model probabilities.

The implemented ensemble supports equal weights and validation-F1-proportional
weights,

\[
w_m^{equal}=\frac{1}{M},\qquad
w_m^{F1}=\frac{F1_m^{dev}}{\sum_jF1_j^{dev}}.
\]

The second rule is a proposed development-only heuristic. It can overweight
correlated models and must be frozen before the test. The comparison therefore
reports the best single model, equal vote and F1-weighted vote on the same
grouped holdout. A weight is not evidence that a model is trustworthy, causal or
unbiased. No target-data ensemble weight or neural-parameter result exists.

For environmental slice \(g\), the fixture-tested reporting functions compute

\[
Recall_g=\frac{TP_g}{TP_g+FN_g},\qquad
FPR_g=\frac{FP_g}{FP_g+TN_g},
\]

and the declared finite-slice disparity

\[
\Delta_M=\max_g M_g-\min_g M_g.
\]

Undefined denominators remain undefined. Counts accompany every slice. Planned
groups include site, season, rainfall regime, cloud/quality coverage, daylight,
glare, turbidity, connectivity and source availability. The report shows the
worst group as well as the average; it does not call these technical slices a
complete demographic fairness assessment. Model-card literature supports
disaggregated reporting, while group-robustness literature motivates inspecting
worst-group performance: [Mitchell et al. (2019)](https://doi.org/10.1145/3287560.3287596)
and [Sagawa et al. (2020)](https://openreview.net/forum?id=ryxGuJrFvS).

The locked model comparison is paired on the same cases: deterministic
rule/template baseline; learned detector without satellite context; the same
workflow with satellite context shown; and, only if justified, optional camera
vision. Average performance cannot compensate for an unsafe slice, excess
review burden or an untraceable weight-selection process.

### Student segmentation objective

For valid pixels \(V\), water probability \(p_i\), label \(y_i\in\{0,1\}\)
and smoothing constant \(\epsilon=10^{-6}\):

\[
L_{CE}=-\frac{1}{|V|}\sum_{i\in V}
\left[y_i\log p_i+(1-y_i)\log(1-p_i)\right],
\]

\[
L_{Dice}=1-\frac{2\sum_{i\in V}p_i y_i+\epsilon}
{\sum_{i\in V}p_i+\sum_{i\in V}y_i+\epsilon},
\qquad L=L_{CE}+L_{Dice}.
\]

The baseline uses equal weights. Boundary or signed-distance losses may be
added only through a one-change-at-a-time ablation on the same grouped data.
The optimizer is AdamW with decoder learning rate \(10^{-4}\), encoder learning
rate \(10^{-5}\), and weight decay \(10^{-2}\). The two learning rates reflect
randomly initialized task layers versus pretrained encoder weights; they are
proposed settings, not evidence of optimality.

Dice overlap is attributed to
[Dice (1945)](https://doi.org/10.2307/1932409); differentiable Dice-based
segmentation training is related to [V-Net](https://arxiv.org/abs/1606.04797).

This is supervised fine-tuning on reviewed masks, not classical logit
distillation. A future teacher–student KL objective would require explicit
implementation and ablation against this baseline; the related distillation
literature is [Hinton et al. (2015)](https://arxiv.org/abs/1503.02531).

### Vision selection metrics

\[
IoU_{water}=\frac{TP}{TP+FP+FN},
\qquad Dice=\frac{2TP}{2TP+FP+FN}.
\]

At a recorded three-pixel tolerance, boundary precision \(P_b\) and recall
\(R_b\) give

\[
F1_{boundary}=\frac{2P_bR_b}{P_b+R_b}.
\]

Boundary matching within a spatial tolerance follows the evaluation family of
[Martin et al. (2001)](https://doi.org/10.1109/ICCV.2001.937655) and
[Martin et al. (2004)](https://www.math.ucdavis.edu/~saito/data/image-segmentation/martin-fowlkes-malik.pdf).

The candidate is selected by grouped target-site Boundary F1 while reporting
water IoU, two-class mIoU, dry-scene false positives, missed-interface columns,
calibration and Mac resource measurements. Boundary F1 is a technical release
gate, not a climate-impact indicator.

## 7. Probability calibration and conformal review

For binary probability \(p_i\) and label \(y_i\), Brier score is

\[
BS=\frac{1}{n}\sum_{i=1}^{n}(p_i-y_i)^2.
\]

This score is attributed to
[Brier (1950)](https://doi.org/10.1175/1520-0493%281950%29078%3C0001%3AVOFEIT%3E2.0.CO%3B2).

For confidence bins \(B_b\), expected calibration error is

\[
ECE=\sum_b\frac{|B_b|}{n}
\left|\operatorname{accuracy}(B_b)-\operatorname{confidence}(B_b)\right|.
\]

Bin-based neural-network calibration reporting is related to
[Guo et al. (2017)](https://proceedings.mlr.press/v70/guo17a.html); HydroShield
must freeze and report its binning rule.

For split conformal prediction, nonconformity is

\[
s_i=1-p_i(y_i),\qquad
k=\left\lceil(n+1)(1-\alpha)\right\rceil,
\qquad \hat q=s_{(k)}.
\]

The prediction set is

\[
\mathcal C(x)=\{y:1-p(y\mid x)\le\hat q\}.
\]

The split-conformal basis is supported by
[Lei et al. (2018)](https://doi.org/10.1080/01621459.2017.1307116).

Use \(\alpha=0.05\) only after it is frozen in the calibration artifact.
Report empirical coverage, singleton rate, review rate and accepted error.
Adjacent frames are dependent; calibration and reporting therefore use
site/sequence/event groups rather than treating frames as exchangeable rows.

## 8. Product-impact equations

For independently adjudicated case \(i\), acknowledgement delay is

\[
\Delta t_i=t_{ack,i}-t_{onset,i}.
\]

Report median, p90, acknowledged and unacknowledged counts, and coverage. The
primary pilot comparison is

\[
R_{time}=100\times
\frac{\operatorname{median}(\Delta t_{baseline})-
      \operatorname{median}(\Delta t_{pilot})}
     {\operatorname{median}(\Delta t_{baseline})}.
\]

\(\Delta t\) and \(R_{time}\) are HydroShield-defined operational measures. The
[Kaplan–Meier paper](https://doi.org/10.1080/01621459.1958.10501452) is cited for
the limitation that incomplete time-to-event observations cannot simply be
dropped, not as the source of this formula. Reports therefore retain coverage
and unacknowledged counts; a common-window survival sensitivity analysis is
required when censoring is material.

Review burden counts case episodes, not frames:

\[
F_{review}=\frac{\#\text{ unique unnecessary review episodes}}
{\#\text{ pre-registered eligible station-days}}.
\]

This incidence rate and denominator are HydroShield-defined. The related
[CANARY study](https://doi.org/10.1039/D2VA00014H) supports balancing event
sensitivity and false alarms, not this exact metric.

An eligible station-day is a station/UTC-date with an expected monitoring
opportunity under the frozen protocol. Only documented planned outages may be
excluded. It is not inferred from the presence of an observation row. Reports
also include total reviews, reviews per eligible station-day and missed events.

Event recall is the safety guardrail on that burden outcome:

\[
Recall_{event}=\frac{TP}{TP+FN}.
\]

For thesis preregistration, the proposed business gate is
\(R_{time}\ge25\%\), with no worsening of p90 and with frozen minimum
acknowledgement coverage. The proposed technical gate is
\(Recall_{event}\ge0.90\) subject to
\(F_{review}\le0.10\) false review episodes per eligible station-day. These are
research-team starting values, not measured results or literature-derived
universal cutoffs. They must be approved or revised before the target holdout is
opened and then remain frozen.

[El-Yaniv and Wiener (2010)](https://jmlr.org/papers/v11/el-yaniv10a.html)
support the general risk-coverage trade-off, and the
[CANARY water-monitoring study](https://doi.org/10.1039/D2VA00014H) supports
balancing useful event detection against false alarms. Neither source validates
the HydroShield values. Grouped target evaluation follows the dependence-aware
rationale of
[Roberts et al. (2017)](https://doi.org/10.1111/ecog.02881). When enough
comparable pre/post time points exist,
[Bernal et al. (2017)](https://doi.org/10.1093/ije/dyw098) supports an
interrupted-time-series sensitivity analysis; such an analysis still requires
seasonality, autocorrelation and co-intervention checks and is not automatic
causal proof.

The gates become estimable only after authorized native records support an
independent reference-event registry, an independent eligible station-day
registry, dual-adjudicated onset/review labels, authenticated acknowledgements,
group-safe development and untouched holdout partitions, a frozen threshold and
release bundle, a comparable baseline, and read-only shadow-pilot records.
Until those artifacts exist, event recall and the two proposed pass decisions
are undefined rather than zero.

These measures support an adaptation and decision-support claim. Service hours,
litres protected, contamination prevented and health outcomes require a
traceable chain from alert to changed operator action and confirmatory records;
otherwise HydroShield reports no causal claim.

## 9. Security, availability, capacity, and feasibility equations

These equations are project-defined release contracts. They convert vague
claims such as “secure,” “available,” or “fits on a Mac” into evidence that can
fail. They do not prove security or field effectiveness.

For a preregistered service window,

\[
A_{service}=1-\frac{D_{unplanned}}{T_{scheduled}}.
\]

The report preserves planned maintenance, unknown-monitoring periods, incident
counts and durations. A healthy process alone does not count as available if an
authorized case cannot be evaluated.

Recovery exercises measure

\[
RTO=t_{restored}-t_{declared},\qquad
RPO=t_{failure}-t_{latest\ verified\ restorable\ state}.
\]

An intended backup frequency is not an observed RPO, and a configured timeout
is not an observed RTO.

For a bounded load test,

\[
\rho=\frac{\lambda}{c\mu},
\]

where \(\lambda\) is measured arrival rate, \(c\) is the worker count and
\(\mu\) is the measured per-worker service rate in the same scenario. The
simplified condition \(\rho<1\) is necessary for steady-state capacity, not a
latency or resilience guarantee. Report p50/p95/p99 latency, errors, queue
depth, timeouts, peak RSS, swap, station count, corpus size and concurrency.

The pilot promotion contract is conjunctive:

\[
G_{feasible}=G_{data}\,G_{security}\,G_{runtime}\,G_{operator}.
\]

Every term is Boolean and revision-bound. \(G_{security}=1\) requires accepted
confidentiality, integrity and availability evidence from the declared NIST CSF
current/target profile, including RAG corpus and recovery gates. A passing value
means only that this pilot's preregistered evidence was accepted.

These definitions follow the risk-governance structure of
[NIST CSF 2.0](https://doi.org/10.6028/NIST.CSWP.29) and the OT boundary in
[NIST SP 800-82 Rev. 3](https://doi.org/10.6028/NIST.SP.800-82r3). The specific
formulas and thresholds are HydroShield decisions and must be justified by the
target utility rather than attributed to NIST.

## 10. Current numerical evidence

The public Water Potability proxy has 3,276 rows and 39.01% positive labels.
Missingness is 14.99% for pH, 23.84% for sulfate and 4.95% for
trihalomethanes. Five-fold row-stratified histogram gradient boosting produced
average precision 0.5831, ROC-AUC 0.6629 and balanced accuracy 0.6074. These are
**exploratory** values. The table lacks station, timestamp, units, methods,
adjudication and a facility holdout, so none of these numbers can satisfy
\(G_{data}\), select a production model or unlock the server.

No target-camera masks, trained SegFormer weights, fitted conformal quantile,
ONNX candidate, signed release bundle, Mac benchmark or pilot outcome currently
exists. Those fields remain undefined rather than being filled with proposal
numbers.

A controlled bounded run has processed one real Sentinel-1 RTC clip and one
real Sentinel-2 L2A clip across 283,810 target-grid pixels. The Sentinel-2
quality mask retained 283,305 pixels and excluded 505; 48 GPM CMR records were
pinned, but Earthdata-authorized GPM pixels and precipitation accumulation were
not retrieved. No calibrated water threshold, event ground truth, satellite
ablation, target-site slice metric, model-weight comparison or bias result
currently exists. These counts prove bounded pipeline execution, not satellite
accuracy, contamination detection or operator value.

## 11. Equation-to-lifecycle map

| Lifecycle decision | Equation or evidence | Implementation | Pass condition |
| --- | --- | --- | --- |
| Accept source data | \(C_j,V_j,L,G_{math},G_{data}\) | `data_quality_rates`, `group_split_leakage`, `build_pretraining_equation_receipt`, manifest and readiness gates | Registered source thresholds pass, zero group leakage, untampered revision-bound receipt, all hard data terms true |
| Review station/season shift | \(PSI\) | `population_stability_index` | Diagnostic is reported by frozen slice; no threshold is invented after seeing test outcomes |
| Summarize satellite context | \(P,C_P,z_P,NDWI,MNDWI,Q_{valid},f_w,\Delta f_w,D_{S1,S2}\) | `ndwi`, `mndwi`, `precipitation_accumulation`, `water_fraction`, `robust_anomaly`, `change_from_baseline`, `cross_sensor_gap` | Source item, processing, AOI, grid, quality and grouping are frozen; insufficient coverage or disagreement routes to review |
| Trigger a telemetry case | \(z_t,b_{t,r},A_r\) | `telemetry.evaluate_rules` | Frozen rule persistence is satisfied inside approved scope |
| Select an operating threshold | constrained \(\tau^*\) | development replay and frozen rule artifact | Highest event recall inside written review budget |
| Select optional vision | \(L,IoU,F1_{boundary}\) | evaluation metrics and grouped manifest audit | Learning gate, grouped holdout, calibration and resource guardrails pass |
| Compare weights and bias slices | \(w_m^{equal},w_m^{F1},Recall_g,FPR_g,\Delta_M\) | `weighted_soft_vote`, `binary_slice_metrics`, `finite_metric_gap` | Weights use development data only; same holdout and full slice counts; no undefined rate is reported as perfect |
| Route uncertainty | \(BS,ECE,\mathcal C(x)\) | calibration and conformal metric functions | Calibration artifact is frozen; non-singletons route to review |
| Unlock analysis | \(G_{service}\) | readiness and signed release validation | Signed bundle and every referenced hash validate |
| Admit RAG | corpus/index manifest, scope/date/supersession gates and retrieval scorecard | governed ingestion plus retrieval/injection/action tests | Approved corpus, reproducible index, revocation and adversarial tests pass |
| Demonstrate local feasibility | \(A_{service},RTO,RPO,\rho,G_{feasible}\) | profile, benchmark, monitoring, fallback and recovery receipts | All preregistered gates pass on the named device and workload; no universal claim follows |
| Support impact claim | \(\Delta t,R_{time},F_{review}\) | acknowledgement summary/comparison and false-review functions | Preregistered baseline and shadow-pilot records with full denominators |

