# HydroShield: Critical Risks and Evidence-Gated Validation

Researcher: **LWIN NAING KYAW**

> Session 4 research paper. Current revision: 30 November 2026.

## Abstract

HydroShield's present deliverable is a public-satellite executive research
dashboard. Its main risks are not model architecture or map appearance. The
project fails if executives do not have the proposed decision problem, if
source evidence cannot pass time, quality and provenance checks, if exploratory
satellite analysis is mistaken for an operational warning, or if later outcome
claims lack a valid baseline. The current dashboard is public-satellite-only and
not operational. Utility, laboratory, SCADA and incident records remain
excluded until a separate authorised system is designed.

This paper ranks the critical assumptions, defines the cheapest credible tests
and sets stop rules. It uses a selective literature base: Bentivoglio et al. for
the flood-mapping research gap; representative SAR studies for method limits;
NASA and Copernicus for product definitions; Thailand and Brazil for separate
climate-impact context; and EPA for international coordination governance.
None of these sources validates HydroShield.

## 1. Risk order

| Rank | Critical assumption | Failure consequence | Cheapest credible test | Current evidence |
| ---: | --- | --- | --- | --- |
| 1 | A specific executive has a repeated governance or investment decision that this view improves. | No customer value or sponsor for the next phase. | Interview named roles about a recent research decision and present the bounded dashboard specification. | No completed customer interview or sponsor |
| 2 | Event-layer observations can pass time, quality and provenance checks. | Evidence coverage is undefined or misleading. | Freeze the event-layer specification; retrieve GPM pixels; independently review Sentinel receipts. | Sentinel processing exists; GPM pixels and independent review do not |
| 3 | Viewers understand the claim boundary. | A research layer may be treated as a flood warning or drinking-water decision. | Comprehension test using permitted and prohibited claims. | Boundary is documented, not user-tested |
| 4 | Simple satellite calculations are adequate for the current research question. | The dashboard may show unstable or scene-specific interpretations. | Compare frozen calculations with reviewed event references and operational products. | No event reference or fixed acceptance rule |
| 5 | A future organisation will authorise a separate customer-discovery or data-access phase. | Operational value and outcome indicators cannot be tested. | Written participation scope with a named owner; no data request before interest is confirmed. | Unvalidated assumption |
| 6 | A future baseline can observe acknowledgement time and false-review burden consistently. | Claimed workflow benefit is biased or unmeasurable. | Freeze definitions and collect a seasonally comparable current-workflow baseline before introduction. | No baseline |
| 7 | Legal, privacy and safety responsibilities can be assigned before operational data access. | Unsafe or unauthorised research. | Independent review of purpose, minimum data, retention, roles and stop rules. | Not started |
| 8 | An optional agent reviewer improves a named review task without weakening deterministic controls. | More cost, data exposure and confidence without better evidence. | Replay the same frozen receipts with and without the isolated worker; compare outcome, trajectory, latency, cost and human overrides. | Workflow contract and offline tests only; no live adoption evidence |

Risk 1 is first because technical work cannot create a customer need. Risk 2 is
the current technical blocker. Both can stop the project before a map, model or
operational integration is funded.

## 2. Current evidence and missing inputs

The bounded repository run records one Sentinel-1 RTC source item, one
Sentinel-2 Level-2A item and 48 NASA GPM catalogue records. It does not contain
GPM rainfall pixels, an independently reviewed flood extent, event-level ground
truth or executive-use evidence.

The technical indicator is:

**C_evidence = N_pass / N_expected**

An observation enters **N_pass** only when it passes the frozen time, quality
and provenance checks. **N_expected** is defined by the event-layer
specification, not by whichever rows happened to arrive. The dashboard must
display both counts and every missing or failed layer.

For the provisional three-layer package, the strict current result is **0/3
accepted**. Two Sentinel source items were processed, but independent review and
an event reference are still missing. GPM pixels are absent. This result is a
data-readiness statement, not a flood probability. No numerical pass threshold
is set. A threshold can be considered only after the event-layer specification
and review protocol are documented.

## 3. Why deterministic rules come first

Deterministic calculations make the present research auditable. Rainfall
accumulation, valid-interval coverage, quality masking, water fraction and
change from a declared baseline can be reproduced and challenged. They also
make missing inputs visible.

This ordering does not imply that deterministic rules are universally more
accurate than machine learning. It reflects the current evidence. Bentivoglio
et al. identify generalisation and uncertainty as persistent flood-mapping
problems [1]. Mason et al. show that radar change detection must handle urban
shadow, smooth surfaces and built-environment effects [2]. Amitrano et al.
provide a rapid Sentinel-1 method, but not a universal threshold or a
HydroShield result [3]. SEN12-FLOOD provides paired SAR and multispectral
research data, not target-event truth for this thesis [4].

A new deep-learning model is therefore deferred. It would require:

- event-level ground truth with documented label provenance;
- geographically independent development and holdout events;
- uncertainty calibration and failure analysis;
- comparison with Copernicus operational products; and
- a decision-relevant advantage over the simpler baseline.

Kuro Siwo is a useful future multi-event benchmark direction [5]. It does not
close the current evidence gap.

## 4. Evidence-gated validation sequence

### Gate 1 - executive problem discovery

Interview a specific executive sponsor, programme lead or investment decision
owner. Ask about one recent decision, the present workaround, evidence used,
missing information and consequences of delay or uncertainty. Do not ask whether
the person “likes AI.” A pass requires a repeated decision problem, willingness
to review the bounded specification and a named next-step owner.

**Fail action:** stop or revise the customer and value proposition.

### Gate 2 - freeze the event-layer specification

For one declared event, define the area, time window, expected GPM, Sentinel-1
and Sentinel-2 observations, acceptable product revisions, quality checks and
provenance fields. Define how duplicates, gaps and late products are handled
before examining the final package.

**Fail action:** do not calculate evidence coverage.

### Gate 3 - retrieve and verify GPM pixels

Retrieve actual IMERG values, preserve the product/run and units, compute
accumulation only across valid intervals and report missing intervals. NASA
documents material differences in the latency and composition of Early, Late
and Final runs [6].

**Fail action:** show the rainfall layer as missing; never convert missing
pixels to zero.

### Gate 4 - independent Sentinel review

A reviewer who did not create the analysis checks source items, processing,
geometry, time, scene quality, alignment and the fixed interpretation.
Sentinel-1 and Sentinel-2 product definitions come from Copernicus [7,8].
Where appropriate, compare the research output with Copernicus Global Flood
Monitoring while preserving the difference in purpose and method [9].

**Fail action:** keep the layer provisional or reject it.

### Gate 5 - executive comprehension test

Show the compact dashboard without coaching. Ask the participant to state what
is known, missing and prohibited, then select one of four decisions:

1. continue or stop the research;
2. approve bounded customer discovery or data access;
3. fund validation; or
4. request independent technical, legal or safety review.

A pass requires correct interpretation of the “not yet operational” status and
no belief that the dashboard issued a warning or treatment recommendation.

**Fail action:** redesign the language and layout; do not add more layers.

### Gate 6 - separate authorised research system

Only after customer demand and governance are supported may a real entity
consider operational records. That system requires a separate architecture,
lawful purpose, security design, data minimisation, retention policy and
qualified human authority. Public dashboard data and future restricted records
must not be silently joined.

**Fail action:** do not request or ingest operational records.

### Gate 7 - optional agent-review replay

Run deterministic review first. If a later review workload justifies an agent
trial, bind every step to the same candidate revision and evidence-manifest
hash. Record the required review steps, actual tool use, cited evidence, model
cost, latency and human override. Gemini receives aggregate receipts and no
tools. Any missing step, revision mismatch, unapproved tool, sensitive-data
exposure or attempted approval produces `HOLD`.

Google documents ADK workflow composition, evaluation and safety controls [10].
MCP supplies a typed interoperability specification but not sandboxing or truth
validation [11]. Research surveys of agent architecture and evaluation support
examining both the final output and the execution trajectory [12,13]. These
sources justify a test design, not adoption. A fluent review cannot repair
missing data, prove customer demand or authorize training.

**Fail action:** remove the optional agent layer and retain the deterministic
workflow.

## 5. Uncertainty and bias

Evidence coverage measures completeness against a specification. It does not
measure truth, model confidence or impact. A complete package may still contain
misregistration, cloud, radar speckle, terrain effects, mixed pixels, temporal
mismatch or a poor event reference.

Key bias risks are:

- choosing an event or area after viewing a favourable result;
- treating a catalogue record as an observed pixel;
- counting processed layers as accepted before independent review;
- tuning thresholds on the final case;
- comparing unrelated seasons or geographies;
- omitting hard or missing cases from the denominator; and
- using a striking map to imply operational readiness.

Controls include a frozen event definition, immutable source receipts,
independent review, explicit missingness, one dependency group per event, and
negative-result retention.

## 6. Governance and dependency boundary

EPA describes the need for water, healthcare/public-health and emergency
management organisations to plan and communicate across service dependencies
[14]. HydroShield uses that source only to justify human-led coordination and
clear responsibilities. It does not import US law, advisory rules or authority
into Thailand or Brazil.

Thailand and Brazil are desk-based climate-impact cases [15-17]. They show
environmental damage and infrastructure pressure. They do not validate the
product, establish a customer or prove that drinking-water access was lost
unless the cited source states that outcome.

## 7. Future outcome validation

No operational baseline exists. A future authorised pilot with a real utility
or responsible public entity must collect a seasonally comparable current
workflow before HydroShield is introduced. The protocol must define anomaly
onset, authenticated acknowledgement, eligible station-day and false-review
adjudication.

The two strongest outcome indicators remain:

1. median anomaly-onset-to-acknowledgement time, in minutes; and
2. false review cases per eligible station-day.

Both are **future authorised pilot indicators - not yet measured**. They do not
appear as current dashboard performance.

## 8. Stop and hold rules

Stop or hold the research when:

- source, timestamp or processing provenance cannot be verified;
- an expected layer is absent or fails its documented quality check;
- a proposed claim needs excluded utility, laboratory, SCADA or incident data;
- customer discovery does not confirm a real decision problem or willingness to
  participate;
- the dashboard is interpreted as a warning or treatment system;
- legal, privacy or safety questions remain unresolved before data access; or
- an independent reviewer cannot reproduce the declared calculation.

A failed gate is a thesis result. It must not be hidden by adding model
complexity or changing the denominator.

## 9. Immediate next steps

1. Freeze one event-layer specification.
2. Retrieve traceable GPM pixels.
3. Complete independent Sentinel-1 and Sentinel-2 review.
4. Publish the evidence numerator, denominator and missing layers.
5. Test dashboard comprehension with a specific executive role.
6. Decide whether to stop, revise or fund the next bounded phase.

## 10. Conclusion

HydroShield is not ready for operational use. The next decision is whether the
evidence package and executive problem justify further research. A plausible
map is not the release gate. Traceable inputs, explicit missingness, independent
review and correct user interpretation are.

## References

1. R. Bentivoglio, E. Isufi, S. N. Jonkman and R. Taormina. “Deep learning methods for flood mapping: a review of existing applications and future research directions.” Hydrology and Earth System Sciences, 26, 4345-4378, 2022. https://doi.org/10.5194/hess-26-4345-2022
2. D. C. Mason et al. “A Change Detection Approach to Flood Mapping in Urban Areas Using TerraSAR-X.” IEEE Transactions on Geoscience and Remote Sensing, 51(4), 2417-2430, 2013. https://doi.org/10.1109/TGRS.2012.2210901
3. D. Amitrano et al. “Unsupervised Rapid Flood Mapping Using Sentinel-1 GRD SAR Images.” IEEE Transactions on Geoscience and Remote Sensing, 56(6), 3290-3299, 2018. https://doi.org/10.1109/TGRS.2018.2797536
4. C. Rambour et al. “SEN12-FLOOD: A SAR and Multispectral Dataset for Flood Detection.” IEEE DataPort, 2020. https://doi.org/10.21227/w6xz-s898
5. N. I. Bountos et al. “Kuro Siwo: 33 billion m² under the water.” NeurIPS Datasets and Benchmarks Track, 2024. Future-data direction only. https://arxiv.org/abs/2311.12056
6. NASA Global Precipitation Measurement Mission. IMERG. https://gpm.nasa.gov/data/imerg
7. Copernicus Data Space Ecosystem. Sentinel-1 documentation. https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html
8. Copernicus Data Space Ecosystem. Sentinel-2 documentation. https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html
9. Copernicus Emergency Management Service. About GloFAS and Global Flood Monitoring. https://global-flood.emergency.copernicus.eu/general-information/about-glofas
10. Google. [Agent Development Kit](https://adk.dev/), [evaluation](https://adk.dev/evaluate/) and [safety](https://adk.dev/safety/) documentation.
11. Model Context Protocol. [Specification, 25 November 2025](https://modelcontextprotocol.io/specification/2025-11-25).
12. [“The Landscape of Emerging AI Agent Architectures”](https://arxiv.org/abs/2404.11584), 2024.
13. [“A Survey on the Evaluation of Large Language Model-based Agents”](https://arxiv.org/abs/2503.16416), 2025.
14. U.S. EPA. [*A Critical Connection: The Water and Healthcare/Public Health Sectors*](https://www.epa.gov/system/files/documents/2022-10/221024_WaterHealth_508c.pdf), 2022. International governance reference only.
15. NASA Earth Observatory. [“Floodwaters Overwhelm Thailand”](https://science.nasa.gov/earth/earth-observatory/floodwaters-overwhelm-thailand/), 9 October 2026.
16. J. Parrish. [“Bangkok declared a ‘disaster zone’ after flooding”](https://www.theguardian.com/environment/2026/sep/28/thai-rain-shift-north-westwards-bangkok-declared-disaster-zone), The Guardian, 28 September 2026. Secondary context.
17. J. C. Carrasco. [“Brazil is reeling from catastrophic floods”](https://www.theguardian.com/global-development/article/2024/may/10/brazil-is-reeling-from-catastrophic-floods-what-went-wrong-and-what-does-the-future-hold), The Guardian, 10 May 2024. Secondary context.
