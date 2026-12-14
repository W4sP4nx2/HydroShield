# ADR-009: climate-action measurement and claim boundary

Status: proposed for thesis review

Date: 2026-11-29

Owner: HydroShield measurement lead and authorised utility evaluator

## Context

HydroShield targets climate adaptation in drinking-water operations, not
emissions reduction. Open satellite processing, software tests and model scores
do not demonstrate faster response, service continuity or avoided harm. The
project therefore needs a separate decision for field measurement and claims.

## Decision

Use seven high-level stages. A climate-benefit statement requires an authorised,
pre-registered comparison and acceptable results on both product indicators.

```mermaid
flowchart LR
    accTitle: HydroShield climate-action measurement and claim gate
    accDescr: A heavy-rainfall or flood-related period supplies context and a site-approved utility rule supplies the trigger. The study freezes a comparable baseline and denominators before presenting a read-only case. Authenticated human responses and adjudicated outcomes produce acknowledgement-time and false-review indicators. Missing authority, denominator, attribution or acceptable workload prevents an adaptation claim.

    H["1 Flood or drought context"] --> T["2 Valid plant signal"]
    T --> B["3 Record the earlier period"]
    B --> C["4 Show read-only case"]
    C --> R["5 Operator responds"]
    R --> O["6 Review the result"]
    O --> G{"7 Does the comparison support the claim?"}
    G -->|No| S["Narrow, pivot or stop"]
    G -->|Yes| P["Bounded adaptation result"]
```

**Long description.** GPM and Sentinel provide hazard context but cannot trigger
a water-quality case. A valid site-approved utility rule is required. Before
results are seen, the study freezes comparable baseline and shadow periods,
eligible events and station-days, onset, acknowledgement and review definitions.
The system presents a read-only case; qualified people retain decisions. The
study preserves false reviews, misses and missing acknowledgements. Only the
pre-registered comparison may support a bounded adaptation result.

The current public dashboard is an executive research view, not this future
operator study. Its current decision can only be `STOP`, `CONTINUE_RESEARCH`,
`FUND_FURTHER_VALIDATION` or `REQUEST_INDEPENDENT_REVIEW`; none of those is an
incident response or climate-benefit result.

## Theory of change

**Short alternative:** HydroShield expects one read-only evidence view to help
operators review climate-related water incidents sooner and with an acceptable
false-review workload. The expected resilience benefit is not yet demonstrated.

```mermaid
flowchart LR
    accTitle: HydroShield theory of change
    accDescr: During floods and droughts, water conditions may change while operators must search across separate evidence systems. HydroShield proposes one read-only case for duty operators and water-quality staff at one authorised treatment site. The project checks data permission and quality, applies a site-approved rule, adds climate context and shows uncertainty. The expected short-term result is faster acknowledgement without excessive false reviews. Qualified staff may then inspect, sample or escalate sooner. Stronger drinking-water service resilience is an expected long-term impact, not a demonstrated result.

    P["Problem<br/>Evidence is spread across systems"] --> U["People<br/>Operators + water-quality staff"]
    U --> S["Solution<br/>One read-only case"]
    S --> A["Work<br/>Check data, apply rule, show context"]
    A --> ST["Short term<br/>Faster review + acceptable workload"]
    ST --> LT["Long term<br/>Earlier inspection, sampling or escalation"]
    LT --> I["Expected impact<br/>Stronger drinking-water resilience"]
```

**Long description.** The problem is fragmented evidence during climate-related
water events. The proposed users are qualified operators and water-quality staff
at one authorised site. HydroShield does not control equipment; it shows one
traceable, read-only case. The team must verify permission and data, apply the
site-approved signal rule and show missing or conflicting evidence. A future
study would test whether operators acknowledge cases sooner without too many
false reviews. Earlier human inspection, sampling or escalation could support
stronger service resilience. That last step remains an expected outcome.

Three assumptions must pass: operators have a serious review problem, the
required records are authorised and traceable, and the earlier and test periods
can be compared fairly.

## Get it right: baseline and one metric

Without HydroShield, the operator follows the current process and searches
separate sensor, laboratory, camera and procedure records before acknowledging
a possible incident. The study must record this process before the pilot.

Use one primary metric: **median minutes from the recorded start of the anomaly
to the first time-stamped acknowledgement by a named operator**. No baseline exists yet. CO2e, diesel
and waste would not answer this thesis question.

## Seven questions, current answers

| Question | Answer |
| --- | --- |
| Buyer's problem | During flood or drought events, staff search separate records before acknowledging a possible issue. |
| Climate benefit | Expected faster verified review may support earlier inspection or sampling. It has not been measured. |
| Value to buyer | One read-only case cuts search work and leaves a clear record without taking control from staff. |
| Payer | Primary hypothesis: a local government water utility. No payer is confirmed. |
| Revenue | Test a fixed-fee research study or read-only pilot first. Consider an annual licence only after value is measured. |
| One partner | One local government water utility that can provide workflow access, data permission and study participants. |
| Next test | After the current public-data review, observe the utility's process and test whether the problem is serious enough for a read-only pilot. |

## Indicator contract

| Indicator | Unit and required reporting | Interpretation |
| --- | --- | --- |
| Acknowledgement time | Median and p90 minutes, coverage and unacknowledged count | Whether verified review became faster |
| False-review burden | False review cases per eligible station-day, with numerator, denominator, total reviews and misses | Whether the workflow remained usable and safe |

No baseline exists. After public readiness and written authority, the utility
and evaluator must freeze a comparable seasonal period, eligible-event rules,
station-day registry and missingness policy before examining differences.

## Current resources and what they can measure

| Resource | Verified state | Measurement value now | What it cannot establish |
| --- | --- | --- | --- |
| NASA GPM IMERG | 48 expected CMR records pinned; pixels and accumulation absent | Catalogue/time-coverage evidence and a declared missing layer | Rainfall amount, anomaly, event severity, case trigger or climate benefit |
| Sentinel-1 RTC | One real VV/VH item processed for the frozen research AOI | Radar backscatter receipt and future cross-sensor context | Flood extent accuracy, utility relevance or changed action |
| Sentinel-2 L2A | One real item processed with quality filtering, NDWI and MNDWI | Reproducible optical-index and valid-coverage evidence | Calibrated water extent, contamination, event causation or operator value |
| Manifests, code, tests and receipts | Present for the bounded public run | Provenance, equation trace, missingness and evidence-coverage inputs | A customer, baseline, workload result or field attribution |
| Frozen event-layer review protocol | Missing | Would define the denominator, acceptance states and independent review | Until frozen, neither `0/3` nor `2/3` coverage is a final performance result |
| Independent review and customer evidence | Missing | Would test evidence acceptance and whether the decision view solves a real problem | No buyer-value, adoption or climate claim is currently permitted |

The GPM/Sentinel assets are not stored in `~/Desktop/hydroshield-data`; that
external folder currently holds MaSTr1325 public-vision data and Colab status.
The satellite run is stored separately under
`HydroShield-controlled/satellite/itajai_blumenau_research_aoi_v1/`. The
sources add climate-hazard context and auditability, not training labels for
SegFormer and not operator outcomes.

## Measurement endpoints

| Endpoint | Role in the measurement design | Evidence status |
| --- | --- | --- |
| `POST /cases/evaluate` | Applies a signed, site-scoped release to source records and produces a read-only case | Implemented and fixture-tested; no authorised utility call exists. |
| `POST /metrics/pilot/evaluate` | Computes median/p90 acknowledgement, coverage, false reviews per eligible station-day and missed-event count | Implemented and fixture-tested; no recorded baseline, pilot period or field result exists. |
| `GET /health` and `GET /ready` | Expose release/model blockers before analysis | Implemented; readiness must not be inferred from process health. |

There is no public satellite-ingestion API endpoint. The bounded GPM/Sentinel
run is an offline research pipeline whose compact receipts may later be cited by
an evidence case. The implemented pilot endpoint does not collect, authorise or
persist operational data; callers must supply already governed records.

The endpoint and reporting path is shown in
[DIAGRAMS Figure 4](../DIAGRAMS.md#figure-4-data-engineering-endpoints-metrics-and-graphs).
The climate claim gate is [Figure H2](../DIAGRAMS.md#figure-h2-climate-action-measurement-and-claim-gate),
and the current-versus-future separation is
[Figure H3](../DIAGRAMS.md#figure-h3-current-research-and-future-operator-path).

## Load-bearing boundaries

- Climate contribution is adaptation and resilience, not emissions reduction.
- Satellite context and segmentation quality are not climate-impact outcomes.
- No protected-litres, contamination-prevention, avoided-illness or preserved-
  uptime claim is allowed without case-linked changed action and field evidence.
- Stop on untraceable evidence, unfrozen denominators, excess review burden,
  unsafe confusion or no attributable change in action.

## Stress-test result

The first likely failure is customer need or a defensible baseline, not the
indicator arithmetic. Site, season, connectivity, lighting and event severity
may change later, but each study must freeze its definitions before results.

Rejected: model metrics as impact, satellite-only triggering, a zero baseline,
excluding missing acknowledgements and attributing service hours without a
documented changed action.

Required next: ask a named role about the current problem and workaround while
the public evidence review continues. Only after a real entity expresses
interest should the team obtain written data and study authority, pre-register
the baseline and run a paired read-only study with an independent evaluator.

## Current claim ceiling

HydroShield demonstrates a traceable open-data and software research pipeline.
It does not yet demonstrate reduced review time, acceptable field workload,
service continuity, contamination prevention or climate impact.

The current satellite evidence coverage is provisional. One deterministic
walkthrough reports two present Sentinel layers and one missing GPM pixel layer,
while the executive dashboard may still show zero accepted layers until the
event-layer specification and independent review protocol define acceptance.
These are different quantities, not contradictory performance results.
