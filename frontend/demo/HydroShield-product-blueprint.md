# HydroShield product blueprint

[Open the interactive product demo](HydroShield-product-demo.html)

The compact demo has three primary destinations. Indicators holds water,
passive cybersecurity, pilot, and satellite evidence. Human controls
contains the case queue, simulated handoff and governance profile. Technical
settings contains provider roles, the local framework comparison, the API
playground, demo credentials and usage.

## Water workflow revision

The intended users are duty operators and water-quality analysts. Start with
deterministic intake review at one authorized site. The **Water evidence** view
keeps raw intake, finished drinking water and wastewater/outfall measurements
separate. It carries distinct evidence holds for pending laboratory verification
and stale results. The **Cybersecurity** view tracks passive feed freshness,
visibility gaps and referral to the OT lead. NIST Controls remains the separate
risk profile.

The **Pilot outcomes** view compares fixed-horizon baseline and pilot cohorts.
A 40% faster median in the synthetic example still produces HOLD because
coverage drops, p90 is slower, and false reviews and missed incidents increase.
The comparison tests the 25% acknowledgement hypothesis alongside the coverage,
tail, missed-event and workload checks. The pilot measurement protocol is in
`docs/thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md`.

## Product direction

HydroShield brings two kinds of evidence into one human review workspace.
Physical flood monitoring looks for persistent change in field IoT readings.
Defensive SCADA monitoring reviews aggregated authentication anomalies.
Automation flags observations, explains which checks ran, and prepares a
referral. The approved demo scope records one explicit human-approved handoff
to a qualified field or OT reviewer. The demo uses synthetic cases and
records the handoff locally.

### Demo in two minutes

The queue starts with two detected fixture signals, two awaiting review,
zero approved handoffs and zero interventions. Each recorded approval changes
the review and handoff counters. A referral stays in the current browser
session. Physical and defensive OT signals retain separate thresholds and
evidence. The globe has no role in triggering either one.

1. Open a **Flood IoT** case. Inspect the observation window, valid-reading
   count and persistence check. The exercise rule requires two consecutive 5-minute values at or above
   2.40 m. Missing or invalid samples hold the case.
2. Open a **Defensive SCADA** case. Review the aggregated signal, window and
   evidence limitations. The exercise rule requires six or more denied authentications in each of
   two consecutive 5-minute bins. A match goes to OT review for benign and security explanations.
3. Inspect the specialists’ findings, enter a reviewer name and explicitly
   approve a mock handoff to the appropriate qualified reviewer. Open the globe
   separately for public observation dates, provenance and coverage.
4. Try an API fixture, then open usage and NIST Controls to inspect the
   request result and the controls required for a real pilot.

| Indicator | Demo evidence | Measurement after authorization |
| --- | --- | --- |
| Physical review | Synthetic water-level readings, time window, valid samples and persistence | Report time to qualified acknowledgement, false reviews per pre-registered eligible station-day, missed cases and acknowledgement coverage. |
| Defensive OT review | Synthetic aggregated authentication signal and analyst review state | Independently adjudicate suspicious, benign and unresolved review cases. Report precision, false review burden and missed adjudicated incidents with denominators. |
| Public satellite context | **3/3** expected layers present near Blumenau. **1.675 mm** from **48/48** half-hours on **9 Sep 2023 UTC**, one **0.1°** GPM IMERG cell. | Source availability in one public walkthrough. Sentinel-1 was acquired on 9 Sep and Sentinel-2 on 16 Sep. Co-temporal extent and event validation remain pending. |
| Vision research | **HOLD** for SegFormer-B0. Review of 22 duplicate groups covering 63 MaSTr1325 frames remains open. | Controlled camera training and held-out evaluation have their own gates. |

## Product demo sequence

![Sequence of synthetic Flood IoT and SCADA triage through human handoff. Text description follows.](HydroShield-demo-sequence.png)

### Product sequence text description

1. The operator selects a synthetic case. The app reads the declared fixture window and quality flags.
2. The intake, detection, context and policy reviewers check the evidence. A matching rule opens human review. Other outcomes are no match or evidence hold.
3. A supervisor enters their name and explicitly approves the handoff. The browser records the destination role locally. The separate globe view shows public sources, dates and coverage.

<details>
<summary>Editable Mermaid source</summary>

```mermaid
sequenceDiagram
    accTitle: HydroShield product demo sequence
    accDescr: A synthetic case passes through deterministic checks and may be referred with a named human’s approval. The public globe provides separate context.
    autonumber
    actor O as Operator or supervisor
    participant D as HydroShield workspace
    participant F as Browser fixtures
    participant S as Deterministic specialists
    participant H as Qualified human reviewer
    O->>D: Select Flood IoT or Defensive SCADA
    D->>F: Read synthetic scenario and declared scope
    F-->>D: Timestamped fixture or aggregate signals
    D->>S: Run intake, detection, context and policy checks
    S-->>D: Findings, gaps and permitted route
    alt Review required
        D-->>O: Show the signal and review trace
        O->>D: Name reviewer and approve handoff
        D-->>O: Record handoff and destination role
        Note over D,H: Record stays in the browser
    else No match or evidence hold
        D-->>O: Show the condition and disable handoff
    end
    O->>D: Open public globe for source context
    D-->>O: Display evidenced layers, dates and coverage
```

</details>

## Surfaces and minimum controls

| Surface | Demo behavior and production boundary |
| --- | --- |
| Review | Two fixture types with their own evidence and dispositions. Real ingestion requires separate source contracts, authorized inventory and custody, time/quality checks, and frozen detection rules. Retain review context and a bounded referral. |
| Globe | One public study area with layer provenance and evidence limits. No site exposure or connection to operational systems. |
| API playground | Read-only browser fixtures for evidence, provenance and system status. First real integration can allowlist `GET /v1/system/status` and `GET /v1/research/runs`. `POST /v1/evidence/search` requires release readiness and exact scope. Preserve 401, 403, and 503 states. |
| API keys and roles | In-tab demo keys have one-time secret display and local revocation. Real keys use server-generated secrets revealed once, hashed verifiers, explicit permissions, expiry, rotation and audited revocation. Give analysts read/review scope. Require a named human for the approved handoff. A qualified field or OT role retains authority for any downstream intervention. |
| Usage and pricing | Count actual demo interactions locally and label the scope. Future meters count requests by environment, operation, key and status. The demo has no billing. Test a funded, scoped pilot before an institutional licence. Price and willingness to pay remain unvalidated. |
| NIST controls | A separate read-only current/target profile. **Govern, Identify, Protect and Detect** are partial. **Respond and Recover** are missing. Show evidence, gaps and targets per function and the profile revision. [NIST CSF 2.0](https://www.nist.gov/publications/nist-cybersecurity-framework-csf-20) · [Organizational profiles](https://csrc.nist.gov/pubs/sp/1301/final). |

## Where the real service connects

![Proposed authenticated evidence request and service gate. Text description follows.](HydroShield-service-sequence.png)

### Service sequence text description

1. A named reviewer requests evidence through the UI. The backend authenticates over secure transport and checks role, input, scope and release.
2. An allowed request reads from the receipt registry or scoped Qdrant and returns provenance, citations and an audit reference. A failed gate returns a blocked or unavailable response.

<details>
<summary>Editable Mermaid source</summary>

```mermaid
sequenceDiagram
    accTitle: Intended governed evidence service
    accDescr: The API checks identity, role, input, scope and release. It returns permitted evidence or a blocked state.
    actor O as Named reviewer
    participant U as Product UI
    participant A as FastAPI and Pydantic
    participant E as Receipt registry or scoped Qdrant
    O->>U: Request permitted evidence
    U->>A: Authenticate over secure transport
    A->>A: Validate role, schema, source scope and release
    alt Gates pass
        A->>E: Read the permitted evidence
        E-->>A: Provenance and citations
        A-->>U: Redacted response and audit reference
    else Gates fail
        A-->>U: Return blocked or unavailable state
    end
```

</details>

## Technical stack and delivery order

- **Demo.** Standalone HTML/CSS/JavaScript, Canvas globe with bundled
  geographic imagery, receipt-derived public data and browser-only fixtures.
- **Existing foundation.** FastAPI/Pydantic, deterministic review helpers,
  hash-verified research receipts, hashed static bearer credentials and
  release-bound local Qdrant. The frontend starter declares React,
  TypeScript and Vite.
- **First integration.** Move tested interactions to React/TypeScript/Vite.
  Keep the lightweight globe for one area. Assess MapLibre GL JS when
  tiled or multi-area data are needed. Connect the read-only routes and
  implement production identity and audit. Add optional Gemini review
  only after it improves independently adjudicated outcomes. OpenRouter
  can format approved cited context after validation.
  [MapLibre globe example](https://maplibre.org/maplibre-gl-js/docs/examples/display-a-globe-with-a-vector-map/)

## Decisions before a real pilot

| Hard question | Evidence to request | Scope decision |
| --- | --- | --- |
| Who owns flood and OT triage today? | Two named accountable roles and one recent example from each current workflow | Start with the track that has a repeatable pain point and a willing sponsor. |
| Who can approve the handoff? | Named owner, authorized data scope, approved routing and stop rules | Reviewer confirmation and one human-approved handoff. Operational intervention remains with qualified people. |
| Do reviewers act faster with acceptable workload? | A frozen eligible population, acknowledgement definition, independent adjudication and baseline | Withhold impact claims until measured. |
| Who will fund the pilot? | A named sponsor, purchasing path and evidence of willingness to pay | Use a scoped research agreement before testing prices or institutional licensing. |
| What can be cut? | Paired review with and without the globe and optional model assistance | Defer global tiles, billing, production key issuance and dual-approval screens. Live plant commands and autonomous interventions are outside this product scope. |


The first real pilot still needs a named sponsor and approved records.
The proposed first slice is one flood gauge plus qualified field-review
records. Keep passive SCADA aggregates and analyst adjudication under their
own authority and evidence contract.

## Evidence and diagram accessibility

The public indicators use `HydroShield-data/satellite/itajai_blumenau_research_aoi_v1/receipts`.
The technology and claim boundaries follow `HydroShield/docs/MVP_ARCHITECTURE.md`
and `HydroShield/configs/nist_csf_profile.yaml`. Each sequence image has a
short alternative and an adjacent visible description of the decision and
failure paths. The globe provides a plain-text description and keyboard
location controls. [W3C guidance on complex images](https://www.w3.org/WAI/tutorials/images/complex/)
