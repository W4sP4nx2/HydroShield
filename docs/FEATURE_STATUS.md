# Feature status

Checked on 17 December 2026. Each stage has one table: **collect, summarise, conclude**. Every water case in the product is synthetic. No utility data is used.

| Label | Meaning |
| --- | --- |
| Real | Measurements or images that someone else published |
| Synthetic | Works, but on readings or cases written for the demo |
| Simulation | Shows a step that does not really happen |
| Research | Real or public data that may not decide a case |
| Tool | Product code that does not depend on water data |
| Guidance | Text that explains the product |

## 1. Collect: get the data and check it

| Feature | Label | Data | Test |
| --- | --- | --- | --- |
| Intake cases, Water operations, SCADA feed status | Synthetic | Scenarios in `backend/intake_rehearsal.py` and the page | `test_intake_rehearsal.py` |
| Cybersecurity | Synthetic | Sample feed status, read-only | `test_synthetic_labels.py` |
| Hackberry Bay gauge | Real, provisional | Live USGS | `test_usgs_gauge.py` |
| Savages Crossing gauge | Real, unavailable when checked | Live Queensland WMIP | `test_public_gauge.py` |
| Satellite evidence | Real, background only | NASA rain, Sentinel-1, Sentinel-2 | `test_public_satellite_receipt.py` |
| Camera water model | Synthetic | Trained on generated frames | `test_edge_vision.py` |
| Duplicate review | Tool, local | MaSTr1325 | `test_duplicate_review.py` |
| Earth Engine | Off | Needs a Google Cloud project ID | `test_earth_engine.py` |

## 2. Summarise: indices, scores and charts

| Feature | Label | Data | Test |
| --- | --- | --- | --- |
| Water index and SegFormer | Research | Sen1Floods11. See [Model results](MODEL_RESULTS.md) | `test_sen1_optical.py`, `test_intervals.py` |
| Public indicators | Research | Frozen public study | `test_public_study.py` |
| Turbidity replay, Review timing, One daily review | Research | 13,572 USGS readings, 2025 | `test_rise_replay.py` |
| Flood review | Synthetic | Invented gauge and a drawn camera view | `test_intake_demo_browser.py` |
| Pilot results | Simulation | Invented pilot | `test_pilot_comparison.py` |
| Framework comparison | Simulation | 30 invented cases | `test_agent_engines.py` |
| Hydro chat | Synthetic, with separate background | Scenarios, plus UN water reports | `test_hydro_chat.py`, `test_hydro_models.py`, `test_start_browser.py` |
| System overview | Tool | Real counts of synthetic cases | `test_system_overview.py` |

## 3. Conclude: rules, agents, a person, a record

| Feature | Label | Data | Test |
| --- | --- | --- | --- |
| Intake rehearsal and Case review | Synthetic. The referral is a simulation | Scenarios | `test_intake_demo_browser.py` |
| Agents on intake, flood and water cases | Synthetic | `backend/signal_cases.py` | `test_agent_flow.py` |
| Agents on SAT-01 and SAT-02 | Research, always on hold | Two real Sentinel-2 scenes | `test_satellite_agent.py` |
| AI suggestions | Synthetic | Visitor's own key. Fixed rules answer without one | `test_agents.py` |
| Handoffs, bell and action cards | Synthetic | The same cases | `test_handovers.py`, `test_alerts.py` |
| Records, receipts and downloads | Synthetic | Redis on the public site, SQLite locally | `test_agent_records.py` |
| Intake decisions | Synthetic | Redis on the public site, SQLite locally | `test_shared_intake.py` |

**Around the stages:** sign-in, account settings, languages, the API playground and MCP are tools. NIST controls, [scenarios](SCENARIOS.md) and the [walkthrough](WALKTHROUGH.md) are guidance.

**Not built:** a real utility case, site limits in `configs/site_bands.yaml`, a camera model trained on real frames, control of equipment, and email or text alerts.

## Numbers that change a decision

| Check | False alarm (Type I) | Miss (Type II) | 95% interval | Decision |
| --- | --- | --- | --- | --- |
| Holds in the 30 synthetic cases | 0 of 8 | 0 of 22 | False alarm up to 32%, miss up to 15% | Rules work as written. No claim about real cases |
| Attack data BATADAL, main check | 0 in 46 days | 5 of 5 | Found: 0% to 43% | Not fit for use |
| BATADAL, exploratory check | 0 in 46 days, and 38 alerts in unlabeled hours | 1 of 5 | Found: 38% to 96% | Five attacks are too few. Research only |
| Pilot (synthetic) | 3 in 12 station-days, 0.25 per day | 2 events | 0.05 to 0.73 per day | Stays on hold. The target of 0.10 lies inside the interval |
| MNDWI, US flood | 16.9% of its water is wrong | 9.4% of water missed | IoU 70.0% to 81.5% | Keep |
| SegFormer, US flood | 5.9% of its water is wrong | 15.8% of water missed | IoU 73.0% to 84.7% | Research only |

- **Holds prefer a false alarm to a miss.** An extra check costs staff time. A miss could reach customers.
- **A real pilot needs at least 37 station-days** without a false review to show a rate below 0.10 per day.
- **A reading outside its limits is a signal, not proof.** Only a qualified laboratory can confirm contamination.
- **Only new evidence changes a hold.** An approval or an AI answer is not evidence.

Shares use the Wilson interval and rates the exact Poisson interval.

[Datasets](DATASET_DEEP_DIVE.md) says what each sample stands for. `tests/test_synthetic_labels.py` checks the labels on the screen.
