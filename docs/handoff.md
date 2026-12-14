# HydroShield handoff · 6 December 2026

**Current handoff · 14 December 2026.** Use the [phase review](PROJECT_PHASE_REVIEW.md), [reproduction steps](../README.md) and [satellite evaluation](SATELLITE_EVALUATION.md). The earlier notes below describe their original milestones.

**Phase.** Synthetic product workflow verified. The supervised camera model is at the data-review gate. The utility pilot is at study design. The public Itajaí/Blumenau satellite walkthrough has its own research scope and evidence.

**Current delivery.** Open the compact demo and evidence pack (`outputs/README.md`). The demo now has Indicators, Human controls and Technical settings. Credentials and developer fixtures live under Technical settings. The water, OT and pilot views stay in Indicators. The case queue and simulated approvals live in Human controls. [PRD and critical gaps](HYDROSHIELD_PRODUCT_REQUIREMENTS.md)

**Model check.** Read the artifact and readiness audit (`outputs/HydroShield-model-readiness.md`). The upstream SegFormer weights passed byte and tensor checks. Controlled training and serving are on hold. Both exploratory LoRA adapters reproduced 40/40 on the fixed public formatter test. A variable-name baseline also reached 40/40.

**Demo exposure decision.** Wait for authorized target-site validation and release approval before adding trained SegFormer output. The current fixtures and reviewer workflow keep their roles. Model enhancement spec (`outputs/HydroShield-model-enhancement-spec.md`)

**Next research decision.** Reproduce the public satellite receipt and name the independent reviewer who can recommend targeted validation. The satellite view, pinned read-only API and loopback MCP tool use the same compact public facts. [Journey, consumer map and team discussion](strategy/HYDROSHIELD_JOURNEY.md)

**Intake rehearsal.** Synthetic turbidity, SCADA and lab data exercise a qualified case and a stale-feed hold. The duty operator acknowledges the qualified case. A duty supervisor can approve a simulated handoff to the water-quality analyst or refer the stale feed to the OT lead. [Walkthrough and verification](INTAKE_REHEARSAL.md)

## Goal and product workflow

Duty operators acknowledge incidents. Water-quality analysts verify sample evidence. An OT lead reviews cybersecurity cases. The pilot hypothesis is faster evidence review with sustained coverage and an acceptable workload. Start with one authorized site and one frozen raw-water intake turbidity rule. An approved demo handoff records the person, case and destination locally. Any real intervention requires the utility’s established authority and procedure.

```mermaid
flowchart LR
    accTitle: HydroShield product and model evidence paths
    accDescr: Scoped utility records flow into evidence gates and operator queues. Public satellite context and camera model training follow separate paths.
    A["Intake, drinking water, wastewater and passive OT records"] --> B["Typed source, scope, timestamp and quality checks"]
    B --> C["Frozen rules, evidence holds and case grouping"]
    C --> D["Water evidence queue and cybersecurity dashboard"]
    D --> E["Human acknowledgement and approved handoff"]
    E --> F["Independent cohort and pilot evaluation"]
    S["Sentinel-1/2 and IMERG"] --> T["Public research evidence view"]
    M["Reviewed MaSTr1325 image and mask bundle"] --> N["Training and evaluation gates"]
    N --> O["Locked candidate and human release review"]
```

The product path can qualify cases, expose evidence gaps and measure the human workflow before a vision model is available. An authorized pilot still needs trustworthy source timestamps, rule and site revisions, known feed coverage, qualified users and an independent account of missed incidents. Missing values and pending lab results remain visible in the review queue.

| Area | Minimum indicators and controls |
| --- | --- |
| Raw water | Intake water level, flow and turbidity. Check units, station, calibration, coverage and freshness. Hold cases that lack required evidence. |
| Finished drinking water | Process turbidity and disinfectant residual at their specified points. Track approved microbiology results and pending samples separately. The designated authority interprets them. |
| Wastewater | Effluent flow and pH, permit-linked lab results such as BOD₅, and overflow or bypass evidence where applicable. Check the applicable discharge point and interval. |
| Cybersecurity | Separate defensive dashboard for scoped passive OT exports, freshness, expected versus valid observations, anomaly evidence and referral status. The OT lead adjudicates each case. Feed loss creates a visibility gap. |

## Model, agent gates and providers

- **Satellite research.** Sentinel-1/2 scenes and one native IMERG cell provide public context for Itajaí/Blumenau. The cell has 48 of 48 half-hour observations for the selected day. The receipt class is `NON_STATISTICAL_WALKTHROUGH`. Independent event validation and an operational baseline are outstanding.
- **Supervised vision.** MaSTr1325 supplies 1,325 audited marine camera image/mask pairs. Review remains pending for 22 duplicate groups covering 63 frames. The lifecycle preflight returned `HOLD` because `POST_REVIEW_REFREEZE.json` is absent. CUDA visibility was verified on a T4. The authorized notebook run, ten-image overfit, full fit, and ONNX parity have no completion receipts.
- **Training sequence.** A data steward signs the group decisions and refreezes the manifest and ZIP. The notebook verifies project, dataset and authorization hashes. Run shape smoke and ten distinct training-group images with finite nonzero gradients and water IoU ≥ 0.95. Fit SegFormer-B0 using cross-entropy plus Dice, choose the checkpoint on calibration boundary F1 at 3 px, then verify ONNX parity and lock the candidate before held-out diagnostics and named-device benchmarking. A human accepts the exact candidate for any release. The mask contract maps raw labels 0/2 to background, 1 to water, and 4/255 to ignore.
- **Decision gates.** Pydantic validates receipt types. Six read-only reviewers check source revision, data quality and rights, equations, leakage, model risk and capabilities. A deterministic reducer checks the exact revision and evidence digest, and holds on missing, failed, duplicate or mismatched receipts. Direct Python owns the gate. LangGraph is the primary offline orchestration choice. Google ADK ran in an isolated model-free research environment. The raw IoT data replay remains a separate fixture evaluation.

| Tool | Current role and effect |
| --- | --- |
| Gemini API | Optional native structured critic of approved aggregate receipts with tools disabled. Valid `HOLD` or `ESCALATE` adds a human review interrupt. `NO_NEW_BLOCKER` preserves the deterministic result. Independent provider evaluation is pending. |
| OpenRouter | Optional presentation adapter. A fixed synthetic summary smoke has a live receipt. Scoped retrieval and presentation checks validate eligible citations and can return deterministic excerpts. |
| Gemini Decisions API and CLI tools | Decisions is a candidate for a separate shadow evaluation of calibrated scores and abstention. Gemini CLI supports development. AI Studio and the Gemini API CLI support discovery and API probes. |

In a separate authorized evaluation, compare Gemini against the local gate on independently labelled cases. Track missed and false blockers, cites, overrides, latency, and cost. Require zero unauthorized approvals or removed deterministic blockers. Evaluate OpenRouter on factual and citation fidelity, preserved numbers and limits, and fallback rate. Keep raw utility, lab and OT records in the approved environment.

## Pilot clock and decision

Start at the first time the frozen rule qualifies, using the second valid reading when persistence requires two. For a lab-only rule, use the first time the approved result and required interpretation are available. Stop at the first authenticated acknowledgement by a designated human for that case. Track opening, referral and resolution separately. Independently adjudicate eligible cases and freeze one follow-up horizon and cutoff. Late and unacknowledged cases stay in the mature denominator. Cases still within follow-up sit in a pending cohort. Count false and total reviews against registered eligible station-days and track review effort and missed incidents separately.

| Synthetic comparison | Baseline | Demo workflow |
| --- | ---: | ---: |
| Median acknowledgement among in-window cases | 30 min | 18 min |
| p90 acknowledgement among in-window cases | 48.3 min | 49.2 min |
| Three slowest in-window acknowledgements | 56, 45, 36 min | 60, 24, 12 min |
| Acknowledged by 60 minutes | 8/8 | 4/8 |
| False reviews per eligible station-day | 1/12 | 3/12 |
| Total reviews per eligible station-day | 9/12 | 9/12 |
| Independently adjudicated missed incidents | 0 | 2 |

**Pilot decision is HOLD.** The 12-minute gain meets the illustrative 25% hypothesis. Coverage fell, p90 rose, and false reviews and missed events increased. The pilot comparison uses the relative hypothesis and the guardrails. Field evaluation still requires an authorized baseline and a matched pilot cohort.

The standalone demo and CLI now use the same typed comparison result. The manager interview form and funding threshold gate were removed from the active pilot workflow.

## Files involved

Source paths are relative to `~/Desktop/HydroShield`. Restricted data and run receipts live in `~/Desktop/HydroShield-data`. Editable diagrams and previews live in `~/Desktop/Hydro-Shield/mindmap`.

| Changed or involved | What it contains |
| --- | --- |
| `docs/handoff.md`, `docs/HYDROSHIELD_PRODUCT_REQUIREMENTS.md`, `README.md`, `outputs/` | Handoff, PRD, project index, standalone demo and evaluation proof. |
| `AGENTS.md`, `docs/MVP_ARCHITECTURE.md`, `docs/ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md`, `docs/SYNTHETIC_DATA_REPLAY.md` | Current claims, training gate ownership, provider roles and replay contract. |
| `frontend/demo/{index.html,app.js,styles.css,pilot-receipt.js,framework-receipt.js,HydroShield-product-demo.html}`, `configs/nist_csf_profile.yaml` | Three product destinations, simulated approval, pilot outcomes and the measured framework receipt. |
| `backend/app/{main,schemas}.py`, `src/hydroshield/evaluation/{metrics,pilot_cohort,pilot_comparison}.py`, `src/hydroshield/cli/compare_pilot.py`, `configs/water_workflow_pilot.synthetic.json` | Fixed-horizon metrics API, independent missed-event count, and v1.2 comparison gate for the same site, case roster, station-day calendar, cutoff, rule revision and horizon. |
| `src/hydroshield/{pretraining_replay,pretraining_review,agentic_workflow,agentic_graph,agentic_review}.py`, `src/hydroshield/cli/openrouter_smoke.py`, `backend/app/rag/presentation.py` | Typed replay, provider adapters and scoped presentation. |
| `src/hydroshield/agentic_adk.py`, `src/hydroshield/cli/compare_review_frameworks.py`, `docs/notebooks/requirements-agents.txt`, `tests/test_google_adk_replay.py` | Isolated Google ADK graph, matched evaluation command, compatible dependencies and coverage. |
| `src/hydroshield/{reviewed_bundle,colab_handoff}.py`, `src/hydroshield/pipelines/{vision_lifecycle_graph,train_segformer_mvp,verify_segformer_export,evaluate_segformer_candidate}.py`, `docs/COLAB_GPU_SEGMENTATION_RUNBOOK.md` | Reviewed bundle verification through export and candidate evaluation. |
| `docs/thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md`, `tests/test_{pretraining_replay,pilot_comparison,edge_api,segformer_candidate,openrouter_smoke,rag_presentation}.py` | Protocol, synthetic cases and regression checks. |
| `HydroShield-technical-pipeline.md`, `HydroShield-review-architecture.{md,mmd,png}`, `HydroShield-mindmap.md` in the mindmap folder | System and product review diagrams with structured descriptions. |

## Review evidence

| Check | Result and evidence |
| --- | --- |
| Project regression suite | 359 passed, 3 skipped in the project environment. The isolated environment ran the graph, fixture and real ADK regression tests with 19 passed. |
| Offline Playwright | Verified three destinations, focus, mobile layouts, the passive OT route, two human approvals, local API scopes, and zero outbound HTTP requests. The Pilot results CSV button was visible at 320–1440 px and downloaded the displayed comparison by keyboard or click. |
| Framework replay | All three engines matched 21/21. Zero missed blockers, false blockers, model tool calls or unsafe training states. Provider calls and charges were zero. Run results and method (`outputs/HydroShield-agent-replay.md`). |
| Fixed-horizon fixture comparison | `HydroShield-pilot-comparison.json` records the 40% median improvement, four failed guardrails and `HOLD`. |
| Synthetic reviewer replay | `hydroshield.cli.replay_pretraining` with the checked-in fixture returned six passes, `FIXTURE_PASS` and `training_permitted=false`. |
| Camera lifecycle preflight | `hydroshield.pipelines.vision_lifecycle_graph` against the data workspace and authorization returned exit 1 and `HOLD` before any stages. It identified the missing `POST_REVIEW_REFREEZE.json`. |
| Provider evidence | `artifacts/reports/openrouter/live-verification.json` records a synthetic summary smoke. The optional Gemini critic has local tests. Provider comparison on independently labelled HydroShield cases remains pending. |

| Revision or evidence identifier | SHA-256 |
| --- | --- |
| Standalone demo revision | `09e9b14fd76c6ea7ab35343edd864734c40c6486f498780abb718926fbac2007` |
| Matched framework replay receipt | `fc603b902821e0ca9f7a0576a09278c81728e182622c87b9f54d6da423f766ae` |
| Synthetic pilot comparison report | `35110dcdd9ac71e66499eff6a69f6625b677062c5aee98862a20ba5904dcc207` |
| Synthetic IoT replay evidence manifest | `4583761338b516c3d75b8b498efe55d78b2cad46570ccc351280f78345ccca07` |
| Public satellite walkthrough evidence manifest | `50c8a8f486364c6124e9b64eda45ee2038ba84c1d1a17f9613cf04d7f1a1bfe4` |

The artifact digest identifies the standalone demo in this handoff.

## Failed gates and paths ruled out

- **Current training preflight.** The missing reviewed freeze stops execution before training stages. The earlier partial CPU checkpoint and two-file ONNX export stay on hold because split and run provenance is incomplete and the legacy mask loader mapped nonzero sky and ignore labels to water.
- **Median-only pilot decision.** The fixture shows how a faster median can result while half the eligible cases miss the acknowledgement window. Use the full mature cohort and safety guardrails.
- **One shared Gemini SDK pin.** Google ADK 2.15.1 rejected the previous joint pin to `google-genai==3.6.1`. The isolated replay resolved 2.34.0 and recorded the full dependency set. Keep native Gemini advisory in its own environment.
- **In-app local preview.** The inspection tool blocked the standalone `file://` URL. Earlier Chromium checks cover the standalone file.

## Next actions and receiving owners

- **Data steward → data/ML engineer.** Review the 22 groups, refreeze the accepted inputs and verify the authorization hashes. Start the authorized GPU sequence after preflight passes.
- **Product owner → utility study owner.** Use the scenario to test the workflow. For a real pilot, identify the utility study owner and obtain written authorization for baseline source records. The proposed sources are one intake historian for rule qualification and the incident log for human acknowledgements. Agree on them with the utility and preregister adjudication, workload, coverage and stop conditions.
- **Agentic-review engineer → independent reviewer.** Use frozen synthetic or separately approved public evidence for Gemini and OpenRouter experiments. Record model, rubric, eligibility, source digests and provider results. Compare against the deterministic baseline before proposing any provider change.
- **Climate-evidence lead → human release owner.** Verify the public source dates, coverage and claim limits for the satellite walkthrough. A model release or operational pilot decision needs its own exact evidence and human approval.
