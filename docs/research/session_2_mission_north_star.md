# HydroShield: Mission, North Star, and Climate-Resilience Thesis

Researcher: **LWIN NAING KYAW**

> Session 2 research paper. This revision aligns the product claim, climate
> impact, evidence hierarchy, and current development phase.

## Abstract

Floods and droughts can alter source-water and plant conditions faster than a
public-water utility team can reconcile online sensors, SCADA, laboratory reports,
climate context, camera feeds, and operating procedures. HydroShield is a
local-first, read-only decision-support system intended to shorten that review
cycle. We first target Santa Catarina municipal or state public-water utilities,
with later Brazil-wide replication. A frozen detector converts validated sensor
or SCADA evidence into an anomaly trigger; a laboratory result triggers only
with an approved abnormal interpretation. Camera evidence is optional. Public
satellite climate context is a core ablation but may be unavailable for a case
and never becomes a water-quality trigger. It does not identify contamination, determine compliance, diagnose
health effects, or control equipment. The business indicator is median
anomaly-onset-to-acknowledgement reduction, reported with p90 and
acknowledgement coverage. The technical indicator is event recall subject to a
false-review budget per eligible station-day. The proposed gates are at least
25% median reduction, event recall at least 0.90, and no more than 0.10 false
reviews per eligible station-day; they are targets, not current results or
universal cutoffs. Waterline Boundary F1 is an optional vision-module release
gate rather than the climate outcome. This paper defines the mission, theory of
change, system boundary, measurement logic, evidence hierarchy, and research
gaps. The current repository is **implemented and fixture-tested** for declared
local contract, metric and API behavior. That is the lowest evidence level in
this thesis, not proof that target data are suitable, a trained model works, or
field impact exists.

## 1. Climate problem

Our current Water Potability dataset is an exploratory proxy, not evidence of
utility performance. We need authorized, time-aligned target records and
operator outcomes before we can test our mission in practice. The local dataset
audit and source decisions are documented in our project evidence register [7].

Water utilities operate coupled environmental, physical, and institutional
systems. Extreme precipitation can change river stage, turbidity, debris load,
and asset access. Drought can alter source-water composition and reduce
operational margins. Evidence arrives on different clocks: an online signal may
change in seconds, a historian record may lag, and an approved laboratory result
may arrive hours or days later. Procedures also vary by jurisdiction, site, and
revision.

EPA's Water Quality Surveillance and Response framework describes surveillance
as a system of components linked to response procedures, rather than a single
model or sensor [1]. EPA online-monitoring resources treat continuous signals as
an early-detection capability [2]. EPA analytical-method and drinking-water
regulation resources establish a separate evidentiary role for approved methods
and contaminant-specific standards [3, 4]. This hierarchy matters: speed is
valuable, but an early signal is not a confirmed contaminant.

### 1.1 Problem definition and resilience-planning basis

We position HydroShield in **climate adaptation**: our intended contribution is
to support a Brazilian public-water utility in preparing for and reviewing
water-related disruptions. We will establish local conditions through a
separately authorized utility study.

Our research problem has four linked components: (1) flood or drought may
change source-water conditions; (2) authorized observations, laboratory
records, incident records and procedures can be fragmented across systems;
(3) mismatched scope, units, timing or quality can delay or misdirect review;
and (4) unsupported alerts can increase operator workload. The magnitude of
these problems at a named Santa Catarina utility remains to be measured. We
propose a read-only, traceable evidence workflow and a human-reviewed resilience
planning record; we do not claim an operational deployment or measured impact.

CISA's Infrastructure Resilience Planning Framework (IRPF) organizes planning
around stakeholder coordination, infrastructure identification, risk
assessment, actions and evaluation [26]. Its water-sector case study describes
utility interviews and dependency analysis as inputs to regional planning [28].
We adapt these ideas to the Brazilian setting: identify utility stakeholders
and agreed scope; document authorized assets and dependencies; assess known
hazards and evidence gaps; record human-selected options; and review decisions
against agreed measures. This is a proposed research adaptation, not a CISA service or Brazilian legal
authority. CISA’s MASA is a separate owner-partnered assessment [27]; we do not
claim to have completed one.
Energy, communications and transport may be documented as dependencies only
when the utility supplies evidence. HydroShield does not operate pumps.

## 2. Mission and north star

**Mission.** We help Santa Catarina public-water utilities review credible climate-related water
changes earlier by assembling traceable, same-scope evidence and the effective
local procedure in a read-only workflow.

**North star.** Detect and route possible water-quality incidents; never declare
contamination, compliance, causation, or health effects. Approved laboratory
methods and accountable humans confirm hazards and decide action.

The proposed first-customer segment is a municipal or state public-water utility
operations team in Santa Catarina responsible for named
stations, alarms, sampling, and standard operating procedures. Healthcare
facilities may benefit later from faster escalation, but HydroShield is not a
medical device and hospitals are not the first system owner.

### 2.1 Relevance to the Sustainable Development Goals

We align our intended drinking-water workflow with SDG 6. Target 6.1
addresses safe and affordable drinking water, target 6.3 addresses water
quality, and target 6.5 addresses integrated water-resource management [29].
We propose to support utility monitoring by assembling validated observations,
relevant procedures and climate context so that an operator can review a
possible incident. This is a contribution pathway, not proof of safer water,
improved access, pollution reduction or an achieved SDG indicator.

We also align with SDG 13.1 on resilience to climate hazards [30]. GPM rainfall
and Sentinel surface-water observations can provide contextual evidence for
flood and drought planning when their spatial, temporal and quality limits are
understood [31–34]. We will test whether showing this context helps operators
interpret and route the same cases; we have not yet established that benefit.
Satellite and camera images cannot identify contamination. Laboratory methods
and authorized people retain confirmation and operational decisions [1–4].

### 2.2 Role of technology in the thesis narrative

Technology is the evidence-to-decision bridge in this thesis, not the climate
outcome and not the decision authority. The story begins with climate stress
and fragmented utility evidence. IoT and OT observations make changing
conditions visible; IT validates, time-aligns and preserves provenance; remote
sensing adds climate context; narrowly evaluated AI prioritizes possible cases;
and secure retrieval presents the effective procedure. An accountable operator
then acknowledges, investigates or escalates. The thesis tests the final link
with acknowledgement time and bounded review burden. It does not infer climate
resilience from the presence of technology alone.

Cai's 2025 literature-review essay describes technology as an enabler of both
climate mitigation and adaptation while emphasizing cost, policy, equity and
social constraints [41]. We use that high-level framing only. The paper lacks
the quantitative target-utility evaluation needed for a HydroShield claim. CISA
dependency guidance adds a systems lesson: water services depend on energy,
communications, transportation, cyber/IT services, critical products and people
[26,42,43]. Those are planning questions to validate with a utility, not facts
we assume about a Santa Catarina site.

| Term | Controlled thesis meaning | HydroShield role and boundary |
| --- | --- | --- |
| Information technology (IT) | Applications, APIs, databases, identity, networking, audit and document services | Validates and assembles evidence; it stays outside the plant command path. |
| Internet of Things (IoT) | Networked field sensors and gateways that produce timestamped telemetry | Supplies early signals with unit, calibration, quality and clock metadata; connectivity does not make a value ground truth. |
| Operational technology (OT) | Systems that monitor or control physical processes, including SCADA, PLCs and historians | HydroShield accepts approved read-only exports or references; it sends no control command and its loss must not stop plant operation. |
| AI and machine learning (AI/ML) | Frozen detection, segmentation, ranking or formatting components evaluated for one declared task | Prioritizes evidence or drafts context; it cannot confirm contamination, invent missing evidence or authorize action. |
| Remote sensing | GPM and Sentinel observations of rainfall and surface-water context | Adds provenance-linked climate context; it is not a drinking-water or contaminant label. |
| Cybersecurity and resilience | Protection of confidentiality, integrity and availability plus tested fallback and recovery | A cross-cutting release condition for IT, IoT, OT boundaries and dependencies; it is not a model score or certification claim. |

## 3. Research question and contribution

The primary research question is:

**For a named Santa Catarina public-water utility in shadow mode, does a local, source-contract-
validated evidence workflow reduce anomaly-onset-to-acknowledgement time versus
a recorded seasonal baseline while keeping false reviews inside the operator's
pre-agreed station-day budget and preserving complete traceability?**

The nested satellite question is: **does showing provenance-linked GPM rainfall
and Sentinel surface-water context improve evidence completeness or operator
routing versus the same cases with that context hidden?** It does not replace
the primary outcomes and cannot be answered by a water-index score alone.

The proposed contribution is an evidence-preserving systems architecture for
resource-constrained climate adaptation. It combines independent source
contracts, explicit case types, deterministic scope and policy gates, compact
edge inference where justified, and human-owned decisions. It is not a universal
multimodal foundation model and does not require a language model to detect an
incident.

### 3.1 Literature-grounded mathematical framework

The thesis uses six lightweight contracts, but they serve different inferential
roles. Completeness `C(j) = N(observed,j) / N(expected,j)` and contract validity
`V(j) = N(valid,j) / N(expected,j)` operationalize data-quality measurement and
declarative pipeline checks [11,12]. The leakage equation counts groups that
appear in more than one split, `L = sum over g of I(|S(g)| > 1)`, and must equal
zero; its rationale comes from leakage and
structured environmental validation research [13,14]. Population Stability
Index is retained only as a frozen-bin shift diagnostic [15]. HydroShield does
not adopt generic 0.10/0.25 cutoffs as scientific release thresholds.

The remaining equations are project-defined product outcomes. Relative median
acknowledgement-time reduction compares a preregistered baseline with shadow
operation, while false review episodes per eligible station-day constrains
operator burden. Unacknowledged cases remain visible because incomplete time-
to-event observations cannot be discarded without bias [16]. Selective-
classification literature motivates reporting accepted coverage together with
risk and review burden [17], but it does not define HydroShield's denominator or
prove workflow benefit. The complete derivation and attribution boundary are in
the [equation literature review](LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md).

### 3.2 Foundation-assisted vision literature and boundary

HydroShield is not itself a foundation model. The optional vision study proposes
DINOv2 and SigLIP as frozen representation teachers, ConvNeXt-Tiny as a
pretrained convolutional comparator, and SAM 2 as a prompted mask-drafting tool
[18–21]. Fixture tests exercise normalized class-mean prototypes, temperature
fitting and soft voting for supported backbones; prototype
classification and neural-network calibration provide the related method basis
[23,24]. DINOv2, SigLIP, five spherical prototypes and SAM-2 drafting have not
been executed in this repository.

Only reviewed masks may train the proposed SegFormer-B0 student [22]. The
configured and unit-tested objective is cross-entropy plus soft Dice; no target
training result exists. This is supervised
fine-tuning, not classical logit distillation. Knowledge-distillation literature
supports a future teacher–student KL-loss ablation [25], but no such loss or
result is currently claimed. The research test is whether teacher assistance
reduces human mask-drafting effort or improves grouped target-site Boundary F1
over a simpler supervised baseline under the same review budget. Published
teacher benchmarks cannot answer that HydroShield-specific question.

### 3.3 Core satellite equations, questions, and evidence boundary

The accepted architecture now treats public GPM IMERG, Sentinel-1 RTC derived
from GRD and Sentinel-2 Level-2A as core climate context, with OGC STAC-style
item and asset provenance [31–34]. For precipitation rate (r_t) and duration
(Delta t_t), accumulation is `P = sum(r_t * delta_t)`. Every accumulation
reports its valid fraction; missing intervals are not zero rain. A robust
rainfall anomaly divides the departure from the baseline median by `1.4826 * MAD`
only when the scale is identified.

The optical water indices are
`NDWI = (Green - NIR) / (Green + NIR)` and
`MNDWI = (Green - SWIR) / (Green + SWIR)`, following McFeeters and Xu
[35,36]. For a development-frozen threshold, HydroShield reports water pixels
divided by quality-valid pixels, change from the baseline median, and the
absolute gap between aligned radar and optical water fractions. No cited source
provides a universal threshold or a HydroShield result.

![Figure 1. Core public satellite sources flow through explicit equations and provenance into a paired context-hidden versus context-shown ablation, with a climate-context-only claim ceiling.](figures/satellite_context_contract.png)

**Figure 1 long description.** Three public inputs are shown: GPM rainfall,
Sentinel-1 radar and Sentinel-2 surface reflectance. They feed accumulation,
coverage, robust anomaly, water-fraction, NDWI and MNDWI calculations. One
traceable context record retains source item and asset, AOI, UTC window,
processing revision, CRS, resolution, quality, valid fraction and dependency
group. Radar/optical disagreement routes to review. The same cases are then
compared with context hidden and shown. The final box limits every conclusion to
climate context, never contamination confirmation. A footer records that a
bounded public Sentinel-1/2 clip and cleaning receipt exist, while GPM has
metadata only; calibrated thresholds, event ground truth and operator results
remain missing.

**Quantitative data** will include precipitation accumulation/coverage, rainfall
anomaly, valid-pixel fraction, surface-water fraction/change, radar/optical gap,
missing-scene rate, processing latency, acknowledgement delay and review burden.
**Qualitative data** will record operator interpretation, whether context changed
routing, scene-usability reasons, conflicts and unsafe confusion. Open questions
are the operational AOI and decision window, cloud and SAR processing,
threshold development set, event reference, acceptable coverage, display and
value beyond gauges or forecasts. A small research AOI is not a utility site.

Model comparison is paired on the same groups: deterministic baseline, learned
detector without satellite context, the same workflow with satellite context,
and optional vision only if justified. Equal ensemble weights are compared with
development-F1-proportional weights; all weights freeze before the test.
Environmental bias is reported by site, season, rain, cloud/quality, daylight,
glare, turbidity, connectivity and source availability using counts, recall,
false-positive rate, worst-group value and maximum-minus-minimum gap [37,38].
No target model weights, satellite ablation, or bias result exists today.

## 4. Theory of change

| Link | Mechanism | Observable evidence | Failure interpretation |
| --- | --- | --- | --- |
| Climate stress to changing conditions | Flood/drought context and utility measurements show a credible change | Revisioned timestamps, units, quality and event grouping | No attributable event or unusable source data |
| Changing conditions to earlier case | Frozen IoT/SCADA detector trigger or approved abnormal laboratory interpretation opens a scoped case | Case trigger, decision basis and anomaly-onset timestamp | Trigger is late, unstable, normal-only, or cross-scope |
| Earlier case to faster review | Relevant evidence and effective SOP are assembled for an operator | Acknowledgement timestamp and evidence receipt | Search delay remains or acknowledgement is undefined |
| Faster review to usable service | False-review burden stays within written capacity | False and total reviews per eligible station-day | Alarm fatigue makes the workflow unusable |
| Review to climate resilience | Case demonstrably changes inspection, sampling, escalation, or service response | Revision-linked disposition and action times | No defensible service-hours attribution |

Every link is evidence-testable. A faster acknowledgement is an intermediate outcome,
not proof that water was saved or illness avoided. Service hours become a
secondary outcome only when records show that a HydroShield case changed an
operator action.

## 5. Product and evidence boundary

HydroShield uses two explicit case types. A `WATER_QUALITY_INCIDENT` requires at
least one frozen, in-window IoT/SCADA detector trigger or a valid laboratory
result with explicit `ABNORMAL` interpretation and approved decision basis. A
normal laboratory result remains context; record presence cannot open a case.
Camera and climate records may add context but are not mandatory. A
`FLOOD_CONTEXT` case may be triggered by accepted camera evidence or climate
evidence explicitly marked `TRIGGERED` with a decision basis. All supplied
sources retain their own schema and validation report.

| Evidence family | Supports | Does not support by itself |
| --- | --- | --- |
| Online sensor | Early warning with unit, calibration and quality | Confirmed contaminant identity |
| SCADA | Read-only operational trigger or context | Autonomous control or causal diagnosis |
| Laboratory | Method- and sample-specific evidence | Automatic public-health action |
| Camera | Optional visible-water and flood context | Chemical or microbial contamination |
| Climate | Rainfall, drought, river and event context | Site-specific drinking-water conclusion |
| Approved policy | Effective actions for one scope and revision | A measurement or cross-jurisdiction authority |

The case envelope stores references, not a blended multimodal feature table.
Exact station, basin, jurisdiction, time window, revision, and quality checks
precede policy retrieval. An effective approved policy must exist before local
formatting. Citations and allowed actions are validated afterward. Every failure
routes to a human. The machine-readable claim ceiling is
`RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED`.

## 6. Climate-impact measurement

The business indicator is the relative median acknowledgement-time reduction:

`R_time = 100 * (median(Delta t_baseline) - median(Delta t_shadow)) / median(Delta t_baseline)`.

The proposed gate is `R_time >= 25%`, with no worsening of p90 and with
operator-approved acknowledgement coverage. The report must also show
acknowledged and unacknowledged case counts and total cases. Missing
acknowledgements cannot be dropped, because doing so would make a system with
ignored alerts look faster. Kaplan and Meier support the need to handle
incomplete time-to-event observations explicitly [16]; they do not define this
HydroShield equation or threshold.

The technical indicator is `Recall_event = TP / (TP + FN)` subject to the
burden constraint `F_review <= 0.10`, where the proposed recall gate is 0.90.
False review cases per eligible station-day are computed from unique review
episodes. Repeated
frames or notifications belonging to the same case count once. The denominator
is the pre-registered set of station/UTC-days with an expected monitoring
opportunity. Only documented planned outages may be excluded; the denominator
is never inferred from rows that happened to arrive. The report also shows all
reviews per station-day, missed
events, and burden distributions to expose alarm storms. Selective-classification
research motivates risk-versus-coverage reporting [17], while the CANARY study
shows why water-monitoring event detection must balance useful detections and
false alarms [39]. Neither establishes these HydroShield thresholds.

The values 25%, 0.90, and 0.10 are preregistration candidates. The proposed
utility partner must approve or revise them before target holdout results are
opened. Today they are unmeasured because the repository has no authorized
reference-event registry, authenticated acknowledgement history, or independent
eligible station-day table.

Once authorized data exist, the study proceeds in this order: preserve and hash
native records; audit clocks, units, quality and authority; dual-adjudicate
event onset, review necessity and misses; create independent event and
station-day registries; split by station/device/event/time group; select the
threshold on development replay only; freeze the release; reconstruct a
comparable seasonal baseline; then run read-only shadow mode. Final reporting
uses the untouched grouped holdout, uncertainty intervals, p90 and coverage,
site/season/source slices, and all stop-rule events. Structured cross-validation
is required because random rows can leak spatial and temporal dependence [14].
When the baseline has sufficient pre/post time points, interrupted-time-series
analysis is a sensitivity design, not automatic causal proof [40].

A silent shadow replay can estimate detection and workload but cannot measure
faster human acknowledgement. We require a separately authorized, operator-visible
study for that outcome. The baseline period must be defined before testing and
cover comparable seasons and historical events where records exist. Shadow mode uses the same anomaly,
acknowledgement, review, and station-day definitions. Results are split by site,
season, weather, lighting, connectivity, source type, and missingness. The pilot
stops when evidence becomes untraceable, scope is violated, burden exceeds the
written budget, or operators report unsafe confusion.

## 7. Optional vision module

Vision can support flood context or provide an additional visible-water signal,
but it is not the drinking-water detector. We first propose fine-tuning a
compact SegFormer-B0 model on a licensed public image-and-mask dataset, with
reproducible baselines and a defensible independent test. If reliable source
sequence groups cannot be established, a random split is exploratory and we
need an independently sourced test set for the benchmark. We first estimate the
visible waterline in image pixels; conversion to physical height requires
camera-specific calibration. Public results do not establish target-camera
performance. Later, authorized target-camera masks and a context-hidden versus
context-shown ablation are needed before including vision in the utility MVP.

Boundary F1 within three pixels is a proposed technical release metric with a
0.82 target, not a result. It measures water-mask interfaces; it does not by
itself validate the derived waterline. We must also report line error, missed
columns and failures, and reconcile evaluation with the runtime line extraction.
Sites, cameras, sequences, incidents and near duplicates remain on one split
side. Dry scenes and hard negatives such as glare, shadow, wet pavement, night,
debris and camera movement are reported separately.

The always-on 8 GB Mac receives only a promoted ONNX artifact. Heavy teachers
and student training remain in an authorized research environment. The full
local path, not just model size, must pass p50/p95 latency, peak RSS, and swap
measurement.

## 8. Data portfolio and sufficiency

The current public Water Potability table contains 3,276 rows and supports an
exploratory code path. Its row-stratified average precision of 0.5831 does not
test geographic or temporal transfer because the table lacks station, time,
units, analytical method, grouping, and label provenance. Other environmental,
marine-vision, or OT-security sources answer different questions. Combining
them would enlarge the row count while weakening construct validity.

![Figure 2. Dataset-scope decisions derived from the HydroShield public-data audit.](figures/dataset_scope_decisions.png)

**Figure 2 long description.** We use Water Potability for exploration only: its
binary target lacks site, time, units, methods and group identifiers. We audit
Clear Lake and Great Lakes environmental measurements and Brisbane monitoring
before use; none establishes drinking-water potability. We separate or exclude
coastal ancillary grids, city water/air indices, cyber-security questions and
BATADAL telemetry because they do not supply our drinking-water target. No
excluded or separate source is merged into that target.


We counted missing values directly in the 3,276-row source table [7]: pH is
missing in 491 rows (14.99%), sulfate in 781 (23.84%) and trihalomethanes in
162 (4.95%); the remaining columns have no blank values under this CSV audit.
There are 1,434 missing cells across 1,265 rows with at least one missing value.
These counts do not reveal why values are absent or whether apparently present
values are valid. For exploratory classification, imputation is fitted only on
training folds; we preserve and report missingness rather than inventing
measurements, timestamps, units or provenance.

No universal number of rows is sufficient. Our immediate next stage is a
reproducible public image-and-mask benchmark plus a bounded satellite-data
audit; the tabular potability file cannot train the vision model. A later
utility evaluation still needs authorized source records, independent stations
and events, dictionaries, outcome definitions, reviewer agreement, and suitable
coverage. We will approach a utility after the public model and benchmarks are
ready, as planned; a public benchmark alone cannot prove utility benefit.

A bounded public-data run clipped one Sentinel-1 and one Sentinel-2 item near
Blumenau for a September 2023 research AOI; it recorded source and cleaning
receipts. We did not establish that the area is a utility intake. The Sentinel-2
quality filter excluded 505 of 283,810 pixels; invalid pixels were retained as
missing. For one GPM day, all 48 expected half-hour granule metadata entries
were found, but precipitation pixels were not accessed, so rainfall accumulation
is not yet available. These are pipeline observations, not event detection or
model accuracy. We still need calibrated thresholds, an independent event
reference, coverage across conditions and the paired operator comparison.

## 9. Compute and notebook boundary

The local repository is the source of truth. Real manifests are controlled run
artifacts outside Git and carry SHA-256, authorization, label provenance,
quality/quarantine status, group ownership and split rationale. Jupyter
notebooks import tested Python modules for audits, classical baselines, small
CPU/MPS smoke tests, and result narration. A
notebook is not a replacement for production code or for a GPU runtime. Kaggle
GPU is a future zero-cost accelerator for the optional vision experiment after
data authorization. Only public, sanitized or explicitly Kaggle-authorized data
may be attached. Returned reports, hashes, calibration, and ONNX artifacts
are verified locally. Colab TPU and QLoRA are deferred.

This decision addresses notebook reproducibility risk by requiring a clean-
kernel, top-to-bottom execution, pinned repository and manifest revisions,
recorded environment versions, and checksum verification. Pimentel et al.'s
large-scale study found substantial execution and reproducibility problems in
public Jupyter notebooks, supporting these controls [6].

![Figure 3. Authorized data move through immutable intake, source contracts, local replay, optional Kaggle GPU vision work, local promotion, endpoints, metrics, and accessible graphs.](figures/data_to_metrics_lifecycle.png)

**Figure 3 long description.** The main path moves left to right through written
authorization, immutable SHA-256 intake and quarantine, separate canonical
tables, frozen groups, local replay, case evaluation, pilot metrics and graphs.
A lower branch sends only justified and authorized image data to a Kaggle GPU;
returned artifacts rejoin the local path at parity and 8 GB Mac promotion. TPU
is absent from the active path. The conclusion is that data engineering and
outcome measurement, not accelerator choice, control thesis validity.

## 10. Government and institutional fit

Utility acknowledgements, dispositions, laboratory provenance and SOP
revisions are needed to test our product outcome. LAPOÁ/UFSC documents a support
unit at CASAN's Lagoa do Peri treatment
plant; LAUTEC/UFSC contributes stormwater and climate-adaptation expertise; and
LABTRAT/UDESC documents treatment research and municipal/government
collaboration [8–10]. We treat these laboratories as prospective research or
validation collaborators, not claimed partners. LAUTEC's drainage focus informs
optional flood context rather than changing the drinking-water MVP.

## 11. Current phase and limitations

The repository is **implemented and fixture-tested**, not simply
“implemented.” Its current deterministic receipt covers source contracts, case
assembly, metric and API behavior, failure paths, scoped retrieval gates and
model utilities. These tests answer whether the local plumbing behaves as
specified on fixtures and public examples. They cannot establish that utility
data have the required meaning or that a detector works on a target site.

The public Water Potability analysis is a separate evidence class:
**exploratory proxy result**. It is measured, but it has no site, time, units,
methods, independent groups or target adjudication. The project has not opened
an authorized target training run, trained a target model, measured an untouched
target-site holdout, benchmarked the whole edge path, curated an approved SOP
corpus, or run a shadow pilot. No private or permissioned utility data have been
used for model training; all current numerical model results come from public
proxy data.

Satellite equations and environmental slice metrics have fixture tests; a
separate bounded public Sentinel-1/2 data-cleaning receipt now exists. GPM pixel
processing, calibrated thresholds, event comparisons, model-weight comparisons
and bias estimates are not current results. Those values are missing, not zero.

![Figure 4. Evidence ledger separating fixture-tested implementation, public-proxy measurements, and missing target or field evidence.](figures/implementation_evidence_ledger.png)

**Figure 4 long description.** Three columns show evidence classes that must not
be merged. The first records the current passing deterministic suite across
contracts, gates, metrics, APIs, failure paths and model utilities; its claim
ceiling is declared local behavior. The second records the 3,276-row public
proxy and its exploratory cross-validation values; missing site, time, units,
methods and groups block a transfer claim. The third records that no accepted
target authorization, target holdout, trained target model, whole-path Mac
benchmark, approved RAG corpus or pilot outcome is available to the thesis
packet. The conclusion is research-only status, not a percentage-maturity
score.

We can apply the architecture before target-data access only to schema,
validation, leakage, fail-closed, endpoint, metric and reproducibility tests.
We cannot apply it to a utility pilot or say “the model works.” There is no
target model result to interpret. The correct phase statement is therefore
**fixture-tested local research architecture with exploratory proxy data; target
validation and field effect are missing**.

The immediate thesis gaps are the absence of validated satellite event
comparisons, permissioned target data, frozen
outcome definitions, a comparable baseline, target model evidence and the
release receipts shown in Figure 4. A larger model cannot close that gap.

## 12. Conclusion

HydroShield aligns with the intended climate-resilience problem only when its
claim remains possible-incident triage rather than contamination detection. Its
value proposition is earlier, traceable review under climate volatility. The
architecture makes camera context optional, preserves the scientific meaning of
each source, measures both speed and burden, and assigns confirmation and action
to authorized people. The thesis is promising but unproven; our next milestone
is a reproducible public-data vision benchmark and completion of the bounded
satellite-context audit with authorized GPM pixels and independent quality
review. Target data and a pilot-design agreement follow before utility-specific
benefit is claimed.

## References

1. U.S. EPA. Water Quality Surveillance and Response. https://www.epa.gov/waterresilience/water-quality-surveillance-and-response
2. U.S. EPA. Online Water Quality Monitoring Resources. https://www.epa.gov/waterresilience/online-water-quality-monitoring-resources
3. U.S. EPA. Learn About Drinking Water Analytical Methods. https://www.epa.gov/dwanalyticalmethods/learn-about-drinking-water-analytical-methods
4. U.S. EPA. National Primary Drinking Water Regulations. https://www.epa.gov/ground-water-and-drinking-water/national-primary-drinking-water-regulations
5. NASA. How GPM data are used in real-world applications. https://gpm.nasa.gov/resources/faq/how-gpm-data-used-real-world-applications
6. Pimentel, J. F. et al. A large-scale study about quality and reproducibility of Jupyter notebooks. Empirical Software Engineering, 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8106381/
7. HydroShield. Water Potability configuration, audit reports and research-source register, 2026-11-27.
8. LAPOÁ/UFSC. LALP at CASAN Lagoa do Peri. https://lapoa.ufsc.br/instalacoes/lalp/
9. LAUTEC/UFSC. Projetos. https://lautec.ufsc.br/projetos/
10. LABTRAT/UDESC. Laboratório de Tratamento de Água e Resíduos. https://www.udesc.br/cav/labtrat
11. Pipino, L. L., Lee, Y. W., & Wang, R. Y. Data quality assessment. Communications of the ACM, 2002. https://doi.org/10.1145/505248.506010
12. Schelter, S. et al. Automating Large-Scale Data Quality Verification. PVLDB, 2018. https://doi.org/10.14778/3229863.3229867
13. Kaufman, S., Rosset, S., Perlich, C., & Stitelman, O. Leakage in data mining: Formulation, detection, and avoidance. ACM TKDD, 2012. https://doi.org/10.1145/2382577.2382579
14. Roberts, D. R. et al. Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure. Ecography, 2017. https://doi.org/10.1111/ecog.02881
15. Becker, M., & Becker, M. Dataset shift assessment measures in monitoring predictive models. Procedia Computer Science, 2021. https://doi.org/10.1016/j.procs.2021.09.112
16. Kaplan, E. L., & Meier, P. Nonparametric Estimation from Incomplete Observations. JASA, 1958. https://doi.org/10.1080/01621459.1958.10501452
17. El-Yaniv, R., & Wiener, Y. On the Foundations of Noise-Free Selective Classification. JMLR, 2010. https://jmlr.org/papers/v11/el-yaniv10a.html
18. Oquab, M. et al. DINOv2: Learning Robust Visual Features without Supervision. 2023. https://arxiv.org/abs/2304.07193
19. Zhai, X. et al. Sigmoid Loss for Language Image Pre-Training. ICCV, 2023. https://openaccess.thecvf.com/content/ICCV2023/html/Zhai_Sigmoid_Loss_for_Language_Image_Pre-Training_ICCV_2023_paper.html
20. Liu, Z. et al. A ConvNet for the 2020s. CVPR, 2022. https://openaccess.thecvf.com/content/CVPR2022/html/Liu_A_ConvNet_for_the_2020s_CVPR_2022_paper.html
21. Ravi, N. et al. SAM 2: Segment Anything in Images and Videos. 2024. https://arxiv.org/abs/2408.00714
22. Xie, E. et al. SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers. 2021. https://arxiv.org/abs/2105.15203
23. Snell, J., Swersky, K., & Zemel, R. Prototypical Networks for Few-shot Learning. NeurIPS, 2017. https://proceedings.neurips.cc/paper_files/paper/2017/hash/cb8da6767461f2812ae4290eac7cbc42-Abstract.html
24. Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. On Calibration of Modern Neural Networks. ICML, 2017. https://proceedings.mlr.press/v70/guo17a.html
25. Hinton, G., Vinyals, O., & Dean, J. Distilling the Knowledge in a Neural Network. 2015. https://arxiv.org/abs/1503.02531
26. CISA. Infrastructure Resilience Planning Framework, March 2025. https://www.cisa.gov/sites/default/files/2025-03/IRPF_3.17.2025.pdf
27. CISA. Multi-Asset and System Assessment fact sheet. https://www.cisa.gov/sites/default/files/2023-01/masa_fact_sheet.pdf
28. CISA. Infrastructure Resilience Planning Framework: Application to Regional Water and Wastewater Planning, November 2023. https://www.cisa.gov/sites/default/files/2023-11/IRPF%20Case%20Study-App%20to%20Region%20W-WW%20Planning_Nov2023_final%20revised%20link.pdf
29. United Nations Department of Economic and Social Affairs. Sustainable Development Goal 6: Targets 6.1, 6.3 and 6.5. https://sdgs.un.org/goals/goal6
30. United Nations Department of Economic and Social Affairs. Sustainable Development Goal 13: Target 13.1. https://sdgs.un.org/goals/goal13
31. NASA GES DISC. GPM IMERG V07 collection catalogue. https://cmr.earthdata.nasa.gov/search/site/collections/directory/GES_DISC/gov.nasa.eosdis
32. Copernicus Data Space. Sentinel-1 GRD documentation. https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html
33. Copernicus Data Space. Sentinel-2 Level-2A surface-reflectance documentation. https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html
34. Open Geospatial Consortium. SpatioTemporal Asset Catalog 1.1. https://www.ogc.org/standards/stac/
35. McFeeters, S. K. The use of the Normalized Difference Water Index in the delineation of open water features. 1996. https://doi.org/10.1080/01431169608948714
36. Xu, H. Modification of normalised difference water index to enhance open water features. 2006. https://doi.org/10.1080/01431160600589179
37. Mitchell, M. et al. Model Cards for Model Reporting. 2019. https://doi.org/10.1145/3287560.3287596
38. Sagawa, S. et al. Distributionally Robust Neural Networks for Group Shifts. ICLR 2020. https://openreview.net/forum?id=ryxGuJrFvS
39. Burkhardt, J. B. et al. Near real-time event detection for watershed monitoring with CANARY. Environmental Science: Advances, 2022. https://doi.org/10.1039/D2VA00014H
40. Bernal, J. L., Cummins, S., & Gasparrini, A. Interrupted time series regression for the evaluation of public health interventions: a tutorial. International Journal of Epidemiology, 2017. https://doi.org/10.1093/ije/dyw098
41. Cai, Y. The Role of Technology in Combating Climate Change. Advances in Economics, Management and Political Sciences, 193, 24-29, 2025. https://doi.org/10.54254/2754-1169/2025.LH24180. Secondary literature-review context; not HydroShield validation.
42. CISA. Infrastructure Dependency Primer: Learn - Water. https://www.cisa.gov/topics/critical-infrastructure-security-and-resilience/resilience-services/infrastructure-dependency-primer/learn/water. Official US planning resource; not Brazilian authority or site evidence.
43. CISA. Infrastructure Dependency Primer fact sheet, 2023. https://www.cisa.gov/sites/default/files/2023-05/infrastructure_dependency_primer_fact_sheet_508c.pdf
