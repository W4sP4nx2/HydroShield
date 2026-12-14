# HydroShield: Theory of Change and Measurement Plan

Researcher: **LWIN NAING KYAW**

> Session 6 impact paper. Current revision: 30 November 2026.

## Status at a glance

HydroShield is an idea-stage thesis project with a traceable public-satellite
pipeline. It has no confirmed customer, authorised operating data, field pilot,
operational baseline or measured climate impact. The current dashboard is for
executive governance and investment decisions. It is not an operator product,
emergency-warning service or utility decision system.

| Measure | Unit | Current value | Claim status |
| --- | --- | --- | --- |
| Evidence coverage | Accepted event-layer observations / expected observations | Strict provisional package: 0/3 accepted | Technical completeness only |
| Median acknowledgement time | Minutes | No baseline and no pilot result | Future authorised pilot indicator - not yet measured |
| False-review burden | False review cases per eligible station-day | No baseline and no pilot result | Future authorised pilot indicator - not yet measured |

## 1. Climate problem and contribution boundary

The 2026 Thailand floods and the 2024 Rio Grande do Sul floods are separate
desk-based cases. NASA documents sustained flooding across Thailand, effects on
millions of people and extensive agricultural damage [1]. Reporting from Brazil
describes severe rainfall, river overflow, displacement and infrastructure
disruption, including interruptions at water-treatment plants in affected areas
[2]. These cases show why climate evidence and infrastructure dependencies
matter. They do not validate HydroShield or prove that the project would have
reduced damage.

HydroShield aligns in principle with SDG 6 and SDG 13 [3,4]. It does not report
progress against either goal. The project does not currently demonstrate water
saved, contamination prevented, illness avoided, service hours preserved or
emissions reduced.

## 2. Theory of change

The theory of change is intentionally shorter than the product ambition.

| Stage | HydroShield statement | Evidence required |
| --- | --- | --- |
| Problem | Executives may receive rainfall, surface-water and research evidence in separate forms, with unclear gaps and claim limits. | Named-role interviews about a recent decision and current workaround |
| Inputs | Traceable NASA GPM and Copernicus Sentinel-1/2 products, a frozen event definition and independent review. | Source items, times, area, revisions, quality checks and provenance |
| Activities | Validate each expected layer; compute simple documented rainfall or water-context measures; expose missing evidence and assumptions. | Reproducible code, review record and evidence ledger |
| Output | One compact executive dashboard with event context, evidence coverage, missing layers, assumptions and claim limits. | Versioned dashboard and comprehension test |
| Near-term outcome | Executives make a clearer decision to stop, continue, fund, approve a bounded next phase or request review. | Recorded decision and reason compared with the current review process |
| Future operational outcome | A separate authorised workflow may reduce acknowledgement time without excessive false reviews. | Comparable baseline and field pilot with real entities |
| Climate contribution | Earlier verified review may support service resilience only if it changes an action and the action changes a service outcome. | Case-to-action-to-service audit chain; no such evidence exists |

The causal chain can fail at every arrow. A technically complete dashboard may
not improve an executive decision. A faster future acknowledgement may not
change an action. A changed action may not preserve service. No later outcome
is inferred from an earlier output.

## 3. Counterfactual and baseline

### 3.1 What happens without HydroShield

The current counterfactual is a hypothesis: an executive reviews separate
source pages, maps, technical notes and research claims, then decides whether to
continue the work. HydroShield proposes to make missing evidence and claim
limits explicit in one view. The project has not measured this current process,
so it must not claim time saved or decision quality improved.

A customer-discovery study should record:

- the specific executive role;
- one recent governance or investment decision;
- sources checked and people consulted;
- unresolved evidence at the decision point;
- time and rework involved; and
- the final decision and reason.

That record becomes the baseline for testing executive value. It is separate
from an operational utility baseline.

### 3.2 Future operational baseline

No operational baseline exists. A future authorised utility or responsible
public entity must first record a seasonally comparable current workflow before
HydroShield is introduced. The protocol must define:

- anomaly-onset timestamp;
- first authenticated human acknowledgement;
- eligible station-day;
- one false-review episode;
- independent adjudication; and
- missing and unacknowledged cases.

The baseline and pilot must use the same sites, definitions, source classes and
comparison period. Staffing, weather, maintenance, connectivity and other
changes must remain visible.

## 4. Technical indicator: evidence coverage

The dashboard reports:

**C_evidence = N_pass / N_expected**

where **N_pass** is the count of expected event-layer observations that pass
time, quality and provenance checks, and **N_expected** is the count required by
the frozen event-layer specification.

Every result must report:

- the numerator;
- the denominator;
- each missing or failed layer;
- the relevant check and failure reason; and
- the specification and evidence revision.

For the current provisional three-layer package, the strict result is **0/3
accepted**. GPM pixels are missing. Sentinel-1 and Sentinel-2 source items were
processed, but independent quality review and an event reference are missing.
There is no numerical pass threshold. A threshold may be set only after the
event-layer specification and review protocol are documented.

Evidence coverage is not a probability, an accuracy metric or an impact
indicator. It must not be converted into a claim about flooding, contamination,
protected water or climate benefit.

## 5. Two future outcome indicators

### Indicator 1 - acknowledgement time

| Field | Contract |
| --- | --- |
| Indicator | Median time from anomaly onset to operator acknowledgement |
| Unit | Minutes |
| Calculation | Delta t_i = t_ack,i - t_onset,i; report median, p90, count and acknowledgement coverage |
| Baseline | Not available; collect before introduction in a seasonally comparable authorised study |
| Source | Authenticated acknowledgement log plus independently adjudicated onset |
| Status | Future authorised pilot indicator - not yet measured |

Unacknowledged cases remain in the dataset. They must not be discarded to make
the median look faster.

### Indicator 2 - false-review burden

| Field | Contract |
| --- | --- |
| Indicator | False review cases per eligible station-day |
| Unit | Cases / eligible station-day |
| Calculation | F_review = N_false_review_cases / D_eligible_station_days |
| Baseline | Not available; pre-register eligible station-days independently of received alerts |
| Source | Unique case IDs, station-day registry and independent review disposition |
| Status | Future authorised pilot indicator - not yet measured |

Repeated messages from one case count once. A quiet system cannot be called
successful if it misses relevant events; missed-event reporting remains a
safety check rather than a third headline indicator.

## 6. Evidence and literature position

Bentivoglio et al. show that flood-mapping research still faces
generalisation and uncertainty problems [5]. Mason et al. demonstrate useful
urban SAR change-detection methods and important scene-specific limitations
[6]. Amitrano et al. show that rapid Sentinel-1 GRD processing is possible [7].
SEN12-FLOOD and Kuro Siwo show how paired and multi-event datasets can support
future research [8,9]. None provides HydroShield with target-event truth or a
field outcome.

The current thesis therefore uses documented NASA GPM and Copernicus
Sentinel-1/2 products plus simple, reviewable calculations [10-12]. Copernicus
Global Flood Monitoring is an operational comparison point, not a label that
HydroShield can copy without review [13]. A new deep-learning model remains
future work until the project has event-level ground truth, independent
geographic holdouts, uncertainty calibration and operational comparison.

EPA's water and healthcare/public-health paper supports human-led coordination
and explicit service dependencies [14]. It is an international governance
reference only. It does not define Brazilian or Thai law, operating thresholds,
authority or emergency procedures.

### 6.1 Agentic review is not an impact pathway

An optional Gemini/ADK worker may review aggregate, revision-bound engineering
receipts. It is not an input to the executive climate-evidence view and has no
operator authority. A future replay may report trajectory conformance:

**C_trajectory = N_conforming_events / N_recorded_events**

where a conforming event uses the approved step, candidate revision, evidence
hash and tools. This is an engineering process measure, not a second dashboard
technical indicator or a climate outcome. It cannot be converted into
contamination accuracy, water protected or service resilience.

Google ADK documentation and agent-evaluation research support evaluating the
execution path as well as the final answer [15,16]. They do not establish that
the worker adds value. Adoption would also require no sensitive-data exposure,
acceptable latency and cost, and evidence that a named human review task
improves. Otherwise the deterministic workflow remains.

## 7. Assumptions and tests

| Assumption | Immediate test | Pass evidence | Failure decision |
| --- | --- | --- | --- |
| A specific executive has the decision problem. | Interview named roles about one recent decision and workaround. | Repeated problem, clear decision consequence and willing next-step owner. | Revise or stop the product direction. |
| Public event layers are traceable and reviewable. | Freeze the event-layer specification; retrieve GPM pixels; independently review Sentinel evidence. | Numerator, denominator and missing layers can be reproduced. | Hold the dashboard; do not show a map. |
| The compact view is understood correctly. | Uncoached comprehension test. | Viewer identifies missing evidence and does not treat the view as a warning. | Redesign language and layout. |
| A real entity will authorise a bounded next phase. | Written customer-discovery or data-access scope. | Named owner, purpose, minimum data and review responsibilities. | Do not request operational data. |
| Future workflow benefit can be measured. | Collect the current-workflow baseline before introduction. | Frozen definitions and complete eligible-case denominator. | Make no outcome claim. |

The riskiest assumption remains customer need. Public-data engineering can be
successful while the product direction is wrong.

## 8. Governance decisions and stop rules

The executive dashboard supports four decisions:

1. continue or stop the research;
2. approve bounded customer discovery or data access;
3. fund further validation; or
4. request independent technical, legal or safety review.

Stop or hold when provenance cannot be verified, an expected layer fails its
check, a claim requires excluded operational records, customer discovery fails
to confirm the problem, or legal, privacy or safety questions remain
unresolved.

The current decision status is **not yet operational**. No flood warning,
contamination statement or treatment recommendation is permitted.

## 9. Attribution limits and climate claim

The only current defensible claim is:

> HydroShield demonstrates a traceable public-satellite research and
> evidence-processing pipeline with explicit missing-data and claim boundaries.

It does not yet demonstrate reduced response time, improved service continuity,
water saved, contamination prevented or climate impact.

A future adaptation claim would require all of the following:

1. a comparable baseline;
2. a measured change in one of the two outcome indicators;
3. evidence that HydroShield changed a qualified action;
4. an independently observable service outcome; and
5. analysis of alternative explanations.

Until that chain exists, service hours and protected water remain unreported.

## 10. Conclusion

The current theory of change ends at a governance decision. Its next test is
whether a specific executive finds the compact evidence view useful enough to
support a bounded next phase. The operational theory of change begins later,
with real entities, written authority and a baseline. Keeping those two stages
separate prevents an open-data dashboard from being presented as a climate
impact or drinking-water safety system.

## References

1. NASA Earth Observatory. [“Floodwaters Overwhelm Thailand”](https://science.nasa.gov/earth/earth-observatory/floodwaters-overwhelm-thailand/), 9 October 2026.
2. J. C. Carrasco. [“Brazil is reeling from catastrophic floods”](https://www.theguardian.com/global-development/article/2024/may/10/brazil-is-reeling-from-catastrophic-floods-what-went-wrong-and-what-does-the-future-hold), The Guardian, 10 May 2024. Secondary context.
3. United Nations. [Goal 6: Clean Water and Sanitation](https://sdgs.un.org/goals/goal6).
4. United Nations. [Goal 13: Climate Action](https://sdgs.un.org/goals/goal13).
5. R. Bentivoglio et al. [“Deep learning methods for flood mapping”](https://doi.org/10.5194/hess-26-4345-2022). *Hydrology and Earth System Sciences*, 26, 4345-4378, 2022.
6. D. C. Mason et al. [“A Change Detection Approach to Flood Mapping in Urban Areas Using TerraSAR-X”](https://doi.org/10.1109/TGRS.2012.2210901). *IEEE Transactions on Geoscience and Remote Sensing*, 51(4), 2417-2430, 2013.
7. D. Amitrano et al. [“Unsupervised Rapid Flood Mapping Using Sentinel-1 GRD SAR Images”](https://doi.org/10.1109/TGRS.2018.2797536). *IEEE Transactions on Geoscience and Remote Sensing*, 56(6), 3290-3299, 2018.
8. C. Rambour et al. [“SEN12-FLOOD”](https://doi.org/10.21227/w6xz-s898). IEEE DataPort, 2020.
9. N. I. Bountos et al. [“Kuro Siwo”](https://arxiv.org/abs/2311.12056). NeurIPS Datasets and Benchmarks Track, 2024. Future-data direction only.
10. NASA Global Precipitation Measurement Mission. [IMERG](https://gpm.nasa.gov/data/imerg).
11. Copernicus Data Space Ecosystem. [Sentinel-1 documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html).
12. Copernicus Data Space Ecosystem. [Sentinel-2 documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html).
13. Copernicus Emergency Management Service. [About GloFAS and Global Flood Monitoring](https://global-flood.emergency.copernicus.eu/general-information/about-glofas).
14. U.S. EPA. [*A Critical Connection: The Water and Healthcare/Public Health Sectors*](https://www.epa.gov/system/files/documents/2022-10/221024_WaterHealth_508c.pdf), 2022. International governance reference only.
15. Google. [Agent Development Kit evaluation guidance](https://adk.dev/evaluate/).
16. [“A Survey on the Evaluation of Large Language Model-based Agents”](https://arxiv.org/abs/2503.16416), 2025.
