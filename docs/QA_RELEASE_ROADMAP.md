# HydroShield QA and release roadmap

**14 December 2026.** The [current MVP](MVP_ARCHITECTURE.md) demonstrates two synthetic cases. The [satellite candidate](SATELLITE_EVALUATION.md) failed its comparison. [Camera training](MASTR1325_DUPLICATE_REVIEW_GATE.md) needs human duplicate review. The gates below apply independently to each proposed release.

The current deliverable is a compact local evidence demo with a gated model service. Make it possible to see the signal, its source and freshness, and the next human action from **Indicators**. Keep evidence review under **Human controls** and runtime diagnostics and agent contracts under **Technical settings**. The first field study is a separate decision for one authorized intake site and one frozen turbidity rule. Measure whether people acknowledge qualifying evidence sooner while retaining coverage and review capacity. The current public research dashboard shows historical station results and keeps the satellite evidence separate. [Product requirements](HYDROSHIELD_PRODUCT_REQUIREMENTS.md) · [Water workflow study contract](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md)

The v5 verification report (`outputs/Station-replay/RELEASE_QA_V5.md`) covers the archived v5 build. The single daily review supplement (`outputs/Station-replay/shared/README.md`) adds frozen-score comparisons, a dashboard view and an optional agent skill. No feature variant passed the matched jump and false review criteria against all three references. Use the [release checklist](thesis_ops/INDICATOR_RELEASE_CHECKLIST.md) for repeatable engineering checks and the [alpha walkthrough](thesis_ops/DASHBOARD_ALPHA_UAT.md) for human acceptance.

## Solution and current stage

| Track | What current evidence supports | Next decision |
| --- | --- | --- |
| Turbidity forecasts | Matching reviews by month (`outputs/Station-replay/delay/README.md`) at Hackberry Bay gives LoRA fewer detections and more false reviews than current FNU in both windows at zero delay. The two additional sudden jumps (`outputs/Station-replay/upstream/README.md`) in a separate upstream comparison depended on flows above the fitting range. | Keep the weights frozen. Obtain arrival times and fresh high-flow coverage. Require improved detection at equal workload without more false or unknown reviews. |
| Product workflow | The existing Python intake rehearsal, FastAPI model service and browser dashboard can show simulated intake evidence, human review and the actual serving hold. The matched pilot fixture reduced timely median from 30 to 18 minutes while coverage fell from 8/8 to 4/8 and adjudicated misses rose from 0 to 2. The fixture decision is HOLD. | Verify sidebar navigation and indicator reading with named participants. Approve the intake workflow for a scoped study only if the independent coverage, tail, miss and workload checks also pass. |
| Camera data | Pre-review MaSTr1325 audit has 1,325 paired RGB frames and masks, zero structural errors, zero genuine dry frames and zero condition-tagged frames. Review is pending for 22 duplicate groups covering 63 frames. The maritime source and inferred similarity groups support a learnability experiment. | Complete the human review and immutable refreeze. Collect authorized target-camera groups with dry frames and failure conditions before evaluating deployment. |
| Camera model | The selected base is pinned NVIDIA SegFormer-B0 with a two-class head. The saved Colab T4 receipt records both synthetic resume checks passing on CUDA 13.0. The partial CPU candidate stays quarantined for label and lineage problems. No released HydroShield camera checkpoint is active. | Fine-tune with rank-8 LoRA after review and refreeze. Require shape smoke and the ten-image learnability gate before the main run. Keep configuration, outputs and review tied to the same digests. |
| Agent cards | Discovery describes an existing capability contract and its limits. The governed Python, LangGraph and ADK comparisons operate on frozen fixtures. | Check card payloads against supported routes and skills, evidence handling, auth and advertised modes. Require a separate wire test for each protocol operation an agent advertises. Agents have no release or field authority. |
| Satellite, tabular and language data | NASA/Copernicus inputs support historical context. Brisbane and other monitoring tables support observation analysis. The existing SmolLM2 adapter experiment found 40/40 schema and intent agreement on a narrow public formatter holdout, which typed rules also matched. | Retain these sources under their own contracts. Keep the camera labels and evaluation independent. Require a new grouped formatting holdout before spending on additional language-model tuning. |

Colab readiness and CUDA evidence (`outputs/HydroShield-colab-readiness.md`) · [MaSTr1325 coverage and label audit](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) · [Current models and datasets](DATA_MODEL_SERVICE_READINESS.md)

The newer Mt Crosby replay verifies another part of the product. Two synthetic
workflows share the same intake rule, verified cases and station-day calendar.
The comparator rejects changes to shared evidence and withholds a comparison
when either arm lacks outcome evidence. The first live comparison still needs
the authorized East Bank records and a separately captured HydroShield workflow
arm. Matched benchmark and records gaps (`outputs/Mt-Crosby-matched-workflow-benchmark.md`)

The fixed camera rules have an external ice-and-snow reference at St. Moritz.
Blue dominance marked at least one water pixel in 1,133 of 1,288 dry frames
and achieved 23.7% water IoU over all 2,096 scoreable frames. The post-lock
runner compares the candidate on the same valid pixels and checks for
byte-identical source overlap before inference. A model-free similarity
screen on the pre-review bundle flagged 8,046 pairs. Its 31 individually
reviewed pairs showed different scenes. An authorized intake test needs
its own reviewed dry scenes. [Baseline benchmark](research/RESEARCH_SOURCES.md#photi-lakeice-fixed-camera-stress-test) ·
[Frozen candidate comparison](research/RESEARCH_SOURCES.md#frozen-onnx-comparison)

The published SegFormer-B0 reference achieved **30.3% water IoU** and flagged
**611 of 1,288 dry frames (47.4%)** on the same cohort. The result covers
fixed-camera scenes at one alpine lake. Comparison figure (`outputs/HydroShield-chart-options/06-photi-ade20k-reference.png`) ·
[Reference configuration and evidence](research/RESEARCH_SOURCES.md#published-nvidia-checkpoint-reference)

The paired ONNX replay scored 2,096 frames and found 217 with a visible
liquid-water interface against ice or snow. Both exports averaged 8.27%
Boundary F1 at three native pixels. Blue dominance reached 10.60% and
flagged 88.0% of the 1,288 dry frames. All-water reached 35.41% water IoU
and 0% Boundary F1. Set candidate thresholds and data requirements with
separate overlap, boundary and dry-error measures. The fixed-camera
reference includes repeated views of one alpine lake. [Matched camera
comparison](research/RESEARCH_SOURCES.md#photi-native-interface-comparison) ·
Figure (`outputs/HydroShield-chart-options/08-photi-boundary-and-dry.png`)

Camera fine-tuning is **supervised semantic segmentation**. A known pixel label directs every valid pixel's loss. Background labels 0 and 2 map to background, 1 maps to water, and 4 and 255 are ignored. LoRA updates low-rank encoder attention projections while the segmentation decoder learns the two-class mask. It reduces the number of updated parameters. The choice still needs a measured comparison on frozen calibration groups. Use cross-entropy plus soft Dice and select using calibration Boundary F1 at 3 pixels. The data audit may use unsupervised image similarity to flag possible duplicates. A human decides their grouping and exclusions. Whole-image AutoLabeler classes can help triage annotation but stay quarantined outside supervision. The [normal-only BATADAL telemetry replay](DATA_MODEL_SERVICE_READINESS.md#defensive-telemetry-replay) uses separate inputs, metrics and authority. [Vision and multistage pipeline decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) · [Controlled Colab run order](COLAB_GPU_SEGMENTATION_RUNBOOK.md)

## Controlled dependency counts

Counts checked on 10 December 2026. The Python environments overlap, so each
count applies to its own profile.

| Profile | Count | Control and constraint |
| --- | ---: | --- |
| Colab T4 and CUDA 13.0 LoRA training | **74 packages** | The selected Linux x86-64 Python 3.12 lock has 72 exact version pins and 2 exact, SHA-256-bound PyTorch wheel URLs. The provisioner uses pip `--require-hashes`. The generated-image T4 receipt records this lock. [CUDA lock](notebooks/requirements-colab-cu130.lock.txt) · T4 rank-8 preflight (`../HydroShield-data/colab/prepared-lora8-2026-12-09-ready/COLAB_CUDA_RANK8_PREFLIGHT_2026-12-09.json`) |
| Project Python manifest and resolver | **17 direct requirements** and **125 third-party lock entries** | Torch and torchvision are the two exact direct pins. The other 15 direct declarations use version ranges. The workspace lock has 126 entries including HydroShield itself and covers multiple platforms and optional extras. [Manifest](../pyproject.toml) · [Workspace lock](../uv.lock) |
| FastAPI edge container | **9 direct requirements**, **51 exact lock entries**, **49 packages installed on each tested Linux profile** | The official Python 3.12 base is digest-pinned. Pip verifies hashes and dependency consistency. Platform markers exclude two Windows-only entries on Linux. Native arm64 and emulated amd64 passed synthetic edge smoke. [Edge lock](../backend/requirements-edge.lock.txt) · Container verification (`outputs/EDGE_DEPENDENCY_LOCK_QA_2026-12-10.json`) |
| Optional agent research profile | **5 direct pins**, **71 packages observed** | The QA environment included pytest and passed dependency consistency checks. The receipt inventories resolved versions. The top-level pins are the maintained controls for this profile. [Agent worker pins](notebooks/requirements-agents.txt) · QA receipt (`outputs/HYDROSHIELD_OPTIONAL_PROFILE_QA_2026-12-10.json`) |
| Colab training handoff | **4 files** | Project ZIP, reviewed data ZIP, owner authorization and the registry binding the first three. These are evidence and execution inputs. [Handoff contract](COLAB_UPLOAD_HANDOFF.md) |

## Test environments and test data

| Environment | Test data and boundaries | Receipts |
| --- | --- | --- |
| Local development and regression | Python 3.12, project environment, temporary SQLite/Qdrant, generated image and masks, public references, synthetic identities and fixture signing keys. No release credentials or live target inputs. | Exact source digest, dependency versions, test command, assertions, duration, pass/fail/skip counts and reasons. |
| Browser system rehearsal | Loopback Uvicorn with the compiled dashboard and FastAPI. Use disposable state, desktop and narrow viewport, keyboard-only flow, synthetic fixture cohorts and an unconfigured model release. | Browser/viewport, status and source for every indicator, keyboard path, console errors and screenshots of failed states. |
| Colab GPU experiment | Named T4/CUDA profile, pinned runtime lock and checkout, reviewed MaSTr ZIP and registry after the signed human review. Use a separate run identity for LoRA and every controlled comparison. | Runtime and GPU resume receipt, immutable inputs and seeds, losses/gradients, calibration curves and slice counts, export and locked-test receipts. |
| Staging runtime | Isolated copy of the candidate and release-bound settings, signed synthetic bundle first, then approved candidate and named device profile. Exercise cold and warm API requests, queued load and restart. | Fixture golden response, latency/throughput/failures, peak RSS/swap, storage growth, recovery and rollback with candidate SHA. |
| Alpha and beta | Alpha uses public and synthetic cases with internal reviewers. Beta requires a utility-approved read-only shadow environment, real authorized groups, role-based identities and adjudicated outcomes. | Task completion, error interpretation, coverage, workload, consent and sign-offs. Evidence from one environment applies to that environment. |

## Release test matrix

Functional cases check behavior and decisions. Nonfunctional cases check timing, availability, capacity, accessibility and isolation under the same contract. Both are dynamic when they execute the app or pipeline. **Black box** observes a response, file, displayed metric or user outcome through a supported interface. **Grey box** also reads internal receipts, checkpoint state, cache keys or instrumentation to diagnose a boundary. Static schema, manifest, import and documentation checks complement those runs.

| ID, layer and test | Input partitions and execution | Pass criteria and evidence |
| --- | --- | --- |
| UI-01 · System, smoke and sanity · Black box | Open the dashboard at desktop and 390 px. Use mouse and keyboard to switch the three sidebar areas, follow a Settings deep link, reload it, and return to Indicators. Try a missing API and a service reporting HOLD. | Indicator values retain their units, timestamp and evidence basis. Settings and review controls are reachable in their own sections. Show a readable HOLD or disconnected state without implying a successful prediction. Check focus visibility and clipping. Existing browser rehearsal and the revised dashboard's browser checks supply the system evidence. |
| UI-02 · UAT and exploratory · Manual, black box | Without instructions, ask an internal reviewer to find a stale signal, identify model availability, locate the next human action, explain the indicator source, and find agent discovery in Technical settings. Try duplicate submission, interrupted work and a stale link ad hoc. | Proposed alpha checklist is 5/5 critical tasks correctly interpreted, with zero actions accidentally initiated. Record time, assistance and confusion. Keep ad hoc observations as defects or explicit hypotheses and automate repeatable regressions. |
| API-01 · Integration smoke · Automated, black and grey box | A test-signed release points at a generated image and executable toy ONNX file. A readable frame produces geometry, a solid frame has degraded quality, and removed and unreadable artifacts are exercised on restart. | Expected response, original geometry and release hold below. Health and degraded frames leave the ONNX session unloaded. The valid frame returns a bounded review response without an alert when applicable precedent is absent. A missing or unreadable artifact produces 503 after restart. |
| A2A-01 · Unique external integration and negative contract checks · Black box | Discover each card through its declared endpoint. Check schema and identifiers, modes and transport against the running implementation. Exercise an unknown skill, unsupported operation and missing permissions wherever a request operation is advertised. | Read-only discovery accurately describes capability and readiness. Every advertised operation has a concrete positive and negative wire test. Card and API changes trigger a client compatibility retest. |
| DATA-01 · Sanity and data leakage · Grey box | Accepted mask, no-water frame, all-ignore mask, unknown label, mismatched geometry, wrong digest, byte duplicate and near duplicate across roles. Verify transform preserves ignore padding. | Only approved labels reach training. Unknown labels, invalid pairs and leakage trigger a hold. Require zero unapproved group or byte overlap. Human dispositions bind all 22 flagged groups. Counts per site/camera/event/condition, including empty cells and exclusions, accompany each frozen role. |
| ML-01 · Smoke, capacity and regression · Grey box | Shape-only inputs, ten reviewed groups, interrupted/full schedules on generated data, changed resume seed/rank and missing approval. Keep frozen test role out of training and calibration. | Expected 512 × 512 tensor and binary mask shapes. Finite loss and finite nonzero gradients. Ten-image water IoU ≥0.95 with ten accepted groups. Compare interrupted and continuous checkpoints within tolerances and reject incompatible resume. Report checkpoint count, trainable parameters, GPU memory and runtime. |
| ML-02 · Validation and model evaluation · Grey box | Compare constant background, constant water and simple color/horizon baselines on the same eligible groups. Compare LoRA and a declared baseline on calibration, then test the frozen selected artifact once. Keep dry, glare, rain, night, occlusion and new cameras as explicit strata. | Publish pooled and per-image/group water IoU, Dice, precision/recall, Boundary F1, waterline error, genuine dry false-water area, and calibrated review coverage with counts and group-level uncertainty. Report dry or target strata with zero support as unevaluable. No deployment claim from a maritime exploratory score. |
| EXP-01 · Export integration and dynamic parity · Grey box | Run the same calibration input through PyTorch and ONNX. Use the same frozen mask threshold and input transform. Exercise compact and FP32 export if eligible, then change a hash in a disposable fixture. | Pre-registered tolerances pass for logits, embedding and restored mask. Dossier, lock and benchmark-input hashes agree. Changed artifacts hold. Test scoring runs only after the selected model and thresholds are locked. |
| ISO-01 · Scope, cache and tenancy · Grey box | Use separate synthetic identities, cases, basins, jurisdictions and policy versions. Exercise cold miss, valid hit, revision or language change, expiry/eviction, upstream error and restart. Include simultaneous submissions and revoked permissions in staging. | Zero cross-scope responses and unauthorized writes. Every hit rechecks scope and eligible citations. Invalid or unavailable formatting falls back to eligible evidence without caching the failure. Fail closed on stale revision. Production tenant isolation requires a separate profile. |
| SYS-01 · System, regression and failure recovery · Black box | Walk valid intake from evidence to acknowledged case and separate supervisor approval. Replay stale, missing, wrong scope, duplicate evidence, delayed acknowledgement and a restart. | Correct HOLD/referral and stable evidence digest. Acknowledgement remains durable and idempotent. Stale and missing mature cases remain in the denominator. Approvals require their designated role. |
| PERF-01 · Load, stress and endurance · Automated, grey box | Proposed local staging schedule is 20 cold starts, 100 warm requests each at concurrency 1 and 4, ramp to the saturation point, then 60 min at agreed load on the named profile. Use a known frame mix, record cache posture and drive fixed offered rates independently of response speed. Test disconnect/restart and roll back one signed revision. | Report cold/warm p50/p95, completed throughput, busy responses per eligible offer, client drops, timeouts, peak RSS/swap, queue, disk growth and time to recover. Proposed exploratory model-only goals are warm p95 <100 ms, RSS <450 MB and a compact graph <8 MB. Approve end-to-end SLOs for the named profile. At overload, preserve scope and bounded errors. Following recovery and rollback, rerun API-01 and compare receipts. |
| VAL-01 · Beta UAT and workflow validation · Manual with automated scoring | Compare authorized baseline and shadow with same cohort, clocks and independent labels. Observe no-trigger, trigger and ambiguous evidence at the named site. | Pre-register the sample size and follow-up horizon. Candidate goal is ≥25% lower median acknowledgement time at no worse timely coverage, p90, missed events, false or total reviews per eligible station-day. Confirm operator usefulness and release-owner approval. |

Release smoke tests ask whether critical paths can run after a change. Sanity tests inspect the specific assumptions that changed. **Retest** a reported failure with the original inputs and expected result, then **regress** neighboring paths and the full candidate suite. Verification checks specified outputs and contracts. Validation checks whether intended users can make a better decision on relevant held-out evidence.

### Verify charts and AI-assisted interpretations

Use this review before presenting the figures or adding generated narration.
Record the source digest, chart revision and evidence for each check with
the existing QA receipt. Chart pack (`outputs/HydroShield-chart-options/README.md`) ·
[Government Analysis Function chart guidance](https://analysisfunction.civilservice.gov.uk/policy-store/data-visualisation-charts/) ·
[NIST AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework/ai-risk-management-framework-faqs)

| Check | What the reviewer verifies in HydroShield |
| --- | --- |
| Incomplete data | Reproduce usable and scheduled counts from the pinned source. Keep missing and conflicting slots visible. A partial window may show an observation and its age. Only a complete window reports a first-to-last change. |
| Scales and proportions | Keep the time axis proportional to elapsed source time and retain gaps. Start comparison bars at zero. Use the same 0–100% scale for percentage panels, show each denominator and identify the unit beside the values. Direct labels and a nearby text description carry meaning independently of color. |
| Overgeneralization | Name the station or cohort, date, evidence type and scope in the chart and its summary. Colmslie buoy FNU describes the archive, and the fictional intake NTU rule describes the rehearsal. The synthetic outcomes describe the exercises. |
| Bias and coverage | Report the test group counts and missing strata before interpreting a score. MaSTr1325 has no genuine dry scenes. The formatter template holdout measures known wording. Review any generated narrative for assumptions about a source, condition, cohort or language that the evidence does not cover. |
| Confident incorrect interpretation | Recompute every quantitative claim from the receipt. Show the latest turbidity reading separately from the two-hour change. Report a grouped model metric with its evaluated artifact and denominator. Withhold an unsupported interpretation and retain the review reason. |
| Security and privacy | Export the chart or replay with the approved public or synthetic inputs. The browser builder checks the Colmslie source hash and the exact projected reading payload. Reject a changed receipt before bundling. Keep controlled lab, OT and case records in their authorized workspace, with provider transfer governed by the existing scoped review. |

### Run the local verification

From the canonical Desktop source workspace, use the populated Python 3.12 environment. These commands run tests with disposable fixtures and leave training switches off.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. .venv/bin/python -m pytest \
  -o addopts='' -q -ra -p no:cacheprovider \
  tests/test_readiness.py tests/test_edge_api.py tests/test_edge_vision.py \
  tests/test_intake_rehearsal.py tests/test_rag_presentation.py \
  tests/test_qdrant_scope.py tests/test_split_leakage.py \
  tests/test_segformer_lora.py tests/test_segformer_resume_e2e.py
```

API-01 uses the existing generated shoreline fixture and real ONNX Runtime, plus a real HMAC-validated release and FastAPI request. The unreadable-artifact regression reproduced HTTP 500 before the fix and now expects HTTP 503. The fixture verifies routing, post-processing and failure behavior. Camera accuracy needs evaluated data and a trained candidate. Browser checks require Playwright and a compatible Chromium on a test runner that can bind a loopback port. Run the complete suite with `uv run pytest -q -ra`. Report skipped gates as unverified for profiles that require them. [Browser rehearsal](INTAKE_REHEARSAL.md) · [Readiness integration tests](../tests/test_readiness.py)

### Earlier local verification · 10 December 2026

The December 10 local regression passed **527 tests and four subtests** in
46.83 seconds, including ten Chromium browser cases. The intake overview
retained the timestamp and threshold distance at desktop and mobile widths.
A feed referral preserved the stale case's hold and a failed replay API
left readings unavailable. Intake overview receipt (`outputs/HYDROSHIELD_INTAKE_OVERVIEW_QA_2026-12-10.json`)

Three optional cases
were skipped for unavailable Google ADK or Keras dependencies. Flood review
showed the expected hold without an approved model and displayed the training
receipt time and grouped ONNX score for a signed synthetic release. Both A2A
skills responded through the live loopback route. The official Python A2A SDK
1.1.3 also discovered a disposable demo over TCP and decoded both advertised
skills. Version 0.3 raised a typed error. Seven routes returned typed errors for
disabled capabilities. The client ran in a separate QA environment.
[Client rehearsal and rerun](A2A_AGENT_CONTRACT.md#independent-client-test)

A warm loopback health check returned the expected release hold in all 300
requests. The three 100-request bursts at concurrency 1, 4 and 16 had
p95 latencies of 0.58, 1.80 and 9.15 ms. This exercises the status route with
the serving model unavailable. Inference load, saturation, endurance and
target-device performance require their own receipts under PERF-01.

### Exact release approval

The service exposes its hold when a release manifest contains invalid UTF-8,
broken JSON or a malformed signature. The HTTP retest checks that health and
vision readiness remain available and that `/ready` returns 503 with the
specific blocker. The signed-manifest test exercises accented approver names
and checks the canonical digest. [Release regression](../tests/test_readiness.py)

The release CLI prepares artifact hashes before review. Signing requires the
owner's digest of the exact approved manifest and uses its existing artifact
hashes. The synthetic CLI and runtime rehearsal rejected a changed manifest,
changed policy bytes and an existing signed output. A vision bundle with a
missing capture index or disabled RAG failed preflight. The correctly reviewed
signed fixture passed static verification, ONNX startup and scoped analysis.
Release QA receipt (`outputs/HYDROSHIELD_REVIEWED_RELEASE_QA_2026-12-10.json`) ·
[Release handoff](DATA_MODEL_SERVICE_READINESS.md#release-contents)

The service parses each JSON artifact from the bytes checked against its
signed digest. Runtime rules, policies and camera thresholds use that parsed
metadata. ONNX startup verifies the exact model bytes it loads. The release
regression checks that startup reads each signed JSON artifact once, serves
the verified score with its matching threshold and returns a hold when the
score file differs from the signed digest. [Release regression](../tests/test_readiness.py)

A signed test bundle previously reached camera analysis without target-site
or device evidence. The CLI and API now share a target receipt check for the
exact model, calibration, capture scope and runtime profile. The local
regression exercises a generated passing receipt and blocks a missing receipt,
a failed limit, a changed camera and mismatched runtime settings before
inference. The generated fixture route requires explicit opt-in. [Target
release contract](DATA_MODEL_SERVICE_READINESS.md#release-contents)

### Target runtime identity retest

The signed camera benchmark carries the measured software versions and
serving-code digest. The serving process checks its device, runtime identity,
threads and slots before inference. The generated regression reproduces
device and software drift as camera holds while telemetry remains available.
The REST readiness route and A2A skill report the same outcome.
[Checked camera startup](DATA_MODEL_SERVICE_READINESS.md#start-and-inspect-the-server)

### Target camera evidence handoff

The target release now derives measurements from four signed source files.
Regression cases hold on removed evidence, changed measurements, an incompatible
runtime profile, and a dry-frame false-positive rate above the preregistered
limit. The offline scorer and device benchmark exercise the serving ONNX path
against generated frames. Obtain an authorized blind holdout and repeat the
device test at the selected site before using the gate to qualify a camera.
[Target evidence commands](DATA_MODEL_SERVICE_READINESS.md#prepare-target-camera-evidence) ·
Generated evidence receipt (`outputs/HYDROSHIELD_TARGET_CAMERA_EVIDENCE_QA_2026-12-11.json`)

### Exact image overlap retest

The frozen pre-review MaSTr1325 manifest covers 1,325 image and mask pairs
across 1,065 training, 131 calibration and 129 test rows. Every file matched
its recorded digest. Encoded file, native RGB and serving RGB identity each
found zero exact cross-role groups. The target evaluator now catches an
orientation-normalized re-encoding that differed under native decoding. Use
the existing 22-group human review for near-duplicates and label decisions.
Exact content receipt (`outputs/MASTR1325_CONTENT_IDENTITY_QA_2026-12-11.json`)

To repeat the census against that exact pre-review manifest, choose a new
local receipt path.

```bash
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.audit_mastr_fingerprints \
  --manifest "$HOME/Desktop/HydroShield-data/mastr1325/exploratory-bundle/manifest.csv" \
  --expected-manifest-sha256 a77e4609a87fcfdbff6fa1b614ac2c11f93e3bdb997029da941ecf8b0c7a4e97 \
  --output "$new_fingerprint_receipt"
```

### Full-resolution rank-8 smoke

The pinned pretrained B0 weights passed generated-input CPU optimizer checks
at both planned 512 px batch profiles. FP32 ONNX preserved the probe mask.
The 7.60 MB FP16-weight export exceeded the numeric and mask parity limits.
The 44 targeted training and export tests passed. Real-data T4 training
still depends on the reviewed bundle.
Full-resolution QA receipt (`outputs/HYDROSHIELD_PRETRAINED_RANK8_QA_2026-12-10.json`)

The per-output-channel INT16 graph stores weights in 7,669,816 bytes and
reconstructs them for FP32 computation. The original generated probe and five
independently generated frames passed the numeric parity checks against the
PyTorch checkpoint. The maximum restored-mask disagreement was 0.00725%
against a 0.10% limit. The verifier can admit the INT16 artifact to locked
scoring after it passes calibration. Release still requires the reviewed
MaSTr1325 run, held-out metrics for that artifact and the agreed device
benchmark.
Compact ONNX QA receipt (`outputs/HYDROSHIELD_COMPACT_VARIANT_QA_2026-12-10.json`)

The complete 512 px rank-8 rehearsal on 32 generated scenes passed the
ten-image overfit gate at 98.2% IoU. The existing warm selection restored
epoch one after five epochs because calibration Boundary F1 stayed close
to zero. Locked INT16 IoU was 44.1%, below the fixed lower-half baseline.
FP32 and INT16 passed pre-test parity, and signed fixture startup passed.
The handoff remains on hold for quality and memory.
Full pipeline rehearsal and rerun (`outputs/HydroShield-rank8-qa/README.md`)

The generated calibration follow-up resumed the original epoch-five
optimizer state and ran to the pre-registered epoch-20 endpoint. The
first qualifying Boundary F1 gain arrived at epoch 6. By epoch 20
water IoU was 96.27%, Boundary F1 was
15.68% and mean waterline error was
10.4 px. The diagnostic isolates an early-stopping
risk on this fixture. Compare a minimum warm duration against the existing
patience on reviewed calibration data before locking a future candidate.
Calibration comparison (`outputs/HydroShield-rank8-qa/calibration-followup/README.md`)

The trainer supports a minimum number of completed warm epochs before
acting on patience. The chosen policy is bound to the checkpoint, and
calibration improvements are tracked from epoch one. The paired generated
trial ran rank-8 updates at three fixed seeds and measured the selected
Boundary F1, waterline error, dry-frame false positives and compute.
Warm duration comparison (`outputs/HydroShield-rank8-qa/warm-duration/README.md`)

The native-pixel diagnostic compared the same ONNX logits on the model
canvas and the original image. A generated 1024 × 768 frame had a
three-pixel shoreline error on the model canvas and a six-pixel error
on the camera image. At the same literal three-pixel tolerance, Boundary
F1 was 1.00 on the canvas and 0.00 on the native image. Use the native
display to interpret camera geometry on reviewed calibration frames.
[Scoring and rerun instructions](evaluation_contract.md#calibration-scoring-in-camera-pixels)

### Full-size compact runtime rehearsal

The same generated 7.67 MB INT16 artifact ran on a Mac15,12 with ONNX Runtime
CPU, first in isolated batch-one processes and then through the signed loopback
service. The four-thread model-only retests measured **71.72–103.38 ms warm
p95** and **446.0–473.1 MB peak RSS**. One of five INT16 runs met the
combined exploratory limits of <100 ms, <450 MB and <8 MB. Repeatability for
the latency and memory targets remains open.

| Signed HTTP test | Usable-frame p95 | Throughput across the mixed workload |
| --- | ---: | ---: |
| Concurrency 1 | 90.54 ms | 19.88 requests/s |
| Concurrency 4 | 265.88 ms | 27.26 requests/s |
| Concurrency 8 | 541.76 ms | 27.55 requests/s |
| Concurrency 16 | 2,101.86 ms | 17.39 requests/s |
| 60-second run at concurrency 4 | 347.58 ms | 23.16 requests/s |

Across the 1,394-request endurance run, 837 approved frames received review
results, 279 degraded frames reported sensor degradation, and 278 out-of-scope
requests were denied. There were zero unexpected outcomes and no fixture
storage growth. The service peaked at 2.56 GB RSS over the load sweep and
endurance run. It rejected the incompatible signed revision and recovered the
byte-identical response after rollback in 1.05 seconds. This establishes a
local fixture load curve. Set the service latency, memory and concurrency
limits for the selected deployment profile and retest on the reviewed
candidate. Runtime and recovery receipt (`outputs/HYDROSHIELD_COMPACT_RUNTIME_QA_2026-12-10.json`)

### Vision capacity retest

The same generated 7.67 MB graph, signed frame, Mac and ONNX Runtime version
were used with four ONNX CPU threads and a maximum of two concurrent inferences
per edge worker. Peak service RSS over the load sweep and endurance run fell
from **2.56 GB to 819 MB**. When both slots were occupied, the service returned
`VISION_INFERENCE_BUSY` with `Retry-After: 1` after validating scope, the frame
digest and sensor quality.

| Check | Earlier runtime | Bounded runtime |
| --- | ---: | ---: |
| Approved-frame p95, concurrency 1 | 90.54 ms, n=60 | 104.58 ms, n=60 |
| Approved-frame p95, concurrency 16 | 2,101.86 ms, n=60 | 209.70 ms, n=4 |
| Completed inferences, 60 seconds at concurrency 4 | 837 | 648 |
| Busy responses, same endurance test | 0 | 4,571 |
| Approved-frame p95, same endurance test | 347.58 ms | 348.64 ms |

The closed-loop load continued offering new requests on every response.
It exercised overload handling and produced more offers once the service
could quickly decline work. In the bounded endurance test all 8,698
responses matched the expected contract, including 1,740 sensor-degraded
and 1,739 scope-denied requests. Rollback recovered the original response.
For the utility profile, agree on an offered arrival rate, allowable busy
rate, p95 for completed work and memory budget. Retest on the intended
device with the reviewed candidate.
Capacity receipt (`outputs/HYDROSHIELD_VISION_CAPACITY_QA_2026-12-10.json`) ·
[Worker configuration](DATA_MODEL_SERVICE_READINESS.md#vision-inference-capacity)

### Fixed-rate vision workload

The same generated graph and signed frame ran on a Mac15,12 using four ONNX
CPU threads. Each phase offered requests for 15 seconds independently of
responses. The mix was 60% usable, 20% degraded and 20% denied.

| Mixed offers/s | Eligible offers | Busy with one slot | Busy with two slots | Completed-frame p95 with two slots |
| ---: | ---: | ---: | ---: | ---: |
| 6 | 54 | 0 | 0 | 106.15 ms |
| 12 | 108 | 2 | 0 | 84.73 ms |
| 18 | 162 | 55 | 0 | 98.82 ms |
| 24 | 216 | 111 | 40 | 209.11 ms |
| 32 | 288 | 194 | 122 | 235.42 ms |
| 6 after stress | 54 | 0 | 0 | 127.44 ms |

Both profiles sent all 1,470 scheduled requests, with no client drops or
unexpected responses. Worst phase p95 of dispatch lag was 3.39 ms with
two slots. One dispatch was about 83 ms late. Peak service RSS over each
full load run was 706 MB with one slot and 801 MB with two.

Two slots handled the 18-offer phase with zero deferrals. At 24 and 32,
both busy rate and completed latency rose, and at 32 the number of
completions fell. Treat this result as an exploratory envelope on one device
and fixture. The field gate still needs a pre-registered workload, an
acceptable busy rate and p95, a sustained run and the reviewed candidate.
Fixed-rate receipt (`outputs/HYDROSHIELD_PACED_VISION_QA_2026-12-10.json`) ·
[Rerun command](DATA_MODEL_SERVICE_READINESS.md#measure-a-fixed-offered-workload)

### Sustained fixed-rate retest

The signed service received all 2,160 offers over two minutes
at 18 requests per second. It completed 815 of
1,296 eligible requests and returned the expected busy
response for 481 (37.1%). Both
retests used the same 512 px INT16 graph, four ONNX CPU threads, two inference
slots and the 60% usable, 20% degraded, 20% denied request mix.

| Profile | Mixed offers/s | Completed / eligible | Busy | Completed p95 |
| --- | ---: | ---: | ---: | ---: |
| 120-second sustained | 18 | 815/1,296 | 481 | 412.75 ms |
| 15-second control | 6 | 54/54 | 0 | 118.58 ms |
| 15-second control | 12 | 101/108 | 7 | 392.67 ms |
| 15-second control | 18 | 98/162 | 64 | 335.29 ms |
| 15-second recovery control | 6 | 54/54 | 0 | 169.88 ms |

Both rehearsals recorded zero client drops and unexpected responses. Incompatible
startup returned HTTP 503. Rollback restored the original response byte for
byte in 1.17 seconds in the sustained
test. Peak service RSS was 965 MB
across its full sequence, and fixture storage had zero growth. The earlier
15-second run completed all 162 eligible requests at 18 offers/s. That run used
different serving source digests and a different preceding load sequence. This
retest establishes the outcomes of the measured fixture profiles. Field
capacity depends on the reviewed model, agreed workload and deployment profile.
Sustained receipt (`outputs/HYDROSHIELD_SUSTAINED_VISION_QA_2026-12-11.json`) ·
Rate control receipt (`outputs/HYDROSHIELD_VISION_RATE_CONTROL_QA_2026-12-11.json`)

The sustained profile used `--endurance-seconds 120 --arrival-rates 18
--fixture-inference-slots 2 --cold-starts 3` with the signed rehearsal runner.
The rate control used `--endurance-seconds 15 --arrival-rates 6 12 18 6
--fixture-inference-slots 2 --cold-starts 1`. The smoke runner regenerates the
INT16 graph from the pinned weights and generated inputs.
[Fixture runner](../tests/run_pretrained_segformer_smoke.py) ·
[Signed rehearsal runner](../tests/run_signed_vision_rehearsal.py)

### Camera preprocessing retest

The signed camera path now checks scope, capture bytes and image quality
before reserving an inference slot. Only admitted frames build the model
tensor, and normalization fills one contiguous float32 array. The regression
exercises an occupied slot and verifies that a valid busy frame skips
normalization while a degraded frame still reports its sensor condition.

| Local fixture measure | Before | After |
| --- | ---: | ---: |
| Median image-processing time on a busy call | 3.702 ms | 0.073 ms |
| Median 512 px RGB normalization | 3.575 ms | 0.553 ms |
| Completed frames at 18 offers/s | 154/162 | 156/162 |
| Busy responses at 18 offers/s | 8 | 6 |
| Completed-frame p95 at 18 offers/s | 190.10 ms | 183.63 ms |

The tensor and signed response hashes match across revisions. Both 15-second
HTTP phases sent all 270 offers and passed the capture, incompatible-start
and rollback checks. Median completed-frame HTTP latency rose from 121.58
to 153.94 ms in this pair. The direct timing establishes the processing
savings per call. The field capacity decision still needs an approved
workload and a reviewed candidate on the target device.
Preprocessing QA receipt (`outputs/HYDROSHIELD_VISION_PREPROCESSING_QA_2026-12-11.json`)

### Training-label geometry and boundary support

The 1,065 pre-review MaSTr1325 training masks are already 512 × 384.
The 512-pixel square transform adds padding, and the nearest-neighbor
round trip changed zero of 205,150,238 valid pixels. Calibration, test and
RGB assets stayed unopened. Boundary F1 was defined for 350 masks in this
geometry audit. In 713 masks, ignored pixels separated water and background.
Two more had valid transitions only on the excluded border. Report the
defined-mask count with the boundary metric. The geometry audit measures
label preservation, and the human review and controlled training gates
remain pending. Training-label geometry receipt (`outputs/MASTR1325_TRAIN_MASK_GEOMETRY_2026-12-12.json`)

### Intake case navigation

At desktop and mobile widths, each overview case linked directly to the
relevant evidence and focused the case heading. The browser checks exercised
acknowledgement, separate supervisor approval, return to the overview and
receipt recovery. A reading from another station with the same timestamp
did not replace the bound sample. Conflicting rows with the same record ID
prompted an evidence check. The existing evidence digests matched before
and after the change.
Navigation QA receipt (`outputs/HYDROSHIELD_INTAKE_CASE_NAV_QA_2026-12-10.json`) ·
[Human alpha checklist](thesis_ops/DASHBOARD_ALPHA_UAT.md)

Overview and Flood review now recheck camera readiness when opened and when
the browser restores the page. A superseded request cannot repopulate a
previous release's scores after the service enters HOLD. The Chromium test
exercises keyboard navigation and a delayed metrics response on the 390 px
layout. [Browser regression](../tests/test_model_status_refresh_browser.py)

Overview also displays the current release ID and manifest digest prefix.
It labels the signed training receipt time separately from the time of the
API check. An unavailable or mismatched receipt leaves the training date
unavailable. Fixture dates carry a visible fixture label.
[Overview browser checks](../tests/test_intake_demo_browser.py)

### Calibration baseline gate

The previous checkpoint criterion could change its denominator when a model
added or removed an interface on a mask without a labeled boundary. In a
synthetic comparison at the three-pixel tolerance, this reversed the
ranking. The CUDA warm profile now selects on the frozen reference-boundary
masks. The trainer records the supported frame IDs and group count, counts
missed reference boundaries as zero, and refuses to fit on an empty
reference set. Interface predictions outside that set and false positives
on dry scenes have their own diagnostics. The fixed-baseline comparison
also reports the new score on the same calibration reference subset.
[Evaluation contract](evaluation_contract.md#boundary-f1)

The fixed-baseline command scored only the calibration frame in a generated
refrozen bundle. The tests passed with the fixture's locked-test files absent
and rejected a changed calibration mask or a candidate report for a different
cohort. The current MaSTr1325 bundle rejected the command before scoring
because its reviewed refreeze is still missing.
[Baseline instructions](evaluation_contract.md#reviewed-mastr1325-calibration-baselines) ·
CLI verification receipt (`outputs/HYDROSHIELD_CAMERA_BASELINE_QA_2026-12-10.json`)

### Camera-to-gauge rehearsal

Both target analysis routes now preserve the same 68 px shoreline in the
signed route fixture when caller scale hints are omitted or changed.
Retrieval receives the same pixel-labelled evidence. A generated ONNX
stage study then recovered the seeded 0.045 m/px mapping on three
calibration events and checked it on two independent events, with
validation spanning native rows 20–40. An overlapping event is rejected
before opening validation media. These checks cover software behavior and
fitted arithmetic. Actual stage accuracy requires the authorized camera,
synchronized gauge, datum and the approved target study.
[Study procedure](evaluation_contract.md#camera-to-gauge-stage-study) ·
[ONNX regression](../tests/test_camera_stage_cli.py)

### Offline camera confidence rehearsal

The generated ONNX fixture fitted `qhat ≈ 0.014876` on four calibration
events at `alpha = 0.20`. The independent four-event fixture had two water
and two dry frames. All four labels were covered and all four predictions
were correct singletons. This establishes wiring and metric arithmetic
for generated data. An overlapping event was rejected before its images
were opened. A copied fit could not reuse the same evaluation roster,
and a rank outside the calibration sample stopped before claiming or
opening the evaluation roster.
[Study commands](evaluation_contract.md#camera-confidence-study) ·
[ONNX regression](../tests/test_camera_confidence_cli.py)

### Locked ONNX baseline comparison

The completed fixture compared all three ONNX variants and four fixed masks
on a non-square 48 × 80 held-out frame. All comparisons used the same 3,696
valid pixels and reported candidate deltas for water IoU and Boundary F1.
The mutation test swapped the label after reservation. The evaluator rejected
the changed bytes and preserved the incomplete attempt.
Fixture receipt (`outputs/HYDROSHIELD_LOCKED_ONNX_BASELINE_QA_2026-12-10.json`) ·
[Evaluation contract](evaluation_contract.md#fixed-baselines-in-the-one-time-onnx-evaluation)

### ONNX review handoff

The fixture produced a deterministic local ZIP containing the selected
INT16 graph, model card, preprocessing, aggregate test scores and a measured
CPU profile. A fresh ONNX Runtime session loaded the packaged graph and
returned the expected logits and embedding. The builder and verifier
rejected mismatched evidence and a changed graph.
Fixture receipt (`outputs/HYDROSHIELD_VISION_HANDOFF_QA_2026-12-10.json`) ·
[Handoff commands](DATA_MODEL_SERVICE_READINESS.md#package-one-onnx-candidate-for-review)

### Optional QA profiles

The three skips in the main regression were exercised in separate Mac arm64
Python 3.12.13 environments. Both environments passed dependency consistency
checks. The QA receipt (`outputs/HYDROSHIELD_OPTIONAL_PROFILE_QA_2026-12-10.json`)
records source digests, exact installed package versions and test cases.

| Profile | Verification | Scope |
| --- | --- | --- |
| Google ADK 2.15.1 and LangGraph 1.2.25 | 2 tests passed. Direct Python, LangGraph and ADK each matched 21/21 replays of seven frozen cases, with zero missed blockers, false blockers, unsafe training states and provider calls. | Model-free execution and reducer agreement on synthetic cases. |
| TensorFlow 2.20.0 and Keras 3.15.1 | All 10 training-contract tests passed, including the two previously skipped tests for masked loss and water IoU. | CPU evaluation of generated tensors. GPU execution and target-site model quality require separate evidence. |

Run from the project root. These commands use two disposable environments.

```sh
optional_qa=$(mktemp -d)
uv venv --python 3.12 "$optional_qa/adk"
uv pip install --python "$optional_qa/adk/bin/python" \
  -r docs/notebooks/requirements-agents.txt pytest==9.2.0
OTEL_SDK_DISABLED=true LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  PYTHONPATH=src:. "$optional_qa/adk/bin/python" -m pytest tests/test_google_adk_replay.py
PYTHONPATH=src:. "$optional_qa/adk/bin/python" \
  -m hydroshield.cli.compare_review_frameworks --repeats 3 --output "$optional_qa/engine-replay.json"

uv venv --python 3.12 "$optional_qa/tensorflow"
uv pip install --python "$optional_qa/tensorflow/bin/python" \
  tensorflow==2.20.0 keras==3.15.1 pytest==9.2.0 pandas==2.3.3 pyyaml==6.0.4 \
  opencv-python-headless==4.14.0.94 numpy==2.5.5 pillow==13.0.0
KERAS_BACKEND=tensorflow CUDA_VISIBLE_DEVICES=-1 PYTHONPATH=src:. \
  "$optional_qa/tensorflow/bin/python" -m pytest tests/test_tensorflow_training_contract.py
```

### Signed capture staging retest

The Mac loopback fixture accepted the approved frame, denied unregistered and
wrong-station requests with HTTP 403, and detected changed bytes with HTTP 409.
The one-minute endurance sweep handled **40,368 requests** at concurrency
four with zero unexpected outcomes, and mixed p95 latency was **9.03 ms**.
A signed incompatible model stopped inference and rollback reproduced the
original response. The fixture used generated frames and a constant-logit
graph. The rebuilt native Linux arm64 edge passed the non-root, no-network
container smoke, including both A2A skills and wrong-station rejection. Its
49 runtime packages passed the hash-enforced install and consistency check.
Signed capture receipt (`outputs/HYDROSHIELD_SIGNED_CAPTURE_SCOPE_QA_2026-12-10.json`) ·
Linux smoke receipt (`outputs/HYDROSHIELD_CAPTURE_CONTAINER_QA_2026-12-10.json`)

### Signed vision staging rehearsal

Measured receipt (`outputs/SIGNED_VISION_REHEARSAL_2026-12-09.json`) · [Opt-in harness](../tests/run_signed_vision_rehearsal.py)

On one Mac15,12 arm64 loopback service, three process starts completed their
first ONNX inference 31.64–32.66 ms after the health check. The warm request
mix included usable frames, degraded frames and denied scopes.

| Parallel requests | Mixed p95 | Usable-frame p95 |
| --- | ---: | ---: |
| 1 | 6.05 ms | 6.10 ms |
| 4 | 8.70 ms | 8.77 ms |
| 8 | 28.43 ms | 28.55 ms |
| 16 | 44.97 ms | 46.80 ms |

The 60-second run at concurrency four returned 34,390 expected responses,
including 20,634 ONNX outputs, 6,878 degraded results and 6,878 denied
scopes. Usable-frame p95 was 13.36 ms. Peak service RSS was about 268 MB.
Fixture storage stayed constant. An incompatible signed revision returned
503 at inference while health reported READY. Restoring the earlier signed
revision returned byte-identical model output in 466 ms. Require a known
successful inference after startup and rollback, in addition to the health
check. This was a toy-model staging rehearsal. Candidate latency, saturation
and sustained target-environment performance remain unmeasured.

Reproduced and fixed four failure paths. A wrong-station camera no longer
suppresses an independently qualified water-quality case. The rejected
reference remains in the validation report, and wrong-station primary or
flood evidence still holds. Offline flood qualification now requires an
in-window, valid camera record. Four concurrent cold callers now share a
single lazy ONNX session. The target manifest audit rejects capture or
site-event overlap across model splits even when group IDs differ.
MaSTr1325 coverage audit (`outputs/MASTR1325_TARGET_DATA_QC.json`)

### Startup readiness retest

The revised `/ready` runs one generated tensor through the digest-bound ONNX
graph before completing vision-enabled startup. The dashboard and A2A vision
skill use the same probe. The bad signed graph returned `503 VISION_RUNTIME_NOT_READY`
from `/ready`, and vision readiness reported a hold. A different valid graph
placed at the approved model path after bundle validation also returned 503.
The lightweight health response continues to describe the signed bundle.
Require the readiness check and a qualified golden-frame inference for a
candidate rollout. These checks cover different failure modes.

After loading a signed synthetic graph, removing its file left inference
available in the running process. Previously the readiness skill and
Overview reported a hold while that process still served the approved
graph. Readiness now retains the loaded release identity and reports the
missing artifact as a restart blocker. An uncached process still holds.
A visible camera status view also checks the local API once a minute so a
hold can replace the previous ready result without navigating or reloading.
[A2A readiness contract](A2A_AGENT_CONTRACT.md) ·
[Browser refresh tests](../tests/test_model_status_refresh_browser.py)

Signed test graphs also passed startup and then returned nonfinite logits,
nonfinite embeddings or a native execution error on a camera frame. Both
analysis routes now return HTTP 503 before evidence retrieval for those
frames. A graph with no image input fails readiness, while a valid
single-logit graph with no embedding still runs.
[Per-frame regression](../tests/test_vision_frame_runtime.py)

The second 60-second signed synthetic rehearsal handled 33,836 expected
responses, including 20,302 usable inferences. Usable p95 was 15.45 ms and
peak server RSS was approximately 252 MB. Restoring the valid revision
recovered byte-identical inference in 477 ms. The fixture uses generated
images and a constant-logit graph. CPU resume tests passed at ranks 0, 2 and
8. The later Colab T4 preflight passed the generated-image resume tests at
ranks 0 and 8. Reviewed data and real MaSTr training results remain pending.
[Active Colab handoff](COLAB_UPLOAD_HANDOFF.md)

Runtime startup and rollback receipt (`outputs/SIGNED_VISION_RUNTIME_READINESS_2026-12-09.json`)

### Locked edge container smoke

The Linux containers started as the non-root `hydroshield` user with a read-only
filesystem and no network. Both architectures passed dependency checks and
returned the expected readiness statuses. The compatible signed synthetic
bundle returned 200 from `/ready` and produced a 0.46875 water fraction.
Unapproved scope returned 403. The incompatible graph and absent release
bundle both returned 503 from `/ready`. Both A2A skills returned 200 with the
configured public receipt and the expected vision status. The amd64 run used
emulation. Production hardware, workload and approved model measurements
remain separate release gates. Container smoke and dependency receipt (`outputs/EDGE_DEPENDENCY_LOCK_QA_2026-12-10.json`)

## Defect triage, leakage and release slippage

An **error** is a mistaken input, code change or assumption. A **defect** or **bug** is a flaw in an artifact. A **failure** is the externally observed departure from the contract when that flaw is triggered. Record each issue with failing case ID, expected and observed outputs, environment, release and input digests, role and scope, reproduction, owner, severity and priority. Keep raw frames, credentials and utility records in their authorized workspace. For debugging, find the first transition where hashes, decisions, timing or response diverge. Fix that layer, retest the exact trigger, add a focused regression and rerun the affected gate.

| Severity | Example | Default priority and gate effect |
| --- | --- | --- |
| S0 Critical | Cross-scope data, unsigned release, unauthorized action or credible false safety claim | P0 now. Hold release and isolate the affected path, preserve evidence and retest authorization. |
| S1 High | Required evidence or acknowledgement lost, stale data presented as current, locked-test contamination or unusable core screen | P1 before the affected stage. A data or evaluation defect invalidates downstream metrics until rebuilt and rerun. |
| S2 Medium | Misleading secondary label, repeated work or optional functionality with a viable workaround | P2 in the next iteration. Document impact and obtain QA disposition for any deferred candidate issue. |
| S3 Low | Cosmetic issue without consequence to comprehension or access | P3 backlog, prioritize by user impact. |

A2A-01 found an S2/P2 defect in the optional capability boundary. Requests
received a framework 404 instead of a typed A2A rejection. The adapter now
returns the protocol reasons and shares the authorization and version checks
with SendMessage. The original triggers pass in the loopback retest.
Client receipt (`outputs/A2A_CLIENT_QA_2026-12-10.json`)

Keep priority (when to address) separate from severity (impact). An accessibility failure on an approval or HOLD path may be S1. Track leakage and release slippage explicitly.

- **Training and serving leakage.** Audit exact image hashes, resolved duplicate clusters and real capture group identities across train, calibration and test before fit and before scoring. Fit normalization and choose thresholds on their designated roles. Audit test-role accesses and the artifact manifest. Hold on train/serve transform, label or calibration skew. Check cache isolation independently, using a scope- and revision-bound key. Re-evaluate on a newly frozen untouched set if test information influenced selection.
  Refreeze performs the full file and duplicate census. Smoke and overfit
  open training files, warm training opens training and calibration files,
  and export parity opens calibration images. These stages check manifest
  metadata for all roles. The evaluator validates the frozen candidate and
  claims its single attempt before opening test assets. Generated regressions
  reproduce the previous early reads and check that only one concurrent
  caller opens test images or masks.
  [Colab run order](COLAB_GPU_SEGMENTATION_RUNBOOK.md#run-order)
- **Resumed run provenance.** Colab checks the exact attached project ZIP,
  data ZIP, authorization and LoRA rank against its persistent run binding.
  The notebook regression resumes a matching fixture and stops before
  dispatch when registered inputs or the selected output directory change.
  [Resume handoff](COLAB_UPLOAD_HANDOFF.md#change-decision)
- **Case-time leakage.** The live API and offline envelope now end the
  evidence lookback at the case time. Regressions cover future sensor values,
  future camera context and late lab reports, with positive checks at both
  window boundaries. Use the historical data-availability clock for field
  replay where it differs from the observation clock. [Case evidence rules](STAGED_WATER_RISK_PLATFORM.md#decision-path)
- **Defect escape and schedule slippage.** At each release candidate, record confirmed defects found before release and defects first found during the same agreed post-stage window. Escape rate is escaped defects divided by pre-release detections plus escaped defects, excluding duplicates, with the count and severity alongside it. Report zero-denominator as unavailable. Target zero S0/S1 escapes. Track planned and actual gate dates and deferred cases separately. When an exit gate slips, record the failed evidence, accountable owner, dependency and new date with scope and approval unchanged.

Cache correctness matters more than hit rate. Bind reusable results to source/manifest digest, identity and authorized scope, model/preprocessing revisions, policy/index revision, language, provider/model, prompt and response schema as applicable. Keep redacted hit, miss, stale rejection and latency metrics. Test tenant identity separately from basin filters. A managed multi-utility profile needs scoped tokens and evidence inventories, store isolation, resourcing and retention tests before use. [Scoped retrieval and cache design](NATIVE_RAG_INTEGRATION.md)

## Current goals and dependencies

| Goal | Dependence on HydroShield | External dependency and current state |
| --- | --- | --- |
| Internal evidence walkthrough | Required for the dashboard, replay and QA. Runs on the locked local runtime and frozen fixtures. | No utility feed, cloud runtime or model provider is required. The [moderator packet](thesis_ops/DASHBOARD_ALPHA_UAT.md) is ready. Human reviewers still need to complete the tasks. |
| Learn whether the camera model can recognize water | Required for the review validator, LoRA training, grouped evaluation and ONNX checks. The first ten-image run measures learnability, followed by the calibration and locked tests. | The 22-group human decision unlocks refreeze. The full run needs T4 capacity, pinned model weights and documented authorization. Target-site data and independent labels determine whether performance transfers. |
| Measure acknowledgement delay at Mt Crosby | Required for reconstruction, matched comparison and auditable metrics. The turbidity rule and operator loop work independently of camera training. | Seqwater must supply the baseline and approve the study. HydroShield must gather its own matched human outcomes. A camera contribution needs its own authorized comparison. |
| Release a qualified camera checkpoint | Required for digest verification, inference, documented failure behavior and rollback. A signed receipt can display the public held-out score for that revision. | Independent evidence review and a named release owner are required. Field use also needs a named device, authorized site inputs and target validation. |

## Roadmap, resources and entry/exit gates

Estimates are working-day ranges after the entry condition is met. Scheduling depends on reviewer availability, GPU allocation, data permission and labeling. The current resources are the Desktop source and separate data workspace, local Python/test and ONNX setup, an existing Colab T4 workflow, audited public pairs, generated fixtures and the local dashboard. One person can cover implementation across several roles. Independent evidence and release sign-off require named people.

| Gate and estimated time | Entry, owner and resources | Measurable exit and claim |
| --- | --- | --- |
| A · Compact local demo and QA baseline · 1–2 days | Current source, local Python/Chromium, fixture API, frontend and QA engineer. | UI-01/API-01/SYS-01 and advertised card discovery pass on the rebuilt demo. No open S0/S1 in the demonstration scope. Measured indicators and HOLD states display their basis. Alpha UAT receipts remain a separate validation check. |
| B · Reviewed research training data · 0.5–1 day after reviewer starts | Data steward plus accountable visual reviewer, 22 contact sheets, label contract and existing run authorization. | Decision validated for 22/22 groups, signed review receipt, documented exclusions, refreshed pair audit and zero cross-role overlap by approved relation, data ZIP and current project SHA registered together. No generalization claim. |
| C · Supervised LoRA feasibility · 1–2 days after B and GPU access | ML engineer, T4 session and persistent Drive storage, pinned B0 revision, reviewed ZIP and authorization. Budget one planned LoRA run and one declared baseline comparison. | Locked runtime and synthetic resume, live smoke, ten-image gate, complete losses/gradients and calibration curves, and exact frozen artifacts. Stop on failed learnability. Keep any comparison on calibration with fixed metrics and denominators. |
| D · Candidate eligibility and staging · 1–3 days after C | ML engineer, independent evidence reviewer, named target runtime, ONNX and FastAPI test harness. | Pre-test parity, once-only locked evaluation, documented uncertainty, signed profile thresholds, stress/endurance and rollback receipts. Candidate may remain a research artifact due to domain and coverage gaps. |
| E · Authorized target data and model evaluation · initial 2–4 weeks after access | Utility owner and data steward, camera and station identities, labelers plus independent adjudicator, capture/export permission, agreed holdout design. | 100% provenance and scope coverage, all critical strata represented per agreed count, zero cross-group leakage, and independently held-out dry-scene and waterline error within pre-registered limits. Collect more data if intervals are too wide. |
| F · Internal alpha and bounded single-site beta · 1 week alpha, then 2–4 weeks observation after authorization and E where camera is included | Product owner, duty staff, study owner, security reviewer and separate release owner, plus an approved baseline, operator capacity and rollback owner. | Alpha passes no-hint scenarios. Beta meets VAL-01 on the agreed denominator and time horizon with signed release and no open S0/S1. Authorized beta is read-only shadow evaluation. Decide continue, revise or stop in writing. |

For a candidate handoff attach the source and input digests, exact environment, test matrix with pass/fail/blocked/skipped, and approval and rollback owners. Build QA records one decision per scope: local demo, research model, staging candidate, or authorized shadow. Release verification binds the approved detector/model, policy, calibration, evaluation and approved scope. The research-only package and serving authority are separate artifacts. [Deployment profile and authority](ADR-011-DEPLOYMENT-PROFILES-AND-GOVERNED-AGENTS.md) · [Release and rollback controls](ML_LIFECYCLE_AND_ERROR_HANDLING.md)

## Assumptions and gaps to validate

| Assumption or gap | Why it changes the decision | Owner and evidence needed |
| --- | --- | --- |
| Named research executive and intake operator still need the proposed workflows | Navigation can pass while the product solves an infrequent or low-value task. | Product owner interviews a named decision owner about the last actual decision and workaround, then runs no-hint alpha tasks. |
| Human duplicate review and refreeze are pending | Similar frames can inflate scores and the Colab inputs cannot certify reviewed lineage. | Accountable reviewer and data steward provide 22/22 visually reviewed dispositions and the validator-produced refreeze receipt. |
| The published camera labels transfer to a fixed intake camera | Current dataset is maritime, without dry or condition-tagged frames or verifiable capture independence. | Utility data steward confirms permission and terms. ML reviewer samples from grouped target events, uses blind independent masks and reports coverage and uncertainty. |
| Target camera confidence supports selective review | Target serving requests human review. The offline fitter binds the ONNX score, calibration roster, thread count and runtime. A separate test measures coverage and accepted error on independent events. | Data owner approves target rosters with both water and whole-frame dry labels, plus a controlled claim directory. ML engineer fits the threshold. An independent reviewer checks coverage, review load and accepted error by event, class and camera. [Study procedure](evaluation_contract.md#camera-confidence-study) |
| LoRA can improve boundary utility within the measured compute budget | Boundary quality, trainable weight count and export size are independent measures. | ML engineer compares frozen calibration Boundary F1, water IoU, trainable count, duration and peak GPU memory. Record served ONNX size separately. |
| Camera capture custody and scope are sufficient for single-site staging | The signed capture index binds each frame's path, bytes, capture time, camera and approved station. Synthetic tests cover wrong stations and changed bytes. | Utility data owner supplies authorized capture records and validates station registration, clocks and incoming-frame custody before field use. [Vision capture contract](DATA_MODEL_SERVICE_READINESS.md#vision-capture-contract) |
| Sidebar wording, indicator thresholds and accessibility work for users | Fixture values and single-device check leave discoverability and interpretation open. | UX and QA execute UI-02 on representative devices and with keyboard-only interaction. Preserve failed scenarios and retest. |
| A release owner and immutable source revision can be named | A locally hashed ZIP proves checkout contents at a moment in time. The signed release workflow needs controlled source and distinct approval. | Project owner selects the approved source authority, release identity, reviewer and recovery process. |
| Actual station workload, SLOs, recovery time and rights are defined | A utility profile depends on the site's actual traffic and triage capacity. | Study owner, operators and runtime owner agree traffic, hardware, retention, timing, failover and workload limits, then execute PERF-01 and VAL-01. |
| Mt Crosby matched outcome records and source authority are pending | Synthetic comparison verifies guardrails and joins. A utility improvement claim requires matched outcomes from actual operators. | Seqwater data owner confirms the point, reads, historical rule and permits. Independent reviewers confirm events, calendar and adjudications. Capture HydroShield's own matched acknowledgement and review outcomes. Intake comparison (`outputs/Mt-Crosby-matched-workflow-benchmark.md`) |
| Optional tools and partner integrations are ready for their target environment | Local Chromium, model-free ADK and TensorFlow CPU checks passed. NVIDIA execution and live partner profiles need separate evidence. | QA records dependency versions, authorization and measurements for every required named profile. |
