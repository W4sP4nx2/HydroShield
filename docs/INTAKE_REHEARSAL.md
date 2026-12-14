# Intake end-to-end rehearsal

The local HydroShield demo links from **Water evidence** to **Intake rehearsal**. The Python evidence engine evaluates synthetic IoT readings, read-only SCADA tags and raw-water bench turbidity. The local SQLite ledger records acknowledgements and handoff approvals against the case's evidence digest.

| Case | Evidence shown | Operator decision | Supervisor approval |
| --- | --- | --- | --- |
| INTAKE-01 | 34 and 38 NTU at 09:00 and 09:05 UTC. SCADA reports a running pump and a current feed. The bench result is 35 NTU for the sampled raw water. | The two readings qualify at 09:05. A duty operator confirms acknowledgement at 09:17 on the rehearsal clock. | The duty supervisor confirms a simulated handoff to the water-quality analyst after acknowledgement. |
| INTAKE-02 | The last observation was 36 NTU at 10:00 UTC. There is no 10:05 sample. SCADA reports a running pump and a held last value. The bench result is 18 NTU for the sampled raw water. | At 10:05 the last observation is five minutes old. The two-minute demo freshness limit is exceeded. The water case stays held and cannot be acknowledged. | The duty supervisor can approve a simulated feed-check referral to the OT lead. The water case stays held. |

The 60-minute cohort stays on **HOLD** because the independently registered stale case counts as a miss. The qualified acknowledgement raises coverage from 0/2 to 1/2. Each handoff leaves coverage unchanged. Repeating an identical decision returns the original receipt. Refresh and service restart retain current receipts for the same browser session. A water-quality handoff also binds the acknowledgement digest. The selected roles are fictional identities for this loopback exercise.

To walk through the two paths, first try choosing **Duty operator** in the stale case's approver control and confirm. The service refuses that approval. Choose **Duty supervisor** and confirm to record the referral to the OT lead. Then enter a demo alias on the qualified case and acknowledge. The water-quality handoff becomes available for a supervisor to confirm separately.

After each update, keyboard focus returns to the affected case. If the
decision is recorded and the case update fails, the page preserves the
confirmation and pauses case actions. **Refresh case state** reads the recorded
decisions and cohort from one SQLite snapshot. Use the same control to check
a decision when its submission response is interrupted.

## What the model actually does

| Component | Function | Verified state |
| --- | --- | --- |
| Intake evaluation and review | Typed IoT, SCADA and lab records share a station and decision time. Two scheduled and valid IoT breaches qualify the intake case. SCADA and laboratory results document context. An abnormal bench result cannot replace a missing online reading in this pilot. | Model calls and external interventions are zero. |
| SegFormer-B0 | The training path prepares 512 × 512 RGB camera frames and paired labels. It learns water versus background per pixel from the supervised masks with cross-entropy plus Dice. | Upstream initialization passed artifact checks. The controlled MaSTr1325 training run has not started. |
| ONNX camera serving | The edge path checks frame quality before inference, restores the water-probability map to the camera geometry, and derives a thresholded mask, water fraction and shoreline. The signed calibration can produce an abstention. | The release gate is closed. The synthetic vision tests cover post-processing and degraded-frame rejection. |
| Gemini and OpenRouter | Optional advisory review and evidence presentation have separate evaluations. | The rehearsal does not load provider credentials or use those services. |

Camera output stays at the target-site validation and release gate. The raw-water turbidity rule and human review remain the path to a water case. The existing flood and passive OT exercises stay available from the overview. [Vision release decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) · Model readiness (`outputs/HydroShield-model-readiness.md`)

## Build and inspect the product

The browser bundle uses the HTML, CSS, JavaScript and frozen evidence receipts
in `frontend/demo`. The Python build embeds these files into one HTML page.
FastAPI serves the same demo on loopback and SQLite records the rehearsal state.

From a fresh shell, install the hash-locked runtime into an isolated
Python 3.12 environment, build the dashboard and open it in a browser.

```sh
cd "$HOME/Desktop/HydroShield"
demo_env=$(mktemp -d)
uv venv --python 3.12 "$demo_env"
uv pip install --python "$demo_env/bin/python" --require-hashes \
  -r backend/requirements-edge.lock.txt
PYTHONPATH=src:. "$demo_env/bin/python" -m hydroshield.cli.build_demo \
  --indicator-receipt outputs/HydroShield-chart-options/figure-evidence.json \
  --formatter-receipt outputs/HydroShield-formatter-wording-audit.json \
  --public-indicator-receipt outputs/HydroShield-public-study-v5.json \
  --station-replay outputs/Station-replay/HydroShield-station-replay.json \
  --shared-summary outputs/Station-replay/shared/summary.json \
  --camera-reference-receipt outputs/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json frontend/demo \
  frontend/demo/HydroShield-product-demo.html outputs/HydroShield-product-demo.html
export HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json
HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json PYTHONPATH=src:. "$demo_env/bin/python" -m backend.intake_demo \
  --port 8765 --state "$demo_env/intake.sqlite3" --edge-api
```

An earlier clean Mac arm64 smoke test installed **49 hash-verified packages** and passed
the dependency consistency check. The rebuilt HTML matched both saved bundles
byte for byte. The loopback dashboard returned HTTP 200 and the unsigned edge
returned the expected HTTP 503 from `/edge/ready` with the vision hold reported
by `/edge/v1/vision/readiness`.

For v5, compare both HTML files and check **Technical settings → Agent contracts** for **Matches dashboard v5** and **Matches shared study**. Open **Indicators → One daily review** for the shared workload comparison (`outputs/Station-replay/shared/README.md`). The indicator revision is fixed at startup. Restart the server after changing the configured study. [Release checks](thesis_ops/INDICATOR_RELEASE_CHECKLIST.md) · Verification results (`outputs/Station-replay/RELEASE_QA_V5.md`)

Open [Indicators](http://127.0.0.1:8765/#indicators). The page shows readings,
their evidence basis and the next review. **Turbidity checks** lets you walk
through the Queensland archive with unresolved site identity using 30-minute readings and the latest
completed two-hour check. Both show coverage and reading age at their own
check times. The two-hour change stays unavailable across gaps. At archive
end the panel shows that the last two-hour check has run.
Chart and source evidence (`outputs/HydroShield-chart-options/README.md`)

**Check public gauge** requests Queensland WMIP observations for the Brisbane
River at Savages Crossing. The panel shows height above gauge zero in metres,
turbidity availability, quality code, AEST (UTC+10) and UTC. The local server
shares one WMIP check per hour across sessions.

In **Indicators → [Review timing](http://127.0.0.1:8765/#timing)**, keep **Equal reviews each month** to compare the same number of reviews across methods in each month. Select a simulated delivery delay. A warning must arrive before a crossing to count as early. Choose **Original daily selections** for the published daily results or **Daily cap at receipt** to reapply the limit after the delay. **Equal reviews for the year** can give different end dates. The joint LoRA workload always uses the original daily schedules. Delay analysis (`outputs/Station-replay/delay/README.md`)

In [Turbidity replay](http://127.0.0.1:8765/#turbidity), select **Hackberry Bay**
and choose **Check latest turbidity**. This optional USGS check shows FNU,
approval status (Provisional or Approved), UTC observation time and check time.
The server shares one USGS check per 30 minutes across sessions.

Both panels update age from observation time and mark readings **Delayed** at
two hours. Only the buttons request publisher data. These observations provide
context only. They never enter the 2025 model replay or the intake workflow.
[Source cadence and verification](DATA_MODEL_SERVICE_READINESS.md#public-river-source-availability)

The **Observation formatter** indicator shows the offline wording and scope
results for the saved SmolLM2 LoRA adapter. The browser bundle embeds only the
pinned counts and status. [Formatter audit](DATA_MODEL_SERVICE_READINESS.md#formatter-wording-and-scope-check)

**Human controls → Case review**
shows the queue and recorded simulated handoffs. **Technical settings**
contains runtime diagnostics, A2A contracts and duplicate review. If a demo is
already using port 8765, pick a different port or open the running demo.

The overview shows each synthetic turbidity reading next to the replay
threshold and its timestamp. The first case shows 38 NTU against 30 NTU and
requires operator review. The second case's last sample was 36 NTU. It stays
on hold because the sample was five minutes old at the decision, above the
two-minute freshness limit, and the 10:05 reading was missing. Approving a
feed referral preserves that hold. The river gauge card and Flood review
show the same synthetic FLD-01 measurement, UTC time and review limit.
The camera packet shows its own timestamp and freshness at the replay
cutoff. Selecting the stale camera keeps the gauge evidence available.

The camera card shows the UTC time when the local service was checked.
Use **Check camera status** on Overview or **Check model status** in Flood
review to refresh both views. A visible Overview or Flood tab refreshes
one minute after each completed check. The timer pauses when the tab is
hidden or another page is selected. A ready model can also show **Model file
missing for restart**. In that case the serving process already loaded the
verified graph. Restore its signed file before starting a new process.
If the service cannot be verified, both
views show it as offline and the prior held-out metrics are cleared.
Before showing release scores, the browser matches the release ID and the
validated manifest SHA-256 from readiness and metrics. A metrics response
without that match leaves the release scores unavailable. Reusing a release
name across two signed revisions cannot carry a score over from the older revision.
For a verified target release, Flood review shows the evaluated frames and
event groups, Boundary F1, dry-frame false positives and warm p95 latency
beside the approved limits. A separately signed public test receipt can add
training date and public diagnostics.

In **Flood review → Camera model**, expand **Published checkpoint benchmark**
for the frozen NVIDIA checkpoint's Photi-LakeIce results, including the dry
frame denominator. The build verifies the full research receipt's SHA-256.
This panel is available offline. Release scores in the same card require
verified evidence from the current HydroShield release.
[Reference run and cohort](research/RESEARCH_SOURCES.md#published-nvidia-checkpoint-reference)

Intake cases appear first on the overview. **Review and acknowledge** opens
the qualifying case and focuses its heading. **Review feed issue** opens the
held case. After an acknowledgement or handoff, **Back to Indicators**
shows the next action or the recorded receipt for that case. The display
uses the reading selected by the intake evidence checks, including on a
held case with a stale reading.

| Status label and color | How to read it |
| --- | --- |
| Teal · Ready, Current or Handoff recorded | The named runtime check, feed check or human action passed in its stated scope. |
| Amber · Review required, Verification pending or Model service on hold | Open the named review or status panel and read the missing evidence. |
| Rose · Evidence hold or Camera stale | The input is missing, unusable or outside a guard. The view explains the next check. |
| Neutral · No rule match | Valid fixture readings did not meet the configured rehearsal rule. |

| Engine | Where it runs | What it returns today |
| --- | --- | --- |
| Intake rules and replay | Typed Python and local SQLite | A qualifying reading, review and acknowledgement receipts, with synthetic pilot metrics. |
| Camera segmentation | Colab T4 for supervised SegFormer-B0 LoRA. ONNX Runtime on the edge for inference. | The app shows the current release hold. The walkthrough mask is hand-labeled. |
| Public satellite evidence | Pinned receipt loaded by the browser and optional A2A skill | Historical source coverage, acquisition dates and evidence gaps. |
| A2A | Local FastAPI, HTTP+JSON | Camera readiness and the configured public satellite receipt. |

The camera starts from the NVIDIA Hub checkpoint and revision in
[the source manifest](../configs/datasets.yaml). The training run binds
the downloaded configuration, weights, reviewed image/mask data and run
authorization by digest. After supervised rank-8 LoRA and calibration, merge
the adapters and export FP32 ONNX. Check logit and mask parity against PyTorch,
score the frozen export on the locked test groups and benchmark the named edge
device. The runtime loads an approved signed local bundle. The training
and ONNX steps are documented in the [CUDA runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md)
and [serving readiness guide](DATA_MODEL_SERVICE_READINESS.md#optional-camera-branch).

## Run locally

```sh
cd ~/Desktop/HydroShield
PYTHONPATH=src:. .venv/bin/python -m backend.intake_demo \
  --port 8765 --state tmp/intake-demo.sqlite3
```

Open [Water evidence](http://127.0.0.1:8765/#water) or the [intake rehearsal](http://127.0.0.1:8765/intake-rehearsal). The demo server binds to loopback and serves a fixed list of frontend assets. Its data input consists of built-in fictional cases. Use a demo alias. The service is separate from the production edge API and its release readiness.

To enable the MaSTr1325 worksheet, append
`--duplicate-review-dir "$HOME/Desktop/HydroShield-data/mastr1325/duplicate-review"`
to the command. Open [Technical settings → Duplicate review](http://127.0.0.1:8765/#duplicate-review)
to inspect the bound contact sheets and export the human review JSON. The
worksheet fields and decision downloads stay in the browser.
[Review and validation procedure](MASTR1325_DUPLICATE_REVIEW_GATE.md#human-procedure)

## Verify

### Connect the existing model API

Append `--edge-api` to the local server command to mount the existing FastAPI
service under `/edge`. Open the Flood review view to inspect its live model
status, or open `/edge/docs` for the existing API contract. The frontend reads
`/edge/v1/vision/readiness` and displays release and ONNX startup status. The current checkpoint
and release hold are shown until the training and qualification evidence passes.

```sh
PYTHONPATH=src:. .venv/bin/python -m backend.intake_demo \
  --port 8765 --state tmp/intake-demo.sqlite3 --edge-api \
  --duplicate-review-dir "$HOME/Desktop/HydroShield-data/mastr1325/duplicate-review"
```

```sh
PYTHONPATH=src:. .venv/bin/python -m pytest -q tests/test_intake_rehearsal.py
```

With Playwright and Chromium installed in the test environment, include `tests/test_intake_demo_browser.py`. Set `HYDROSHIELD_CHROMIUM_PATH` if using a locally installed compatible Chromium executable. The browser test starts Uvicorn on a temporary loopback port and checks the freshness explanation, evidence sources, role rejection, both approval paths, coverage and persistence at desktop and mobile widths. The API tests also cover out-of-scope records, changed evidence digests, idempotency, app restart, and session isolation.

## Replay Mt Crosby East Bank records

Use the local replay to reconstruct the first qualifying turbidity reading and link it to independently verified events, historical reviews and human acknowledgements. For the requested week, use the East Bank raw-water sampling point confirmed by Seqwater and a study window from 29 January 2024 inclusive to 5 February 2024 exclusive in the confirmed site clock. Keep the source extracts unchanged and the case-level receipts in the approved controlled location. Use the [synthetic example](../configs/mt_crosby_replay.example.json) to map the native exports into the normalized JSON schema.

| Input | Required details |
| --- | --- |
| Scope and provenance | Set `data_class` to `utility_historical`. Record the correct sampling-point ID, authorization reference and source revisions. Confirm the utility's permission covers the study. |
| Sensor history and schedule | Retain the native unit, documented quality mapping and explicit ISO 8601 offsets. Use `null` for an empty reading and leave missing scheduled rows absent. Register the grid phase via `schedule.start` and cadence via `interval_seconds`. Include lookback readings before each case window. Use source documentation to resolve timestamps that fall off the expected grid. |
| Rule in force | Supply one effective revision per replay. The command supports upper thresholds `>` and `>=`, a minimum number of consecutive readings, and minimum time above threshold in seconds measured from the first above-threshold reading. When the rule specifies both persistence conditions, both must hold. A rolling mean or multi-sensor rule requires a corresponding implementation. |
| Verified cases and calendar | Supply independent case IDs and disjoint search windows with inclusive endpoints. Enumerate eligible local dates independently, including routine days. Use the public incident reference to identify the relevant register entry. |
| Acknowledgements | Mark each case's log `complete` or `unavailable`. Preserve the case ID, action, timestamp, role and authentication status. The clock stops at the first authenticated human acknowledgement by a duty operator or water-quality analyst. Set the agreed cutoff and follow-up horizon, including log entries in follow-up after sensor coverage ends. |
| Adjudicated reviews | Give each episode a stable ID and an independent `requires_review` verdict. Link a verified case where applicable. Use an empty list for a complete export containing zero reviews and `null` for an unavailable or incomplete export. A complete review log requires an observation cutoff at or after the exclusive end of the replay schedule. Linked reviews during follow-up count toward event coverage. The review burden counts episodes surfaced within the registered calendar. |

From the HydroShield source directory, set `intake_bundle` to the normalized JSON file and `intake_receipt` to a new file in the approved local records directory.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.replay_intake intake "$intake_bundle" --validate-only
PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.replay_intake intake "$intake_bundle" --output "$intake_receipt"
```

The receipt reports sensor coverage, rule candidates, verified-event detection among evaluable sensor windows, acknowledgement delay and coverage, missed events and false reviews per eligible local station-day. Missing lookback, conflicting readings or ambiguous episode joins leave the qualification clock unresolved. The report distinguishes late, missing, unavailable and pending acknowledgements. If qualification or a mature acknowledgement is unknown, the complete-cohort acknowledgement rate is unavailable. The observed-case summary and resolved-cohort bounds show what the available records support.

For a historical matched comparison, a linked HydroShield review must surface
at or after its qualifying readings reach the workflow feed. Each recorded
HydroShield case acknowledgement must have a warranted linked review at or
before the acknowledgement time. A clock or link conflict withholds the
matched effect estimate. Check the separate replay receipt and source logs
to reconcile the affected records.

### Reproduce the public and synthetic checks

Use `colmslie-workload` for the five-week continuous replay with the same
frozen threshold. Its output retains the weekly counts, slot coverage and
candidate timestamps. Chart and rerun (`outputs/Colmslie-turbidity-dry-run.md`)

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.replay_intake \
  colmslie "$HOME/Desktop/HydroShield-data/data/raw/formatter-sources-2026-12-04/colmslie-official.csv" \
  --output /tmp/colmslie-intake-check.json

PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.replay_intake \
  intake configs/mt_crosby_replay.example.json --output /tmp/synthetic-intake-check.json

PYTHONPATH=src:. .venv/bin/python -m pytest tests/test_intake_replay.py
```

The public check uses the pinned Queensland CSV with unresolved site identity, the clock as printed and the previous week's 95th percentile in FNU. It should reproduce 804 usable slots, 224 incomplete windows, 53 qualifying windows and nine candidate episodes. The synthetic check exercises the case joins and denominators. A combined-model comparison requires a separate evaluated arm on the same independently verified cohort with time-aligned context.
