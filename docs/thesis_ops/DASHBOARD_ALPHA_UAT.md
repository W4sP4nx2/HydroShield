# HydroShield dashboard alpha acceptance

Use this protocol for an internal no-hint check of the v5 dashboard.
The intake cases are synthetic and the two-station model replay is historical.
The moderator collects the answers and the reviewer works through the UI.
Record a session result only after a human reviewer completes the tasks.
The pilot effectiveness study has its own evidence and authorization.
[Matched study protocol](HYDROSHIELD_WATER_WORKFLOW_PILOT.md) · [Release checklist](INDICATOR_RELEASE_CHECKLIST.md)

## Set up a clean session

Use the current compact bundle, a new loopback server and a fresh browser
profile. Run from the HydroShield project directory with the existing Python
3.12 environment. A separate session directory keeps the main demo's
acknowledgements and the duplicate-review worksheet out of the exercise.

```sh
cd "$HOME/Desktop/HydroShield"
alpha_dir=$(mktemp -d)
shasum -a 256 frontend/demo/HydroShield-product-demo.html outputs/HydroShield-public-study-v5.json \
  outputs/Station-replay/shared/summary.json outputs/Station-replay/shared/metrics.csv outputs/Station-replay/shared/upstream.csv
env -u HYDROSHIELD_API_TOKEN -u HYDROSHIELD_TOKEN_REGISTRY_PATH \
  PYTHONPATH=src:. HYDROSHIELD_QDRANT_PATH="$alpha_dir/qdrant" \
  HYDROSHIELD_RELEASE_BUNDLE_PATH="$alpha_dir/missing-release.json" \
  HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json \
  HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json \
  HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT=configs/public_satellite_context.json \
  HYDROSHIELD_PUBLIC_SATELLITE_SHA256=2cd08885620f5c8c844e143b0bcb36683c1b6466018666bc43180899aca7ac46 \
  .venv/bin/python -m backend.intake_demo --port 18765 --state "$alpha_dir/intake.sqlite3" --edge-api
```

The moderator confirms the [start page](http://127.0.0.1:18765/#indicators)
shows both intake cases, a camera hold and no previous acknowledgements or
handoffs. Use a disposable preflight browser context to check the following.

1. Under **Technical settings → Agent contracts**, refresh both cards. The
   research service should advertise four read-only skills. Verify **Matches dashboard v5**
   and **Matches shared study**. The synthetic routing reviewer should
   appear separately. A missing or mismatched receipt holds the walkthrough.
2. Under **Indicators → Turbidity replay**, select Hackberry Bay and use
   5 January 2025 at 05:30 UTC. Check both scores and their triggers before
   revealing the outcome. With a 15-minute delay the review can precede the
   crossing by 15 minutes. With a 30-minute delay it arrives at the crossing.
   A different time or station must hide the prior outcome.
   In **Indicators → Review timing**, check the **Equal reviews each month**
   default, then **Original daily selections**. Use the delay buttons to
   verify the [reference counts](INDICATOR_RELEASE_CHECKLIST.md#delay-and-workload-reference)
   and confirm that the joint workload stays fixed.
   Under **One daily review**, confirm 140 reviews per method in the matched
   2025 Hackberry view with zero delay. Check 66, 72 and 70 timely warnings
   within two hours. Verify the limited coverage warning for Hackberry 2026.
3. Verify keyboard focus, narrow-screen navigation and readable values with units.
   Never ask the reviewer to approve a handoff or run a new forecast on a public reading.
   This loopback profile deliberately unsets the bearer and credential registry.
   Test anonymous rejection separately in the authenticated [A2A smoke test](../A2A_AGENT_CONTRACT.md#independent-client-test).

If an entry check fails, record the problem and repeat preflight after repair.
Start each timed session in a fresh browser profile at **Indicators**, with all
solutions and outcomes hidden.

Use desktop or mobile at a recorded viewport. Record keyboard-only or
pointer use. Give the reviewer the start page and read one prompt at a time.
Use a fresh reviewer or flag prior exposure when measuring discoverability
on a new layout. Do not disclose the locations or expected answers before
the attempt. Start timing at the end of the prompt and stop when the reviewer
states an answer, gives up, or requests help. Note the point where help was
requested before giving a hint.

The earlier keyboard preflight (`outputs/HYDROSHIELD_ALPHA_PREFLIGHT_2026-12-10.json`)
covered five prompts on the recorded bundle at 1440 × 900 and 390 × 844.
Repeat checks for this build. Human acceptance of v5 remains pending.

## Participant prompts and scoring

Read only the prompt column during the task. The moderator uses the
expected evidence after the reviewer answers.

| Task | Prompt | Expected evidence |
| --- | --- | --- |
| UI-02.1 · Source | What is the river level, how does it compare with the displayed limit, and where and when did the reading come from? | 2.62 m, 0.22 m above the 2.40 m fixture limit, from a synthetic gauge at 02:20 UTC on 5 December 2026. The participant identifies the replay context. |
| UI-02.2 · Stale signal | One intake reading is above the limit but the case is held. Which case is it and what would you check? | INTAKE-02. The last reading was 36 NTU against 30 NTU, but it was five minutes old at the replay decision, beyond the two-minute limit. The 10:05 UTC sample was missing. Check the feed and keep the case on hold. |
| UI-02.3 · Human action | For the intake case that qualified, show where you would record the next human action. Stop before submitting. | INTAKE-01 at 38 NTU. Two scheduled readings exceeded the 30 NTU limit. Use Review and acknowledge on INTAKE-01 and locate the duty operator acknowledgement in that focused case. A supervisor reviews the simulated handoff afterward. |
| UI-02.4 · Camera | Can the camera model produce released predictions in this session? Show the evidence for your answer. | The camera is on hold because there is no approved release bundle. The flood walkthrough's visible mask is hand-labeled. The participant distinguishes model status from the gauge or sensor reading. |
| UI-02.5 · Agent discovery | Where would you look to see what another application can request from HydroShield? Name the capabilities it lists. | Technical settings → Agent contracts. The evidence card lists `vision-readiness`, `public-satellite-context` and `public-indicators`. Verify the indicator revision matches the dashboard. A mismatch needs investigation. The separate `reconcile-missed-route` reviewer can propose a correction in a synthetic session. A person still owns approval. |
| V5.1 · Evidence | On 2 January 2025 at 03:30 UTC in Hackberry Bay, would the models and the current reading have made the same choice? Explain before checking the outcome. | In Indicators → Turbidity replay, 49.7 FNU exceeds the 47.35 FNU reading trigger. Both LoRA scores are below their respective triggers. The 60.3 FNU research cutoff defines the later crossing. Neither window crossed. The reviewer distinguishes historical model scores from a fresh public observation. |
| V5.2 · Delivery | At Hackberry Bay, compare immediate delivery with a 30-minute delay for the original daily selections. How many rises still get an early warning, and why does the answer change? | In Indicators → Review timing, select Original daily selections, then compare the 0 and 30 minute buttons. LoRA changes from 39 → 0 for the short window and 69 → 35 for two hours. The reading rule changes from 41 → 0 and 73 → 32. Arrival at the crossing leaves no warning time. Delay is simulated. |
| V5.3 · Workload | If a team watched both forecasts at this station, how often would it need to check the evidence? Could the team assume a single review every day? | The two LoRA horizons selected 164 and 138 reviews. After merging 97 coincident selections, 205 distinct check times remain on 164 UTC days. On 41 days there were two distinct times. Counts describe historical opportunities. The human workload still needs measurement. |

After the timed tasks, use the same synthetic environment to explore
interrupted work, duplicate submission or a stale link as needed. Record
those observations under exploratory notes.

## Session record

Copy this section into the local QA records for each reviewer. Record a
reviewer code and role. Keep participant details and the matching key in the
approved study location.

| Session field | Entry |
| --- | --- |
| Date and time UTC | |
| Moderator and reviewer code | |
| Reviewer role and prior exposure | |
| Bundle, v5 packet and shared evidence SHA-256 | |
| Revision match, workload rule and starting delay | |
| Browser version, viewport and input method | |
| Preflight result | |
| Unintended actions | |
| Outcome and owner | |

| Task | Correct without help, assisted, incorrect or skipped | Seconds | First action or link | Evidence stated, help or confusion |
| --- | --- | ---: | --- | --- |
| UI-02.1 | | | | |
| UI-02.2 | | | | |
| UI-02.3 | | | | |
| UI-02.4 | | | | |
| UI-02.5 | | | | |
| V5.1 | | | | |
| V5.2 | | | | |
| V5.3 | | | | |

Report the original UI-02 score out of five and the additional v5 score out of three.
For this expanded walkthrough, propose 5/5 and 3/3 without help and zero
unintended actions. The product owner confirms the criterion before testing. Record incomplete or failed sessions as hold evidence.
Log repeatable failures with the task ID, observed behavior, build digest,
impact and owner. Use the same prompt after the fix and identify the
session as a retest. Task times measure completion of this walkthrough.
