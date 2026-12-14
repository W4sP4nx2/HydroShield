# HydroShield journey and next decisions

The next decision is whether one independent reviewer can reproduce the Itajaí–Blumenau public evidence and explain what further validation is worth funding. The current demo also rehearses one future utility workflow with synthetic water, wastewater and passive OT cases. Its handoff and pilot comparison give the team a way to design a study before it obtains target records.

## What the product consumes and who uses it

| Input | Current evidence | Consumer and decision |
| --- | --- | --- |
| Copernicus Sentinel-1 RTC through public STAC | VV/VH gamma-naught, clipped and aligned to the analysis grid. 283,810 valid VV pixels on 9 September 2023. No calibrated radar water threshold. | Climate-evidence lead checks scene, geometry and quality. Executive reviewer uses coverage and limitations to decide whether to fund more validation. |
| Copernicus Sentinel-2 L2A through public STAC | Green, NIR, SWIR and scene classification. Apply scale/offset, align bands and mask invalid classes, then calculate NDWI and MNDWI. 283,305 of 283,810 pixels passed filtering on 16 September 2023. | Same reviewers. The date gap is material to any optical-versus-radar interpretation. |
| NASA GPM IMERG Final V07 through CMR and the image service | Match half-hour source records to numeric slices. The sum of rate × 0.5 h is 1.675 mm from 48 of 48 intervals at one native 0.1° cell on 9 September 2023 UTC. | Climate-evidence lead checks units, interval completeness and spatial representativeness. The executive sees one-cell historical context. |
| MaSTr1325 near-surface RGB images and masks | 1,325 audited pairs. The later 22-group, 63-frame duplicate decision and exact refreeze are the active data gate. | Data steward and ML engineer use the accepted groups for a controlled camera segmentation experiment, then an independent reviewer evaluates the locked candidate. |
| Raw intake, drinking water, wastewater and lab results | Synthetic review records in the demo. An authorized first water study would use one intake site and one frozen turbidity rule with sample point, clocks, units, methods and quality. | Duty operator acknowledges. Quality analyst interprets qualified lab evidence. Utility manager owns the study value decision. |
| Passive OT feed-health and referral records | Synthetic feed and review demonstration. | OT lead adjudicates defensive evidence separately from the water case. IT/OT security owns the data boundary. |

The executive sponsor is the current proposed buyer of a **validation package**. The operator and analyst are future daily users. The utility data owner and IT/OT security lead gate access. Residents are possible downstream beneficiaries. The prospective business model is a scoped evidence and validation service delivered through review packs and a read-only workspace. Test funding route and willingness to pay explicitly. Budget maintenance, analyst time, independent review, compute and provider use. Candidate partners are the utility operations team, data steward, independent lab or climate reviewer, and security owner. Treat shared reproducibility work as a potential cost reduction and record who benefits and who bears the workload. [Circular Business Model Canvas](https://content.ellenmacarthurfoundation.org/m/785928ba1d18ca17/original/Business-model-canvas-worksheet.pdf#page=2)

## Innovation flow and delivery order

This is the delivery view of [Figure A and Figure B](../../DIAGRAMS.md#figure-a-narrow-mvp-decision-checkpoints). The demand gate and evidence gate both have to pass before an investment or field claim.

```mermaid
flowchart TD
    accTitle: HydroShield decisions from opportunity through proof
    accDescr: A narrow intake opportunity leads to a problem-evidence gate. Public satellite receipts and synthetic replay build technical readiness in parallel. Demand and authority must pass before a target baseline or shadow study. The camera and optional language-model experiments have their own gates. A human uses the resulting records to continue, revise, pivot or stop.
    U["Opportunity: one intake, one turbidity signal, one duty workflow"]
    S["Public satellite inputs"] --> R["Deterministic provenance and coverage receipt"]
    R --> V["Satellite view, FastAPI and read-only MCP"]
    U --> I{"Problem documented and<br/>independent readiness confirmed?"}
    V --> I
    I -- "Both pass" --> D["Demand: user, buyer,<br/>data and security owners"]
    I -- "Gap remains" --> R1["Narrow scope or repair evidence"]
    D --> G2{"Demand and written authority?"}
    G2 -- "Yes" --> B["Make the case: authorized baseline and shadow study"]
    G2 -- "No" --> R2["Keep work at research stage"]
    B --> G3{"Coverage, burden and outcome pass?"}
    G3 --> H["Human decision: continue, revise, pivot or stop"]
    M["MaSTr grouped review, CUDA and locked eval"] --> T["Target-site validation and exact release"]
    O["OpenRouter fact order vs fixed wording"] --> E["Presentation evaluation"]
    E -. "may improve readability" .-> V
```

The solid public-evidence branch ends at independent review. The demand branch begins with a defined workflow and proceeds to a bounded authorized study after both gates pass. The model branch runs in parallel through its own release. The OpenRouter branch can change the order of a brief.

| Priority | Next step and owner | Done when | If evidence is weak |
| --- | --- | --- | --- |
| P0 · Define the opportunity | Product owner picks the single review decision and schedules an internal walkthrough. Independent evidence reviewer checks the receipt, scene dates, CRS/alignment, quality filters and rainfall provenance. | One reviewer can reproduce the public package and record which evidence would change their research decision. | Repair provenance, narrow the AOI or keep the request at independent review. |
| P0 · Release the camera experiment from data review | Data steward adjudicates the 22 groups, signs the result and refreezes the manifest and ZIP. ML engineer matches project/data/authorization on Colab. | Refreeze validator passes, shape smoke passes, ten training-only images show nonzero finite gradients and water IoU ≥0.95. | Keep fitting on HOLD and resolve the failed gate. |
| P1 · Investigate demand | Product owner arranges review with a named sponsor and, after the public-readiness gate, seeks bounded utility discovery through the authorized owner. | Evidence of a recent incident, current workaround, review burden, decision authority and a realistic data route. Record a sponsor's minimum worthwhile improvement in minutes. | Narrow the problem or test audit readiness as the value proposition. |
| P1 · Compare intelligence | Agent engineer runs the same frozen packets through fixed wording, OpenRouter ordering and, separately, Gemini's no-tools blocker critic. | Scored against a rubric by reviewers, route and cost recorded, all facts and limits preserved, no authority changes. | Keep deterministic outputs when measurable improvement is absent. |
| P2 · Make the case | Utility study owner freezes the event clock, denominator, workload limits, and a written study scope before requesting the baseline and shadow records. | Compare the first qualified acknowledgement within a fixed horizon, including late, missing and pending cases. Report median, p90, coverage, false reviews and adjudicated misses. | Retain the HOLD when coverage, burden or misses worsen. A utility outcome stays Expected until measured. |

## Frontend, backend and MCP

| Surface | Behavior in this phase | Next verification |
| --- | --- | --- |
| **Indicators → Satellite** | Historical observations and explicit limits render from the generated snapshot. Layer completeness is separate from independent event validation. The standalone demo replays the snapshot locally. | Give a reviewer one task. Ask for the acquisition dates, the rainfall unit/extent and the next research decision from the screen. |
| **Indicators → Water, Cybersecurity, Pilot; Human controls** | The demo renders synthetic cases, passive feed gaps, a human-approved handoff and the CSV. The published pilot fixture is HOLD despite a 30 to 18 min timely median. Timely coverage fell from 8/8 to 4/8. | Verify no-hint navigation separately from field effectiveness. Authorize baseline ingestion before testing a real pilot. |
| **FastAPI** | `GET /v1/research/satellite-context` uses `system:read` and a configured file plus SHA-256 pin. A missing or changed receipt returns 503. Operational readiness remains tied to its own release. | Compare the checked API body to the browser replay and exercise missing and modified evidence. |
| **HydroShield MCP** | `hydroshield_get_public_satellite_context` reads that same loopback endpoint. The existing readiness, scope-bounded SOP search and review lookup are read tools. Proposals are bounded local records. Commits require a separately approved exact record. | Replay an authorized read and a denied read. Keep approval with the human. |
| **Developer MCPs** | Docs MCP can help verify SDK behavior. It supplies reference material. | Keep source lookup and developer experiments outside the operational review and camera run. |

Code, config, synthetic records and the portable public projection live in `~/Desktop/HydroShield`. Original public clips, indexed measurements and their source/cleaning receipts live under `~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1`. Controlled camera data and run inputs stay under `HydroShield-data`. The public projection contains facts and digests and should be refreshed as a pair with the browser snapshot.

```sh
cd ~/Desktop/HydroShield
PYTHONPATH=src .venv/bin/python -m hydroshield.satellite_receipt \
  ~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1 \
  configs/public_satellite_context.json \
  --browser-js frontend/demo/satellite-receipt.js
```

Use the [full dashboard build command](../INTAKE_REHEARSAL.md#build-and-inspect-the-product) to embed the verified receipts in both desktop bundles.

The command prints the SHA-256 of the public JSON. For local FastAPI set `HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT` to the reviewed file and `HYDROSHIELD_PUBLIC_SATELLITE_SHA256` to the reviewed digest before starting the application with a local system-read principal. Current public digest is `2cd08885620f5c8c844e143b0bcb36683c1b6466018666bc43180899aca7ac46`. The [source and math contract](../ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md) defines what is measured. [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

## Model and intelligence assumptions

- **Camera learnability.** Reviewed RGB and masks are valid across independent groups. Keep groups intact across train, calibration and locked test. The baseline maps labels 0/2 to background, 1 to water and 4/255 to ignore. First prove 512 × 512 paired input and gradients, fit SegFormer-B0 with cross-entropy plus Dice, select on calibration Boundary F1 at 3 px, verify ONNX parity, then benchmark the locked candidate. Show dry-frame false water, boundary misses and abstention by target site/camera/event, and measure latency and RSS on the named device. Add trained output to the demo only after authorized target-site validation and exact release approval. [Vision decision](../ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md)
- **Satellite contribution.** Independent comparison of the same case with context visible and hidden must show whether reviewers identify a real evidence gap or route it better. Current 3 of 3 is three configured layers present. It measures coverage of one historical package.
- **OpenRouter building blocks.** The `--fact-order` option sends one built-in synthetic packet with an enum schema, an explicit model/provider and fallback disabled. It requires supported parameters, ZDR and denied data collection. Pydantic verifies the source and allowed ordering. The renderer always includes both frozen facts. Optional cache keys bind the full request. The existing smoke mode still supports a one-sentence generative test. Compare fact-order suggestions to deterministic missing-first wording with paired reviewer trials before extending to approved public receipts. Measure correct next action, limits found, time, fees, latency and rejects. Leave the fixed view available on any error. [Structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs) · [Routing](https://openrouter.ai/docs/guides/routing/provider-selection) · [Retention controls](https://openrouter.ai/docs/guides/features/zdr)
- **Decision authority.** Typed Python derives facts, gate results and revision-bound receipts. LangGraph and ADK replay the same checks locally. Gemini may surface an extra hold or escalation on approved aggregates. OpenRouter orders presentation. A named person decides whether to fund validation, acknowledge a case, approve a handoff or accept a release.

## Team discussion and working priorities

**Opening prompt.** “For one recent intake review, what decision took too long, who was responsible, and what evidence were they waiting for? Which new fact would have changed your decision?” Invite a counterexample where the current workflow was already quick. Ask the manager what improvement in acknowledgement minutes would make a test worth funding. Until a manager answers, the target is open. Use a synthetic case in the internal workshop. For later authorized discovery, ask permission to take notes, use existing records where possible, invite correction of your interpretation, and share the agreed summary. [MIT D-Lab Lean Research Field Guide](https://d-lab.mit.edu/sites/default/files/inline-files/Lean%20Research%20Field%20Guide%20w%20links%20July%2022%202019%20pages.pdf#page=9)

| Time | Discussion | Record |
| --- | --- | --- |
| 5 min | Agree the user, decision and current workaround. | One sentence and one counterexample. |
| 10 min | Review the public receipt and remove one layer in the discussion. Ask what changes in the decision. | Unsupported assumptions and one named evidence owner. |
| 10 min | Compare a held synthetic pilot result and the path to the authorized cohort. | The gate that would change next and the needed evidence. |
| 5 min | Choose one step to finish and one to defer. | Owner, next decision, artifact, check, and review date. |

**Ideas to test.**

- **Evidence gaps brief.** Ask a reviewer to name the missing prerequisite from a short handoff packet, then compare the answer against the same evidence in the current view. Use minutes and correctness to judge whether the brief is worth keeping.
- **Storm-period evidence continuity.** Replay a late lab result, a missing satellite observation and a passive OT export gap. Ask reviewers to identify which team should respond in each case. Require correct routing and visible abstention when evidence is missing.
- **Data-readiness review pack.** If time savings fail, test whether a water or resilience team would pay for a reproducible audit of provenance, coverage and review burden. The reusable output is the receipt and independent review, with transparent operating costs.
- **Municipal waste partner question.** Ask a municipality whether storm-related solid-waste and drainage evidence has an owner and a separate decision. Prevention and reuse are distinct upstream levers. Test the partner need before adding a data feed. The supplied outlook concerns municipal solid waste, and the current demo contains water and wastewater evidence. [UNEP Global Waste Management Outlook 2024, Table 3](https://wedocs.unep.org/server/api/core/bitstreams/daa56f4d-2479-4e10-88c6-4d65da463299/content#page=13)

The work that changed decisions so far was narrow. Sampling the native IMERG cell turned rainfall from a catalogue entry into a verified quantitative context layer. Including all eligible cases exposed why the synthetic pilot stayed on HOLD despite its faster median. In the local review comparison Python, LangGraph and ADK produced the same fixture decisions. Those results support testing source gaps and operator value before adding orchestration complexity.

At the weekly review, record time spent, the assumption tested, the evidence produced and the decision changed. Compare duplicate adjudication, independent receipt reproduction, operator-task observation and provider experimentation by the decisions they enabled. Give the next available block of time to the active gate with a named reviewer and a falsifiable result.
