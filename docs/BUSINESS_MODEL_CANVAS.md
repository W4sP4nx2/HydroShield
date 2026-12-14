# HydroShield business model canvas

Status: current product hypothesis and review record, updated 2026-12-06  
Evidence phase: local architecture and public-data readiness proof  
Approval state: included for project review; customer, buyer and impact claims remain unvalidated  
Companion artifact: [review document](research/business_model_canvas_review_pdf.md)

## Current decision

HydroShield currently demonstrates an implemented, fixture-tested local research
architecture and a traceable open-data evidence-processing pipeline. It does
not yet demonstrate customer demand, reduced incident-review time, acceptable
operator workload, improved service continuity, water saved, contamination
prevented, revenue or climate impact.

The first future operational validation remains deliberately narrow: one
authorized drinking-water treatment site, one heavy-rainfall or flood-related
period and one site-approved raw-water turbidity rule. That rule may open a
`WATER_QUALITY_INCIDENT` for qualified human review. GPM and Sentinel records
may add availability-aware climate context, but they cannot open the case,
identify a contaminant or establish drinking-water safety. Cameras are optional
context and are not a contamination detector.

The immediate milestone is not utility deployment or sales. The team must first
complete and independently review the reproducible public benchmark,
deterministic turbidity-case replay and bounded satellite receipt. External
target-data work begins only after that public-readiness gate, written authority
and a frozen measurement protocol.

## Evidence status

| Evidence level | Supported statement | Claim ceiling |
| --- | --- | --- |
| Demonstrated | Source-specific contracts, fixture-tested case and metric paths, bounded Sentinel processing and one verified IMERG native-cell window exist. The public view and read-only API share the same receipt. | Implementation and public-data method only. |
| Prepared but blocked | Human duplicate review and the exact data refreeze are the next camera gate. Ten-image overfit, controlled training, grouped evaluation and candidate release remain pending. | Exploratory preparation only. |
| Proposed | A traceable read-only case may reduce evidence-search delay and support earlier qualified review. | Operational value is unmeasured. |
| Missing | Customer observation, confirmed buyer, utility authorization, target records, approved SOP corpus, baseline, shadow pilot and field outcomes. | No customer, revenue, climate-impact or service-resilience claim. |

## The nine building blocks

### 1. Customer segments

**Future users:** qualified duty operators, incident coordinators and
water-quality analysts at one drinking-water treatment site.

**Buyer hypothesis:** an operations, water-quality or resilience manager.

**Potential institutional funders or sponsors:** a local government water
utility, a ministry or public-health authority, or a climate-resilience NGO.
These are hypotheses only. No customer, payer, procurement route or partnership
has been confirmed.

### 2. Value propositions

- Assemble one exact-scope, traceable, read-only case from otherwise fragmented
  evidence.
- Preserve source, time, unit, revision, quality, uncertainty and conflicting
  evidence instead of hiding them.
- Centre the first future case on one site-approved raw-water turbidity rule;
  keep satellite evidence contextual.
- Support earlier human inspection, sampling or escalation without replacing
  utility procedures, laboratory confirmation or public-health authority.

The current repository demonstrates technical contracts and public-data
processing. It does not demonstrate that a utility needs, wants or will pay for
this workflow.

### 3. Channels

**Current channels:** thesis documentation, reproducible public benchmark,
supervisor review and technical demonstrations.

**Later channels, after the public-readiness gate:** authorized workflow
discovery, a bounded research agreement, co-design workshops and a read-only
shadow pilot. Public procurement is considered only after governance, safety
and field-effect evidence exist.

### 4. Customer relationships

- Co-design with operators, laboratory staff, data owners and IT/OT security.
- Transparent case records with direct source references and visible
  uncertainty.
- Read-only shadow evaluation before any operational consideration.
- Maintain a future authorized contact and responsibility matrix covering the
  utility, health surveillance, laboratory, Civil Defense and CIATox/SC.
- Use tabletop exercises and after-action reviews to test evidence handoffs,
  water-use-advisory escalation and resource requests without granting
  HydroShield command authority.
- Training, support and periodic safety and evidence review.
- Named human ownership of sampling, treatment, escalation and public
  communication decisions.

This relationship model is proposed and has not been observed with a customer.

### 5. Revenue streams

Possible models to test later are:

- a funded research or shadow pilot;
- an institutional licence with maintenance and support; or
- a government or NGO climate-resilience programme.

No price, willingness to pay, procurement route, licence model or revenue has
been validated. Funding interest must not be reported as a purchasing decision.

### 6. Key resources

**Current public-research resources:**

- NASA GPM: 48 verified half-hour observations for one native 0.1° cell,
  with 1.675 mm accumulated on 9 September 2023 UTC;
- Copernicus: one processed Sentinel-1 RTC item and one processed Sentinel-2
  L2A item with derived optical indices;
- source manifests, code, tests, cleaning/equation receipts and an 8 GB Mac
  research target; and
- an external MaSTr1325 image/mask bundle and authorised experiment contract,
  with no training run or model output yet.

[Current journey, priorities and workshop agenda](strategy/HYDROSHIELD_JOURNEY.md)

**Required before public evidence can be independently accepted:**

- a frozen event-layer definition, denominator, acceptance rule and case-count
  protocol;
- authorised GPM pixels and rainfall accumulation/gap receipts;
- independent Sentinel scene, alignment, mask/threshold and event-reference
  review; and
- named-role customer evidence showing which executive decision the view must
  improve.

**Required before a future utility study:** written utility authorization and a
minimum-source list; bounded raw-water turbidity, sensor-health and operational
records; source dictionaries, hashes, units, clocks and quality codes; approved
exact-scope procedures and a governed RAG corpus; named reviewers and eligible
station-days; and a frozen baseline, workload budget and independent
adjudication plan.

The resource-to-value boundary and current gaps are detailed in
[ADR-008](ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md),
[ADR-009](ADR-009-CLIMATE-ACTION-MEASUREMENT.md), and
[DIAGRAMS Figure H3](../DIAGRAMS.md#figure-h3-current-research-and-future-operator-path).

### 7. Key activities

**Current work:**

- resolve dataset and checkpoint rights, provenance and allowed use;
- verify the current public-vision inputs in one authorized runtime;
- run the ten-image overfit gate before full exploratory training;
- freeze grouped splits and prevent train, calibration and test leakage;
- reproduce the deterministic turbidity case and both product metrics;
- complete bounded satellite provenance, cleaning and equation receipts; and
- preserve negative and stopped results rather than expanding complexity.

**Later work:**

- observe the customer workflow and separate user, buyer, data owner and safety
  authority;
- revise requirements from recorded evidence;
- audit authorized target data and freeze the measurement charter;
- collect a comparable baseline and run a read-only shadow study; and
- decide whether to continue, narrow, pivot or stop.

### 8. Key partners

**Current:** project owner, university supervision and open-data providers.

**Future hypotheses:** one participating water utility, an approved laboratory,
a utility data custodian, IT/OT security, an operations or water-quality owner,
municipal and state Vigiagua/health-surveillance teams, Santa Catarina Civil
Defense or the locally designated incident-command structure, CIATox/SC,
healthcare-facility representatives, an independent water-quality researcher
and possibly an NGO funder.

These organizations and roles are prospective. The document does not imply
endorsement, authorization or participation.

### 9. Cost structure

Expected cost categories include customer discovery, research governance,
legal and data authorization, security, data engineering, annotation and
adjudication, compute, local deployment, audit storage, training, maintenance,
recovery testing and independent pilot evaluation. Amounts and full lifecycle
cost remain unknown and must be measured rather than guessed.

## Who is key

| Role | Decision or responsibility | Current status |
| --- | --- | --- |
| Qualified duty operator or water-quality analyst | Future daily user; acknowledges and disposes a case while retaining operational authority. | Hypothesized, not observed. |
| Operations, water-quality or resilience manager | Potential buyer and pilot sponsor; defines acceptable value and review burden. | Buyer hypothesis only. |
| Laboratory and public-health authority | Confirm hazards using approved methods and retain public-health authority. | Safety boundary, not a current partnership. |
| Data custodian and IT/OT security owner | Authorize minimum records, access, retention, audit and deletion. | Required before target-data work. |
| HydroShield measurement lead and data steward | Freeze definitions, denominators, revisions and evaluation receipts. | Internal roles must be named before collection. |
| Independent water-quality researcher | Review event onset, disposition and comparison validity. | Future evaluation role, not confirmed. |

## Emergency coordination relationship layer

This is a **future preparedness hypothesis**, not a current partnership or
HydroShield feature claim. It adapts the coordination pattern in the U.S. EPA
guide [*A Critical Connection*](https://www.epa.gov/waterresilience/explore-critical-connection-water-and-healthcarepublic-health-sectors-guide)
to the Brazilian and Santa Catarina context. U.S. EPA and FEMA material is a
method reference only; it does not define Brazilian law, authority, advisory
rules or incident command.

| Partner role | Preparedness contribution | HydroShield boundary |
| --- | --- | --- |
| Water utility incident lead | Owns the operational case, validates plant context and decides whether to inspect, sample or escalate. | HydroShield records evidence and acknowledgement; it does not direct operations. |
| Municipal/state Vigiagua and health surveillance | Applies Brazilian drinking-water surveillance responsibilities and coordinates public-health review. | Only the authorized authority interprets regulatory or public-health significance. |
| Approved laboratory or LACEN pathway | Performs method-specific confirmatory analysis and preserves sample provenance. | A model, camera, satellite layer or turbidity rule cannot replace confirmation. |
| Civil Defense and the locally designated SCO/SCI structure | Coordinates emergency resources, alternate water support and multi-agency information flow. | HydroShield does not activate, command or replace the incident-management structure. |
| CIATox/SC | Provides specialist toxicology information for health services and the public when exposure is suspected. | HydroShield does not diagnose poisoning or provide treatment advice. |
| Healthcare facilities | Report service dependencies, water interruption impacts and clinical concerns through authorized channels. | No patient-level data enters the research case without a separate lawful purpose and approval. |
| Authorized advisory and communications owner | Issues, updates and withdraws drinking-water or water-use messages. | HydroShield may provide cited evidence; it cannot publish an advisory. |

### Preparedness actions to test later

1. Freeze day-to-day and emergency contacts, alternates, hours and escalation
   routes under an approved utility procedure.
2. Map who owns operational decisions, confirmatory testing, exposure advice,
   incident coordination, alternate water and public communication.
3. Run a bounded tabletop exercise using the applicable Brazilian/Santa
   Catarina incident structure; treat FEMA ICS as comparative training material.
4. Test a water-use-advisory evidence handoff without sending a real advisory.
5. Record resource requests, conflicting evidence, acknowledgement, decisions
   and after-action changes as separate events.
6. Keep an offline manual procedure available when HydroShield, Qdrant, Ollama,
   connectivity or power is unavailable.

The full source and scope note is in the
[emergency coordination reference](EMERGENCY_COORDINATION_REFERENCE.md).

## Assumption and validation order

| Order | Assumption | Evidence required to pass |
| --- | --- | --- |
| 1 - Current readiness | The public benchmark and deterministic replay are reproducible with permitted data, frozen contracts, honest missingness and no split leakage. | Versioned manifests, rights decision, grouped holdout, executable run, tests and reproducible receipts. |
| 2 - Customer desirability | A qualified reviewer has a material evidence-reconciliation problem and will use the bounded read-only case within normal procedures. | Observed workflow, task completion, structured feedback and willingness to enter an authorized shadow study. |
| 3 - Permission and feasibility | A data owner can lawfully supply the minimum traceable records, and they can be aligned without hiding semantic conflicts. | Written scope, bounded sample, dictionary, hashes, access approval and passed intake audit. |
| 4 - Measurement validity | Onset, authenticated acknowledgement, one review episode and eligible station-days can be frozen before results are seen. | Signed charter, baseline table, denominator audit, missingness report and adjudication plan. |
| 5 - Viability | Measured workflow benefit is worth onboarding, security, storage, maintenance and review burden to a named budget owner. | Full-cost record and explicit budget-owner decision after a bounded study. |

The customer assumption is a critical product risk, but the project-owner rule
keeps direct target-utility work behind the public-readiness gate. Model work
must not be used to avoid the customer question; customer outreach must not be
used to bypass incomplete public evidence.

## Direction and decision path

**Short alternative:** finish the reproducible public proof first. If it passes,
test whether a real utility workflow problem exists. If customer, permission or
measurement evidence fails, narrow, pivot or stop instead of adding model
complexity.

```mermaid
flowchart LR
    accTitle: HydroShield technical and customer validation sequence
    accDescr: HydroShield first completes the reproducible public benchmark, deterministic turbidity replay and bounded satellite audit. The project owner reviews that evidence. A passing public-readiness gate allows authorized customer discovery. If a utility confirms a material problem, the project requests a minimum traceable dataset, freezes a baseline and runs a read-only shadow study. Any failed authority, semantic, safety, workload or evidence gate causes the project to narrow, pivot or stop. Climate and customer claims remain unsupported until their respective evidence exists.

    PUBLIC["Public benchmark + deterministic replay"] --> REVIEW["Owner evidence review"]
    REVIEW -->|Fails| STOP["Repair, narrow or stop"]
    REVIEW -->|Passes| DISCOVERY["Authorized workflow discovery"]
    DISCOVERY -->|No material problem| PIVOT["Pivot or stop product direction"]
    DISCOVERY -->|Problem confirmed| AUTH["Written data authority + bounded intake"]
    AUTH -->|Fails| STOP
    AUTH -->|Passes| BASELINE["Freeze definitions + collect baseline"]
    BASELINE --> SHADOW["Read-only shadow study"]
    SHADOW --> DECIDE["Continue, revise, narrow or stop"]
```

**Long description.** The sequence separates technical readiness from customer
and field validation. The current branch ends at owner review of the public
benchmark, deterministic turbidity replay and bounded satellite evidence. A
failed public gate returns the project to evidence repair or scope reduction. A
passing gate permits authorized discovery of the real operator workflow. If no
material problem exists, the product direction is revised or stopped. If the
problem is confirmed, written authority and a bounded source audit must pass
before any baseline. A later shadow study measures acknowledgement time and
review burden without granting HydroShield plant-control or public-health
authority.

## Climate-action and drinking-water contribution

HydroShield's intended climate contribution is adaptation, not emissions
reduction:

heavy rainfall or flooding -> credible raw-water turbidity anomaly -> traceable
read-only case with optional satellite context -> authenticated operator
acknowledgement -> human inspection, sampling or escalation -> possible service-
resilience benefit.

Only the public-data and software steps exist now. The project aligns in
principle with SDG 6, Clean Water and Sanitation, and SDG 13, Climate Action.
Alignment is not evidence of achieved impact.

| Measurement field | Current contract |
| --- | --- |
| Primary proposed outcome | Minutes from frozen anomaly onset to first authenticated acknowledgement; report median, p90 and coverage. |
| Workload and safety outcome | False review episodes per 100 eligible station-days; also report missed events and total review burden. |
| Baseline | Not available and must never be recorded as zero. |
| Baseline collection | After public readiness and written authority, freeze definitions and source classes, audit a bounded sample and collect a pre-registered comparable period. |
| Current climate claim | No numerical climate benefit is demonstrated. No protected litres, avoided illness or preserved uptime may be claimed. |
| Future attribution | A resilience claim requires a case-linked changed action and an independently observable service outcome. |

### Baseline and one primary metric

Without HydroShield, operators use the current process and search separate
sensor, laboratory, camera and procedure records before acknowledging a
possible incident. The future study must record that process first.

The primary metric is **median minutes from the recorded start of the anomaly
to the first time-stamped acknowledgement by a named operator**. No baseline has been collected. CO2e,
diesel and waste are not suitable primary measures because HydroShield is a
climate-adaptation review tool, not an emissions or materials project.

### Customer side: blocks 1–5

| Block | Key question | HydroShield answer |
| --- | --- | --- |
| 1 · Customer segments | Who receives value, and who is the buyer? | Users are duty operators and water-quality staff at one authorised treatment site. The buyer hypothesis is the utility operations or water-quality manager. |
| 2 · Value proposition | What problem do we solve? | One read-only case reduces evidence-search work, shows missing or conflicting records and keeps decisions with qualified staff. |
| 3 · Channels | How do we reach and serve them? | Current channels are thesis review and public technical demonstrations. Later channels are authorised interviews, direct work with operators and a fixed-term read-only pilot. |
| 4 · Customer relationships | How do we win and keep trust? | Work directly with operators, provide hands-on setup, keep clear case records and review safety regularly. No self-service operational deployment. |
| 5 · Revenue streams | What might they pay for? | First test: a fixed-fee research study or read-only pilot. Later hypothesis: an annual institutional licence with support. Neither is validated. |

### Customer-discovery evidence intake

The thesis site provides a short form headed **Our Questions**. It asks for one
specific role, that role's current workaround and evidence from a real
conversation. It does not ask for a person's name, contact details, plant
identifiers or private incident records.

Responses are stored in a private site database so they remain available across
devices. The public site can submit a response but cannot list stored responses.
The Site owner reviews each record and assigns a status before using it in the
thesis. A submitted response is not customer validation by itself; follow-up
must confirm who said it, the setting, the repeated task and whether the problem
is serious enough to justify a bounded pilot.

## Architecture alignment

The canvas is executed through two high-level decisions:

| Canvas concern | Governing ADR | Alignment |
| --- | --- | --- |
| Key resources and activities | [ADR-008](ADR-008-HIGH-LEVEL-TECHNICAL-EXECUTION.md) | Authorised data, source contracts, the smallest justified detector, signed release and read-only case delivery. |
| Value proposition and climate contribution | [ADR-009](ADR-009-CLIMATE-ACTION-MEASUREMENT.md) | Faster verified review and acceptable review burden are future measured outcomes, not current claims. |
| Customer relationship | Both | Co-design, human decision authority, visible uncertainty and a read-only shadow study. |
| Revenue and buyer case | ADR-009 evidence | No willingness-to-pay or resilience value claim before a named sponsor and bounded study. |

## Non-negotiable boundaries

- No camera-only or satellite-only contamination declaration.
- No autonomous sampling, treatment, SCADA command or public communication.
- No LLM-generated operational decision; local synthesis may only format
  verified, cited and approved actions after deterministic gates.
- No target utility data without written authority, minimum-scope approval and
  traceable provenance.
- No field-effect or climate-impact claim from tests, proxy data, segmentation
  accuracy or water-index output.
- Stop when evidence becomes untraceable, cross-scope evidence appears, review
  burden exceeds the written budget or operators report unsafe confusion.

## Current review record

The canvas is aligned with the current product requirements if all of the
following remain true:

1. The one-site turbidity case, not camera-based contamination detection, is
   the first operational validation use case.
2. The public benchmark and deterministic replay remain the immediate milestone
   before utility engagement.
3. Users, buyers, funders, partners and decision authorities remain separate.
4. Customer, revenue and climate statements remain labelled as hypotheses or
   expected outcomes until measured.
5. Safety, human authority and evidence stop rules remain mandatory.

Project-owner decision: **pending review**. Update this field to `approved`,
`revise` or `rejected` with a named revision only after reviewing the canvas and
its evidence boundaries.

