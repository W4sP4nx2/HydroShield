# Literature review: mathematical contracts and foundation-assisted vision

Status: thesis source, 2026-11-27  
Claim level: literature-grounded design and implemented local contracts; no
target-site model or field-effect result

## 1. Review question and product alignment

HydroShield asks whether a traceable, read-only evidence workflow can reduce
anomaly-onset-to-operator-acknowledgement time while keeping unnecessary review
burden inside a utility-approved budget. The product does not identify a
contaminant, declare drinking-water safety, or control treatment equipment.
Camera vision is optional context; online measurements, SCADA evidence, approved
laboratory interpretation, policy, and accountable operators retain their own
roles.

The mathematical framework therefore has three distinct layers:

1. **Data validity:** completeness, contract validity and split leakage establish
   whether an experiment is interpretable.
2. **Monitoring and product outcomes:** distribution-shift diagnostics, operator
   acknowledgement time and false-review burden test whether the workflow
   remains usable.
3. **Optional vision research:** pretrained teacher features may help draft
   labels offline, while a compact supervised student is the only proposed
   deployed vision model.

These layers must not be collapsed. Passing a data-quality equation does not
prove model accuracy, and passing a model metric does not prove climate impact.

## 2. Six lifecycle contracts

### 2.1 Completeness and contract validity

For feature or source \(j\), let \(N_{expected,j}\) be defined independently by
the monitoring protocol, \(N_{observed,j}\) be the expected records actually
received, and \(N_{valid,j}\) be expected records that also pass source-specific
schema, unit, method, range, quality and maintenance rules:

\[
C_j=\frac{N_{observed,j}}{N_{expected,j}},\qquad
V_j=\frac{N_{valid,j}}{N_{expected,j}}.
\]

Both ratios lie in \([0,1]\) when observed and valid records are subsets of the
frozen expected registry. The reverse ratio
\(N_{expected}/N_{observed}\), shown in the supplied draft, is not completeness
and can exceed one. Pipino, Lee and Wang describe principles for usable
data-quality metrics; Batini et al. review data-quality dimensions and
methodologies; and Schelter et al. demonstrate declarative verification in data
pipelines. None prescribes HydroShield's station-day registry or pass values.
Those are project definitions requiring operator agreement [1–3].

### 2.2 Dependency-group leakage

Let \(S_g\) be the set of train, calibration and test partitions containing
dependency group \(g\):

\[
L=\sum_g I(|S_g|>1).
\]

HydroShield requires \(L=0\). A dependency group can include a facility and time
block for telemetry, or a site, camera, sequence, incident and near-duplicate
cluster for images. Kaufman et al. formalize target leakage, while Roberts et
al. show why validation must respect spatial, temporal and hierarchical
structure [4,5]. The exact count \(L\) is HydroShield's auditable gate, not an
equation claimed by either paper.

### 2.3 Distribution-shift diagnostic

For proportions \(p_b\) in bins frozen on a reference set and proportions
\(q_b\) in the comparison set:

\[
PSI=\sum_{b=1}^{B}(q_b-p_b)
\log\frac{q_b+\epsilon}{p_b+\epsilon}.
\]

This is used only as a diagnostic. Becker and Becker review PSI among dataset-
shift measures and show why monitoring statistics need contextual
interpretation [6]. HydroShield does **not** adopt the common 0.10 and 0.25
cutoffs as universal scientific thresholds. A shift starts a documented slice
review; it does not automatically reject data, prove failure, or authorize
recalibration on the test set.

### 2.4 Acknowledgement-time outcome

For independently adjudicated case \(i\):

\[
\Delta t_i=t_{ack,i}-t_{onset,i},
\]

and the proposed relative median change is

\[
R_{time}=100\times
\frac{\operatorname{median}(\Delta t_{baseline})-
      \operatorname{median}(\Delta t_{pilot})}
     {\operatorname{median}(\Delta t_{baseline})}.
\]

This relative value is defined only when the baseline median is positive. It is
a HydroShield-defined product outcome, not a literature formula.
Kaplan and Meier are relevant because unacknowledged cases are incomplete
time-to-event observations and cannot simply be removed [7]. The primary report
therefore retains p90, acknowledged and unacknowledged counts, total cases and
acknowledgement coverage. A common-window survival sensitivity analysis is
required when censoring is material.

### 2.5 False-review burden

\[
F_{review}=\frac{N_{false\ review\ episodes}}
{|D_{eligible\ station-days}|}.
\]

This is an incidence rate per eligible station-day, not a fraction of frames and
not necessarily bounded by one. Episodes, adjudication rules and the eligible
station-day registry must be frozen independently of received rows. The CANARY
water-event study supports balancing event sensitivity and false alarms, while
selective-classification work formalizes the trade-off between predictive risk
and accepted coverage [8,9]. Neither source defines HydroShield's denominator or
operator budget.

### 2.6 What the six contracts do and do not establish

| Contract | Thesis role | Current implementation | Does not establish |
| --- | --- | --- | --- |
| \(C_j,V_j\) | Intake interpretability | Tested functions returning counts and rates | Correct labels or model validity |
| \(L=0\) | Independence of evaluation groups | Tested group-overlap audit | Absence of all causal or target leakage |
| \(PSI\) | Reference-versus-comparison shift signal | Tested frozen-bin diagnostic | A universal failure threshold |
| \(R_{time}\) | Primary workflow outcome | Tested summary/comparison function | Causal benefit before a comparable pilot |
| \(F_{review}\) | Primary burden constraint | Tested episode/station-day function | Safety, event recall or operator acceptance alone |

The original claim that all six checks are deterministic \(O(N)\), use less than
1 MB, and execute in sub-milliseconds is not retained. Counts and leakage scans
can be linear with suitable data structures; PSI is \(O(N+B)\); exact median
calculation is implementation-dependent; and runtime and memory must be
benchmarked on named data and hardware.

## 3. Public satellite context: equations, provenance and ablation

ADR-005 changes satellite data from a deferred idea to a core explanatory
branch. The branch still cannot answer whether drinking water is contaminated.
NASA's GPM IMERG catalogue supplies gridded precipitation products; Copernicus
documents Sentinel-1 GRD radar observations and Sentinel-2 Level-2A
atmospherically corrected surface reflectance; OGC STAC supplies a standard
item/collection/asset metadata model. These are source and product authorities,
not evidence that HydroShield has processed a scene or improved a decision.

For rate (r_t) and duration (Delta t_t), HydroShield integrates

\[
P_{a:b}=\sum_t r_t\Delta t_t
\]

and reports the fraction of the expected grid that was valid. Missing periods
are not zero rain. The current anomaly score reuses the robust median/MAD scale
only when its denominator is identified. McFeeters' NDWI and Xu's MNDWI provide
the optical index basis:

\[
NDWI=\frac{G-NIR}{G+NIR},\qquad
MNDWI=\frac{G-SWIR}{G+SWIR}.
\]

HydroShield adds a quality-masked water fraction, baseline change and aligned
radar/optical gap. Those are project operationalizations. A published index does
not justify a universal threshold; each threshold, AOI, grid, resampling method,
quality rule and event window must be frozen on development evidence. The
implementation passes synthetic fixture tests, but the study has no named AOI,
pinned real item, quality/alignment audit, threshold, event ground truth or
operator result.

The paired research comparison shows the same cases with satellite context
hidden and shown. It first measures evidence completeness and routing agreement,
then the two product outcomes if a pilot becomes possible. Satellite-index
accuracy alone cannot answer the product question.

### 3.1 Quantitative, qualitative and open evidence

**Quantitative variables** are precipitation accumulation and coverage,
rainfall anomaly, quality-valid pixel fraction, water fraction/change,
radar/optical disagreement, missing-scene rate, latency, acknowledgement delay,
review burden and slice counts. **Qualitative evidence** includes operator
interpretation, whether the context changed routing, unresolved source conflicts,
scene-usability reasons and perceived confusion. The study records both; it does
not turn interview comments into accuracy numbers.

Open questions are the AOI and decision window, useful spatial/temporal
resolution, STAC/provider choice, optical cloud policy, Sentinel-1 processing,
alignment grid, threshold-development set, independent event reference,
acceptable coverage, operator display, and whether satellite context adds value
beyond gauges and existing forecasts. Until these are answered, real-scene
metrics remain undefined.

## 4. Foundation-assisted vision: terminology and equations

HydroShield is **not** a new foundation model. The optional research design may
reuse DINOv2 and SigLIP as frozen pretrained representation teachers, ConvNeXt-
Tiny as a pretrained convolutional comparator, and SAM 2 as a prompted mask-
drafting tool [10–13]. SegFormer-B0 is the compact segmentation student proposed
for edge export [14]. Calling all of these components one HydroShield foundation
model would obscure their different training objectives and evidence roles.

### 4.1 Implemented prototype baseline

For frozen encoder \(f_m\), HydroShield normalizes its embedding:

\[
h_m(x)=\frac{f_m(x)}{\max(\lVert f_m(x)\rVert_2,\epsilon)}.
\]

For support examples \(S_y\) in class \(y\), the implemented single class
prototype is

\[
c_{m,y}=\operatorname{normalize}\left(
\frac{1}{|S_y|}\sum_{i\in S_y}h_m(x_i)\right),
\qquad s_{m,y}(x)=h_m(x)^\top c_{m,y}.
\]

This is related to prototype-based few-shot classification [15]. The current
repository supports one normalized class mean for its available pretrained
backbones, including ConvNeXt-Tiny. DINOv2, SigLIP and five spherical prototypes
per class are still proposed, so the thesis cannot report them as implemented.

### 4.2 Validation calibration and teacher fusion

For encoder \(m\), the implemented temperature-scaled probability is

\[
p_m(y\mid x;T_m)=
\frac{\exp(s_{m,y}(x)/T_m)}
{\sum_{y'}\exp(s_{m,y'}(x)/T_m)},
\]

where \(T_m>0\) is selected on validation data by negative log-likelihood. The
implemented soft vote is

\[
\bar p(y\mid x)=\sum_{m=1}^{M}w_m p_m(y\mid x;T_m),
\qquad w_m\ge0,\quad\sum_mw_m=1.
\]

Temperature scaling is supported by the calibration study of Guo et al. [16].
The fusion weights, vote count, confidence and margin thresholds are
HydroShield configuration choices and must be frozen on development data. Their
presence in code does not make them validated for river imagery.

The current selective decision can be expressed as

\[
a(x)=I\bigl(v(x)\ge v_{min}\ \land\
\max_y\bar p(y\mid x)\ge\gamma\ \land\
\operatorname{margin}(x)\ge\delta\bigr).
\]

If \(a(x)=0\), the sample is routed to review. Risk-coverage literature explains
the general trade-off [9]; it does not validate \(v_{min},\gamma,
\delta\) for HydroShield.

This selective rule is not a substitute for student-specific conformal
calibration. For a held-out calibration score \(s_i=1-p_i(y_i)\), HydroShield
may construct

\[
\mathcal C(x)=\{y:1-p(y\mid x)\le\hat q_{1-\alpha}\}.
\]

Split-conformal literature supports finite-sample marginal coverage under its
assumptions [18]. It does not make adjacent frames exchangeable, guarantee a
correct contour, or justify choosing \(\alpha=0.05\) without an operator risk
decision.

### 4.3 Draft masks are not ground truth

SAM 2 may receive reviewed prompts to produce a draft mask
\(\tilde y=SAM2(x,prompt)\) [13]. That mask becomes a training label only after
the project records human review, correction, reviewer identity, source model
and version. Accepted and rejected drafts must both be sampled for audit. No
teacher confidence, prototype score or singleton prediction set proves a
pixel-accurate shoreline.

### 4.4 Compact student objective and the distillation boundary

For a future reviewed binary mask \(y_i\), water probability \(p_i\), and valid
pixels \(V\), the fixture-tested training code defines the student objective
below. No private target training data or completed target run exists:

\[
L_{student}=L_{CE}+L_{Dice},
\]

\[
L_{CE}=-\frac{1}{|V|}\sum_{i\in V}
[y_i\log p_i+(1-y_i)\log(1-p_i)],
\]

\[
L_{Dice}=1-\frac{2\sum_{i\in V}p_iy_i+\epsilon}
{\sum_{i\in V}p_i+\sum_{i\in V}y_i+\epsilon}.
\]

The overlap coefficient originates with Dice, and differentiable Dice-based
segmentation objectives are used by V-Net [19,20].

This is supervised fine-tuning on reviewed masks. It should not be called
classical knowledge distillation because the repository does not currently
optimize a teacher–student KL loss. If later introduced, a candidate loss such
as

\[
L_{KD}=(1-\lambda)L_{student}+
\lambda T^2 KL(p_{teacher}^{(T)}\,\|\,p_{student}^{(T)})
\]

must be marked **proposed**, implemented explicitly, and compared with the
reviewed-mask baseline. Hinton, Vinyals and Dean provide the related
distillation basis [17]; their paper does not establish that this loss will help
HydroShield.

### 4.5 Vision hypothesis, weights, bias and release test

The foundation-assisted hypothesis is not “larger teachers are more accurate.”
It is:

> Under a fixed human-review budget, do frozen pretrained teachers reduce the
> number of manually drafted masks needed to reach better held-out target-site
> Boundary F1 than a simpler supervised warm-start, without increasing dry-scene
> false positives or edge resource use?

The ablation must compare:

1. supervised SegFormer-B0 from reviewed masks;
2. each teacher separately;
3. the prototype ensemble;
4. SAM-2-assisted reviewed labels; and
5. any explicitly implemented distillation variant.

Selection uses grouped target-site Boundary F1, following distance-tolerant
boundary-evaluation work [21,22], and reports water IoU, mIoU,
hard-negative errors, calibration, empirical conformal coverage, review rate,
ONNX parity, p50/p95 latency and peak RSS. No candidate reaches the Mac service
until data, model and service readiness gates all pass.

“Model weight” has three meanings here: learned neural parameters, loss
coefficients, and ensemble coefficients. The current ensemble implements equal
weights and validation-F1-proportional weights. Only the last is an explicit
comparison heuristic, and it is frozen on development data. The same grouped
holdout must compare the best single model, equal vote and weighted vote;
otherwise weighting becomes an unreported tuning path. Correlated model errors
can make F1-proportional weights look more informative than they are.

Bias reporting is environmental and operational: per site, season, rainfall,
cloud/quality, daylight, glare, turbidity, connectivity and source-availability
slice, report counts, recall, false-positive rate, error rate, the worst group
and maximum-minus-minimum gap. Undefined denominators stay undefined. This
follows the disaggregated reporting intent of
[Model Cards](https://doi.org/10.1145/3287560.3287596) and the motivation for
worst-group analysis in [Sagawa et al.](https://openreview.net/forum?id=ryxGuJrFvS),
but it is not a complete demographic fairness assessment. No target slice or
bias result exists today.

## 5. Security, RAG, availability, and feasibility literature

The foundation-assisted vision path cannot be assessed independently of the
system that stores utility evidence and policy, admits artifacts, retrieves
procedures and routes cases. HydroShield therefore uses confidentiality,
integrity and availability as design lenses and NIST CSF 2.0 as a
non-prescriptive governance structure across GOVERN, IDENTIFY, PROTECT, DETECT,
RESPOND and RECOVER [23]. The current/target profile is a risk statement, not a
certification or security score. NIST SP 800-82 Rev. 3 adds the operational-
technology constraint that security measures must respect performance,
reliability and safety requirements [24]. For HydroShield, this means remaining
outside the SCADA command path and ensuring its failure cannot prevent the
approved utility procedure.

The related CIA review by Abdul et al. is useful as secondary conceptual
literature [25]. It is not a control catalogue or assurance method. Likewise,
EPA water-sector cybersecurity material supplies asset-inventory and risk-
mitigation context [26], but it is United States guidance rather than Brazilian
legal authority. The Brazil Water Resilience Tracker synthesis supports the
problem context—continuous monitoring, early warning, scientific evidence and
integrated governance amid fragmented capacity—but does not validate
HydroShield or establish cybersecurity obligations [27].

These sources motivate four project-defined equations. For a preregistered
service window,

\[
A_{service}=1-\frac{D_{unplanned}}{T_{scheduled}}.
\]

Recovery exercises measure

\[
RTO=t_{restored}-t_{declared},\qquad
RPO=t_{failure}-t_{latest\ verified\ restorable\ state}.
\]

For a bounded load scenario,

\[
\rho=\frac{\lambda}{c\mu},
\]

where arrivals, workers and service rate are measured in the same scenario.
The diagnostic \(\rho<1\) is not sufficient evidence of acceptable latency,
recovery or reliability. HydroShield therefore also reports errors, queue depth,
p50/p95/p99 latency, peak resident memory and swap. Finally, pilot promotion is
conjunctive:

\[
G_{feasible}=G_{data}G_{security}G_{runtime}G_{operator}.
\]

All four formulas are HydroShield operationalizations, not formulas prescribed
by NIST. Each input must be bound to a named device, workload, period, revision
and exercise receipt. Passing the gate means only that the declared pilot
evidence was accepted.

RAG adds an integrity lifecycle that ordinary model evaluation does not cover.
An approved policy requires source and approver identity, scope, effective and
superseded dates, content hash and parser revision. The index requires a
reproducible build digest and revocation test. Evaluation requires independently
adjudicated scope filtering, citation precision and recall, unsupported-claim
rate, approved-action violations, prompt-injection behavior, refusal and outage
fallback. LLM fluency and the existence of a vector match are not evidence that
the retrieved procedure is authorized or current.

## 6. Synthesis for the thesis literature review

Prior work supports the components of HydroShield, but not the completed product
claim. Data-quality literature motivates explicit completeness and validity
measurement [1–3]. Leakage and structured-validation research motivates site,
time and sequence grouping [4,5]. Shift-monitoring literature supports PSI as a
diagnostic rather than a universal decision rule [6]. Time-to-event and
selective-classification literature exposes the bias from dropping unresolved
cases and the cost of excessive abstention [7–9]. Vision literature supplies
general-purpose representation, promptable segmentation and efficient semantic-
segmentation components [10–17].

Security and OT literature then prevent those mathematical/model contracts from
being mistaken for a deployable system: the evidence lifecycle must also govern
access, corpus provenance, detection, response, recovery and bounded local
capacity [23–26]. Brazil resilience literature supports the climate-water need
for traceable monitoring and coordinated evidence, not a performance claim
[27].

HydroShield's contribution is the controlled composition of those ideas around
a utility workflow: independently defined denominators, zero cross-group
leakage, explicit uncertainty routing, verified mask provenance, a compact edge
student, and human-owned public-health decisions. The contribution remains an
architecture and evaluation protocol until target-utility data and shadow-pilot
evidence exist.

### Applying our reference-paper structure

Our earlier Lecture Companion [literature and technology review](https://github.com/W4sP4nx2/FTL_Myanmar_Gr3/blob/main/FTL_MMR_LiteratureReview_DataAndTechnologyReview_Group3.pdf) organizes the problem, thematic literature, data description and technology choices. We use that sequence for HydroShield while grounding each claim in water-sector sources and describing our own data limits. The separate [model-refinement example](https://github.com/W4sP4nx2/FTL_Myanmar_Gr3/blob/main/FTL_MMR_Model%20Refinement_Template_Group3.pdf) presents component evaluation, tuning, cross-validation, class-level findings and test submission. We retain those reporting questions, but our evaluation must use authorized utility records, frozen facility/event/time groups, a held-out target test and an operator workload denominator.

These papers study Burmese-language education, not water safety or Brazilian
utility operations. Their reported metrics and readiness claims do not apply to
HydroShield. In particular, an example based on one unseen lecture cannot by
itself establish generalization, and a low score alone cannot isolate the cause
of a feature representation's limitations. Our source register records the
reviewed versions and page-level use boundaries.

## 7. Critical limitations and immediate evidence gaps

- The current public tabular data cannot train or validate the vision model.
- No target-camera frames, reviewed masks, DINOv2/SigLIP extraction, SAM-2 mask
  audit, trained SegFormer artifact or target-site holdout result exists.
- The implemented prototype code has one class mean, not five spherical
  prototypes per regime.
- Fixed PSI cutoffs, \(\alpha=0.05\) conformal miscoverage, confidence thresholds, Boundary F1
  0.82, 450 MB RSS and 120 ms p95 are proposals until preregistered or measured.
- Conformal marginal coverage depends on the calibration/deployment assumptions;
  adjacent frames and new sites threaten exchangeability.
- Faster acknowledgement and lower review burden are intermediate workflow
  outcomes. They do not establish protected litres, avoided illness,
  contamination prevention or service continuity without a traceable action and
  outcome chain.
- No approved SOP corpus, retrieval ground truth, authenticated ingestion,
  index-lineage/revocation receipt, prompt-injection result or cross-tenant test
  exists; the RAG path is not pilot-ready.
- The current optional static-token access, single-device service, non-durable
  security audit and untested backup/restore path do not satisfy the target CIA
  profile. Availability, RTO, RPO, load capacity and the full 8 GB Mac memory
  envelope remain unmeasured.
- Satellite context is core to the ablation. One controlled AOI receipt now
  processes real Sentinel-1/2 pixels and pins 48 GPM metadata records. GPM
  pixels, independent scene/alignment review, calibrated thresholds, event
  ground truth and an operator comparison remain missing. It cannot label
  drinking-water contamination.
- No target model-weight comparison or site/season/weather bias result exists;
  only the weighting and slice-metric code paths are fixture-tested.

## References

1. Pipino, L. L., Lee, Y. W., & Wang, R. Y. (2002). [Data quality assessment](https://doi.org/10.1145/505248.506010). *Communications of the ACM, 45*(4), 211–218.
2. Batini, C., Cappiello, C., Francalanci, C., & Maurino, A. (2009). [Methodologies for Data Quality Assessment and Improvement](https://doi.org/10.1145/1541880.1541883). *ACM Computing Surveys, 41*(3).
3. Schelter, S. et al. (2018). [Automating Large-Scale Data Quality Verification](https://doi.org/10.14778/3229863.3229867). *PVLDB, 11*(12), 1781–1794.
4. Kaufman, S., Rosset, S., Perlich, C., & Stitelman, O. (2012). [Leakage in data mining](https://doi.org/10.1145/2382577.2382579). *ACM TKDD, 6*(4).
5. Roberts, D. R. et al. (2017). [Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure](https://doi.org/10.1111/ecog.02881). *Ecography, 40*(8), 913–929.
6. Becker, M., & Becker, M. (2021). [Dataset shift assessment measures in monitoring predictive models](https://doi.org/10.1016/j.procs.2021.09.112). *Procedia Computer Science, 192*, 3391–3402.
7. Kaplan, E. L., & Meier, P. (1958). [Nonparametric Estimation from Incomplete Observations](https://doi.org/10.1080/01621459.1958.10501452). *JASA, 53*(282), 457–481.
8. [Near real-time event detection for watershed monitoring with CANARY](https://doi.org/10.1039/D2VA00014H) (2022). *Environmental Science: Advances*.
9. El-Yaniv, R., & Wiener, Y. (2010). [On the Foundations of Noise-Free Selective Classification](https://jmlr.org/papers/v11/el-yaniv10a.html). *JMLR, 11*, 1605–1641.
10. Oquab, M. et al. (2023). [DINOv2: Learning Robust Visual Features without Supervision](https://arxiv.org/abs/2304.07193).
11. Zhai, X. et al. (2023). [Sigmoid Loss for Language Image Pre-Training](https://openaccess.thecvf.com/content/ICCV2023/html/Zhai_Sigmoid_Loss_for_Language_Image_Pre-Training_ICCV_2023_paper.html). *ICCV 2023*.
12. Liu, Z. et al. (2022). [A ConvNet for the 2020s](https://openaccess.thecvf.com/content/CVPR2022/html/Liu_A_ConvNet_for_the_2020s_CVPR_2022_paper.html). *CVPR 2022*.
13. Ravi, N. et al. (2024). [SAM 2: Segment Anything in Images and Videos](https://arxiv.org/abs/2408.00714).
14. Xie, E. et al. (2021). [SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers](https://arxiv.org/abs/2105.15203).
15. Snell, J., Swersky, K., & Zemel, R. (2017). [Prototypical Networks for Few-shot Learning](https://proceedings.neurips.cc/paper_files/paper/2017/hash/cb8da6767461f2812ae4290eac7cbc42-Abstract.html). *NeurIPS 30*.
16. Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. (2017). [On Calibration of Modern Neural Networks](https://proceedings.mlr.press/v70/guo17a.html). *ICML 2017*.
17. Hinton, G., Vinyals, O., & Dean, J. (2015). [Distilling the Knowledge in a Neural Network](https://arxiv.org/abs/1503.02531).
18. Lei, J., G'Sell, M., Rinaldo, A., Tibshirani, R. J., & Wasserman, L. (2018). [Distribution-Free Predictive Inference for Regression](https://doi.org/10.1080/01621459.2017.1307116). *JASA, 113*(523), 1094–1111.
19. Dice, L. R. (1945). [Measures of the Amount of Ecologic Association Between Species](https://doi.org/10.2307/1932409). *Ecology, 26*(3), 297–302.
20. Milletari, F., Navab, N., & Ahmadi, S.-A. (2016). [V-Net: Fully Convolutional Neural Networks for Volumetric Medical Image Segmentation](https://arxiv.org/abs/1606.04797).
21. Martin, D., Fowlkes, C., Tal, D., & Malik, J. (2001). [A Database of Human Segmented Natural Images and its Application to Evaluating Segmentation Algorithms and Measuring Ecological Statistics](https://doi.org/10.1109/ICCV.2001.937655). *ICCV 2001*.
22. Martin, D. R., Fowlkes, C. C., & Malik, J. (2004). [Learning to Detect Natural Image Boundaries Using Local Brightness, Color, and Texture Cues](https://www.math.ucdavis.edu/~saito/data/image-segmentation/martin-fowlkes-malik.pdf). *IEEE TPAMI, 26*(5), 530–549.
23. National Institute of Standards and Technology. (2024). [The NIST Cybersecurity Framework (CSF) 2.0](https://doi.org/10.6028/NIST.CSWP.29).
24. National Institute of Standards and Technology. (2023). [Guide to Operational Technology (OT) Security, SP 800-82 Rev. 3](https://doi.org/10.6028/NIST.SP.800-82r3).
25. Abdul, A. et al. (2023). [Confidentiality, Integrity and Availability in Network Systems: A Review of Related Literature](https://doi.org/10.5281/zenodo.10464076). Secondary conceptual review.
26. U.S. Environmental Protection Agency. [Cybersecurity Assessments for the Water Sector](https://www.epa.gov/cyberwater/cybersecurity-assessments). US sector guidance; not Brazilian legal authority.
27. Water Resilience Tracker. (2025). [Síntese do Relatório Nacional Brasil](https://static1.squarespace.com/static/685c9977ddd8f91ecc2313da/t/68dad68966632312640650b8/1759172233361/Brazil%2BReport%2B-%2BSynthesis%2Btranslated.pdf). Climate-water governance context only.
28. NASA GES DISC. [GPM IMERG V07 collection catalogue](https://cmr.earthdata.nasa.gov/search/site/collections/directory/GES_DISC/gov.nasa.eosdis).
29. Copernicus Data Space. [Sentinel-1 GRD documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html).
30. Copernicus Data Space. [Sentinel-2 Level-2A surface-reflectance documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html).
31. Open Geospatial Consortium. [SpatioTemporal Asset Catalog 1.1](https://www.ogc.org/standards/stac/).
32. McFeeters, S. K. (1996). [The use of the Normalized Difference Water Index in the delineation of open water features](https://doi.org/10.1080/01431169608948714). *International Journal of Remote Sensing, 17*(7), 1425–1432.
33. Xu, H. (2006). [Modification of normalised difference water index to enhance open water features](https://doi.org/10.1080/01431160600589179). *International Journal of Remote Sensing, 27*(14), 3025–3033.
34. Mitchell, M. et al. (2019). [Model Cards for Model Reporting](https://doi.org/10.1145/3287560.3287596). *FAT* 2019*, 220–229.
35. Sagawa, S. et al. (2020). [Distributionally Robust Neural Networks for Group Shifts](https://openreview.net/forum?id=ryxGuJrFvS). *ICLR 2020*.

Equation-level attribution and claim boundaries are maintained in
[`MATH_EQUATION_SOURCES.md`](MATH_EQUATION_SOURCES.md). Implementation mappings
are maintained in [`../product_thesis_eq.md`](../product_thesis_eq.md).
