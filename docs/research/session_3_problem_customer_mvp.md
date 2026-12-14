# HydroShield: Problem, Proposed First Customer, and Evidence-Gated MVP

Researcher: **LWIN NAING KYAW**

> Session 3 research paper. Current revision: 30 November 2026.

## Abstract

HydroShield is currently a public-satellite research dashboard for executive
governance and investment decisions. It is not an operator product, emergency
warning service, contamination detector or treatment recommender. The dashboard
is intended to show a selected event's context, evidence coverage, missing
layers, unresolved assumptions and claim limits so a senior decision-maker can
continue or stop the research, approve bounded customer discovery or data
access, fund further validation, or request independent review.

The current evidence is incomplete. A bounded pipeline has processed one real
Sentinel-1 RTC item and one Sentinel-2 Level-2A item, while 48 NASA GPM catalogue
records are pinned without rainfall pixels. No event reference, independently
reviewed flood extent, operational baseline, customer validation or field
outcome exists. The dashboard must therefore report a strict “not yet
operational” status. Future utility, laboratory, SCADA and incident records are
excluded from this public dashboard and would require a separate authorised
system.

## 1. Problem and proposed first customer

Floods and intense rainfall can damage land and infrastructure and place
pressure on public services. Decision-makers may still receive satellite
images, rainfall products, technical notes and research claims in separate
formats. The thesis problem is not a lack of maps. It is the absence of one
compact, traceable view that distinguishes available evidence from missing
evidence and prevents a research output from being mistaken for an operational
warning.

The proposed first customer is an **executive sponsor responsible for a bounded
climate-resilience research decision**. Possible organisations include a local
government water utility, a ministry or public-health programme, or a
climate-resilience funder. No buyer, sponsor or design partner is confirmed.
The first desirability test is whether a specific executive role has this
decision problem and will sponsor a bounded next phase after reviewing the
evidence and limits.

### 1.1 Four decisions the MVP supports

1. Continue or stop the research.
2. Approve a bounded customer-discovery or data-access phase.
3. Fund further technical validation.
4. Request independent technical, legal or safety review.

These are governance and investment decisions. The dashboard does not issue a
flood warning, declare contamination, recommend treatment or authorise an
operational response.

## 2. Climate problem: two desk-based cases

The cases below motivate the research. They are not validation sites and do not
show that HydroShield would have changed an outcome.

| Case | Evidence used | What it supports | What it does not support |
| --- | --- | --- | --- |
| Thailand, 2026 | NASA Earth Observatory documents sustained flooding in 50 provinces, effects on more than four million people and extensive agricultural damage [1]. The Guardian provides secondary event context [2]. | Flood extent, environmental damage and infrastructure pressure are material executive concerns. | No HydroShield effect, no utility workflow result and no claim of lost drinking-water access. |
| Rio Grande do Sul, Brazil, 2024 | The Guardian reports severe rainfall, river overflow, evacuations, infrastructure disruption and water-treatment interruption in affected areas [3]. | A separate climate-impact case showing that floods can disrupt urban systems and water services. | No target-site evidence, Brazilian operating rule or proof that this dashboard would have prevented disruption. |

The cases are relevant to SDG 6 and SDG 13 [4,5]. Relevance is not
contribution: HydroShield has not yet produced an SDG outcome.

## 3. Evidence-gated MVP

The current MVP is a compact executive evidence dashboard built only from
traceable public Earth-observation products.

| Intended layer | Purpose | Acceptance evidence | Current state |
| --- | --- | --- | --- |
| NASA GPM IMERG | Rainfall context for the declared area and event window | Pixel values, product/run, acquisition times, units, valid intervals and provenance | 48 catalogue records pinned; pixels and accumulation missing |
| Copernicus Sentinel-1 | Radar context when cloud limits optical observation | Item, processing level, geometry, time, calibration/quality review and fixed interpretation | One RTC item processed; independent review and event reference missing |
| Copernicus Sentinel-2 | Optical surface-water context | Level-2A item, scene-quality mask, time, geometry, fixed water-index method and review | One L2A item processed; independent review and event reference missing |

NASA describes IMERG as a half-hourly precipitation product with Early, Late
and Final runs that have different latency and quality properties [6].
Copernicus defines Sentinel-1 GRD as detected, multilooked radar data and
Sentinel-2 Level-2A as atmospherically corrected surface reflectance with scene
classification [7,8]. Those product definitions do not validate HydroShield's
event interpretation.

### 3.1 Evidence coverage

The dashboard uses one technical indicator:

**C_evidence = N_pass / N_expected**

where:

- **N_pass** is the number of expected event-layer observations that pass the
  declared time, quality and provenance checks; and
- **N_expected** is the total number of observations required by the frozen
  event-layer specification.

Every report must show the numerator, denominator and missing or failed layers.
A score is not a probability of flooding, a contamination score or a climate
impact measure.

The current three-layer set is provisional. Under the strict acceptance rule,
the present bounded package is **0/3 accepted**: GPM pixels are absent, and the
two processed Sentinel layers still lack independent quality review and an
event reference. The report may separately state that two provisional source
items were processed, but it must not count them as accepted observations. No
pass threshold is set. A threshold may be considered only after the
event-layer specification and review protocol are documented.

## 4. Critical literature synthesis

Bentivoglio et al. review 58 deep-learning flood-mapping studies and identify
generalisation to unseen events and explicit uncertainty treatment as major
open problems [9]. Mason et al. show that urban radar mapping can benefit from
change detection while remaining vulnerable to shadow, smooth surfaces and
built-environment effects [10]. Amitrano et al. demonstrate rapid unsupervised
processing of Sentinel-1 GRD data, but their method and case results do not
supply a universal threshold for HydroShield [11]. SEN12-FLOOD demonstrates the
value of paired radar and multispectral data for research, while also
illustrating that a dataset is not the same as target-event ground truth [12].

This synthesis supports a restrained current method: preserve source identity,
use simple documented rainfall, change and water-extent calculations where
justified, expose missing evidence and do not train a new flood model. Training
now would require event-level ground truth, geographically independent
holdouts, uncertainty calibration and comparison with operational products.
Kuro Siwo is relevant as a future multi-event benchmark direction, not as
evidence that HydroShield has trained or generalised a model [13].

Copernicus Global Flood Monitoring provides an operational comparison point
based on an ensemble of Sentinel-1 flood-detection algorithms [14]. HydroShield
must not relabel a local exploratory output as equivalent to that service.

## 5. Dashboard information contract

Each executive view must show:

- event name, area, time window and source-product revisions;
- the evidence-coverage numerator and denominator;
- each missing or failed layer and the reason;
- unresolved customer, data, method and governance assumptions;
- permitted claims and prohibited claims;
- the four available governance decisions; and
- the revision, code version and evidence receipt used to create the view.

The map remains deferred. A simulated flood map or synthetic layer must not be
presented as an observation. An interactive geographic view becomes eligible
only after traceable GPM pixels, independently reviewed Sentinel evidence and a
frozen event-layer protocol exist.

## 6. Product and data boundary

### In scope now

- NASA GPM and Copernicus Sentinel-1/2 public products;
- documented rainfall accumulation, quality-masked surface-water context and
  change calculations;
- source, time, area, processing, quality and provenance records;
- missing-data and claim-limit reporting; and
- executive research decisions.

### Excluded now

- utility, laboratory, SCADA, camera and incident records;
- drinking-water contamination or potability inference;
- flood forecasts, public warnings and emergency dispatch;
- treatment recommendations or plant control;
- custom deep-learning flood-model training; and
- claims of water protected, illness avoided or service hours preserved.

EPA's water and healthcare/public-health coordination paper supports the need
for human-led preparedness and communication [15]. It is an international
governance and dependency reference only. It does not define Thai or Brazilian
law, thresholds, authority or emergency procedures.

### 6.1 Optional agent-review boundary

The executive dashboard does not need an autonomous agent. Its event-layer
checks, evidence-coverage calculation and claim limits remain deterministic.
HydroShield uses Gemini only as an optional critic of aggregate pre-training
receipts in a separate, disabled-by-default review worker. The critic receives
no raw utility data and no tools. It may add `HOLD`, `ESCALATE` or
`NO_NEW_BLOCKER`; it cannot approve training, publish a result or affect an
operational decision.

Google's Gen AI SDK and Agent Development Kit documentation support a separate
provider client, graph-oriented review and trajectory evaluation [16,17]. The
MCP specification supports typed tool boundaries, not factual truth or
operating-system isolation [18]. Research on agent evaluation supports checking
the task result, tool path, cost and failure cases rather than treating a fluent
demonstration as proof [19]. These are engineering design sources. They do not
show that an agent improves HydroShield or that the product has customer value.

## 7. Future customer and outcome study

A later phase may test whether a real organisation wants a separate authorised
workflow. It must begin with named-role interviews, the current workaround and
a willing sponsor. Any operational data-access study must have its own legal,
security, retention and safety design; it is not an extension of the public
dashboard by default.

No operational baseline exists. If a real utility or responsible public entity
authorises a pilot, the team must first record a seasonally comparable current
workflow and freeze:

- anomaly-onset timestamp;
- authenticated acknowledgement event;
- eligible station-day;
- one false-review episode; and
- independent adjudication.

The two strongest future outcome indicators are:

1. median time from anomaly onset to operator acknowledgement, in minutes; and
2. false review cases per eligible station-day.

Both are **future authorised pilot indicators - not yet measured**.

A credible study should use the same frozen incident cases in the current
workflow and the authorised HydroShield view, counterbalance order where
practical, and retain all unacknowledged and unresolved cases. The paired
case-level difference is `d_i = T_current,i - T_HydroShield,i`; its median may
be reported only after a real entity authorises the participants, data,
definitions and adjudication.

## 8. Release and stop rules

The MVP remains “not yet operational.” Stop or hold the next phase when:

- source, timestamp or processing provenance cannot be verified;
- an expected satellite layer is absent or fails its documented quality check;
- a claim requires excluded utility, laboratory, SCADA or incident data;
- customer discovery does not confirm a real decision problem and willing
  participant; or
- legal, privacy or safety questions remain unresolved before data access.

Independent review is required before any public claim moves beyond research
pipeline execution.

## 9. Conclusion

The current HydroShield contribution is an evidence-governance specification
and a traceable public-satellite pipeline, not a flood-warning or drinking-water
decision system. Its immediate value proposition is testable: executives may
find it easier to decide whether the research should continue when evidence,
missing inputs and claim limits appear together. That desirability claim is
still an assumption. The next technical step is to retrieve traceable GPM
pixels and complete independent Sentinel review; the next product step is a
real conversation with a specific executive role.

## References

1. NASA Earth Observatory. “Floodwaters Overwhelm Thailand.” 9 October 2026. https://science.nasa.gov/earth/earth-observatory/floodwaters-overwhelm-thailand/
2. J. Parrish. “Bangkok declared a ‘disaster zone’ after flooding, as rainstorms shift direction.” The Guardian, 28 September 2026. Secondary event context. https://www.theguardian.com/environment/2026/sep/28/thai-rain-shift-north-westwards-bangkok-declared-disaster-zone
3. J. C. Carrasco. “Brazil is reeling from catastrophic floods.” The Guardian, 10 May 2024. Secondary event context. https://www.theguardian.com/global-development/article/2024/may/10/brazil-is-reeling-from-catastrophic-floods-what-went-wrong-and-what-does-the-future-hold
4. United Nations. Goal 6: Clean Water and Sanitation. https://sdgs.un.org/goals/goal6
5. United Nations. Goal 13: Climate Action. https://sdgs.un.org/goals/goal13
6. NASA Global Precipitation Measurement Mission. IMERG. https://gpm.nasa.gov/data/imerg
7. Copernicus Data Space Ecosystem. Sentinel-1 documentation. https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html
8. Copernicus Data Space Ecosystem. Sentinel-2 documentation. https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html
9. R. Bentivoglio, E. Isufi, S. N. Jonkman and R. Taormina. “Deep learning methods for flood mapping: a review of existing applications and future research directions.” Hydrology and Earth System Sciences, 26, 4345-4378, 2022. https://doi.org/10.5194/hess-26-4345-2022
10. D. C. Mason et al. “A Change Detection Approach to Flood Mapping in Urban Areas Using TerraSAR-X.” IEEE Transactions on Geoscience and Remote Sensing, 51(4), 2417-2430, 2013. https://doi.org/10.1109/TGRS.2012.2210901
11. D. Amitrano et al. “Unsupervised Rapid Flood Mapping Using Sentinel-1 GRD SAR Images.” IEEE Transactions on Geoscience and Remote Sensing, 56(6), 3290-3299, 2018. https://doi.org/10.1109/TGRS.2018.2797536
12. C. Rambour et al. “SEN12-FLOOD: A SAR and Multispectral Dataset for Flood Detection.” IEEE DataPort, 2020. https://doi.org/10.21227/w6xz-s898
13. N. I. Bountos et al. “Kuro Siwo: 33 billion m² under the water.” NeurIPS Datasets and Benchmarks Track, 2024. https://arxiv.org/abs/2311.12056
14. Copernicus Emergency Management Service. About GloFAS and Global Flood Monitoring. https://global-flood.emergency.copernicus.eu/general-information/about-glofas
15. U.S. EPA. A Critical Connection: The Water and Healthcare/Public Health Sectors, 2022. International governance reference only. https://www.epa.gov/system/files/documents/2022-10/221024_WaterHealth_508c.pdf
16. Google. Gen AI SDK libraries. https://aistudio.google.com/docs/libraries
17. Google. Agent Development Kit and evaluation guidance. https://adk.dev/ and https://adk.dev/evaluate/
18. Model Context Protocol. Specification, 25 November 2025. https://modelcontextprotocol.io/specification/2025-11-25
19. “A Survey on the Evaluation of Large Language Model-based Agents.” 2025. https://arxiv.org/abs/2503.16416
