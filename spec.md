# HydroShield specification

This page says what HydroShield is building and what it must never do. The linked documents hold the details and win if this page differs.

## Goal

Help a municipal water team decide whether to investigate a change in raw-water turbidity or a gap in the sensor feed. The reviewer sees the readings, their age, the rule applied and who can act next. The first customer is a water utility. See the [README](README.md) and the [product requirements](docs/PRODUCT_REQUIREMENTS.md).

## Status

HydroShield is a research prototype. The intake cases are synthetic, the demo policies are examples, and there is no approved operational release. See [current limitations](docs/CURRENT_LIMITATIONS_AND_NEXT_STEPS.md).

## What it must do

| Requirement | Where it is defined |
| --- | --- |
| Ask for a review only after two valid scheduled readings above the 30 NTU demo limit, the latest at most two minutes old | [Scenarios](docs/SCENARIOS.md) |
| Hold a case when a reading is missing. A lab result cannot fill a missing sensor slot | [Scenarios](docs/SCENARIOS.md) |
| Check each evidence source on its own before joining them | [Staged risk config](configs/staged_water_risk.yaml) |
| Let fixed rules decide. Agents may suggest a listed step, add a hold or ask for more evidence | [Walkthrough](docs/WALKTHROUGH.md#how-a-case-is-decided) |
| Keep a person in charge of each decision, with a receipt in the record log | [ADR-022](docs/ADR-022-AGENT-RECORDS-AND-SEARCH-STORE.md) |
| Show each role only the actions it may take, and check this on the server | [Walkthrough](docs/WALKTHROUGH.md#1-choose-your-role) |
| Answer policy questions only from the listed scenarios, with sources | [Scenarios](docs/SCENARIOS.md) |
| Work without an AI key, using the fixed rules | [Deployment](docs/ML_DEPLOYMENT.md) |
| Preserve the exact replay result across Python and Rust, including delayed and conflicting arrivals | [Replay contracts and evaluation checklist](docs/REPLAY_PERFORMANCE.md) |

## What it must never do

- Say that water is safe, contaminated or compliant. Every result is a risk signal that people and a laboratory must confirm. The config calls this limit `RISK_SIGNAL_ONLY_HUMAN_AND_LAB_CONFIRMATION_REQUIRED`.
- Release a hold through an agent or a role. A hold ends only when the missing evidence arrives.
- Control plant equipment or send public warnings.
- Use a satellite or camera result as anything but context. The [satellite model](docs/MODEL_RESULTS.md) is for research only.
- Call an AI provider from the FastAPI service or from training. See [ADR-013](docs/ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md).

## How success is measured

The first pilot asks whether a qualified case gets acknowledged sooner without adding false reviews for each eligible station-day. See [current evidence and open decisions](docs/PROJECT_PHASE_REVIEW.md).

### Local replay performance

The local replay worker accelerates the synthetic intake rehearsal and the preparation of historical sensor windows and public buoy examples. The default engine uses Rust for sufficiently large batches only after a matching local evaluation passes. A missing, changed or unmeasured worker uses the Python reference. A failed worker request stops the calculation. No partial result may be published.

All measured repetitions must preserve output identity. The minimum median speedups on the defined local workloads are 5× for arrival replay, 1.05× for rolling windows and 1× for public buoy preparation. The [evaluation protocol](docs/REPLAY_PERFORMANCE.md) defines each workload, the interpretation of elapsed time and the fallback procedure. [System overview](http://localhost:8765/#system) shows the current build and last matching evaluation.

Only anonymous slot positions, window widths and state flags cross the local worker pipe. Source authority, signed sessions, validation, eligibility dates, evidence checks, acknowledgements, hold rules and human decisions stay in the existing Python services. A timing result cannot authorize a release, training run or field deployment.

## Where to go next

- **Build:** [MVP architecture](docs/MVP_ARCHITECTURE.md), [diagrams](DIAGRAMS.md) and [endpoints](docs/ENDPOINTS.md)
- **Try it:** [product walkthrough](docs/WALKTHROUGH.md)
- **Work on it:** [agent and project rules](AGENTS.md)
