# HydroShield municipal review

Open [Indicators](http://localhost:8870/#indicators). This is a research and training tool. Its job is to bring a reading, its origin, the applicable rule and missing evidence to one person. No control system, public alert or external support channel is connected.

## What happened in Blumenau

On 18 February 2025 [SAMAE](https://samae.com.br/noticia/2456/chuvas-que-atingiram-blumenau-impactam-o-sstema-de-abastecimento-de-agua) and the [municipality](https://admin.blumenau.sc.gov.br/secao/noticias/111085) reported a rise in Itajaí-Açu intake turbidity during heavy rain. The reported value was 1,800 NTU. The usual mean was below 100 NTU. NTU describes cloudiness. ETA 2 served 24 neighbourhoods and needed extra cleaning stops, reducing treated flow.

The bulletin gives no timestamped sequence, site rule revision, acknowledgement or review duration. It cannot tell us whether a warning would have been early enough or how much time an operator could have saved. A 30 NTU exercise rule cannot fill in this missing history. The previous 2023 rainfall and satellite study, the 2025 bulletin and any newer river campaigns are separate records.

The [São Paulo study](https://arxiv.org/abs/2204.05982) maps flood susceptibility using height above drainage and combines it with exposure and vulnerability from mobility data. The [second link](https://www.researchgate.net/publication/359917699_Flood_risk_map_from_hydrological_and_mobility_data_a_case_study_in_Sao_Paulo_Brazil) describes the same study. Its classes cannot be used as treatment thresholds or impact labels for Blumenau. A future impact layer needs local terrain and independently verified exposure. No mobility data was imported.

## For a water operator

1. In **Overview**, open **Blumenau · Intake report**. Read the date, unit and gaps. **Compare demo policy** asks Hydro to retrieve the exercise rule. The report remains separate. In **Water** the example residual concerns finished water. Missing pH, alum dose and fluoride stay unreported.
2. In [Flood review](http://localhost:8870/#flood), inspect the source before reading the trend. Savages Crossing is a public Australian gauge. The El Niño and La Niña panel gives seasonal context. The River demo advances a simulated clock. Neither the NOAA index nor the historical replay starts an operational case.
3. Select **Rising river → Ask Hydro**. Expand **Source** to check the readings and the placeholder 2.40 m band. The draft identifies the field verification lead. The camera example is a drawing. Switch to **Stale** or **Abstained** to exclude it. A previously prepared drawing must be checked again. The vision step checks service readiness only. No image or pixel count goes to a model provider.
4. In [Water](http://localhost:8870/#water), use **Contamination signal** to see the low residual exercise. Five complaints and a missing lab result leave the case on hold. **Sensor gap** flags the stale intake reading for OT. **Pollution** shows the expired outfall BOD result. There is no discharge decision.
5. In [Satellite](http://localhost:8870/#evidence), select either saved US scene, then **Ask Hydro**. Compare the fractions labelled water with the independent expert label. Coverage and intersection over union (IoU) answer different questions. The analyst must review discrepancies.
6. In [Cybersecurity](http://localhost:8870/#cyber), **Ask Hydro** retrieves ALARM-01. A stale measurement and a communication fault warrant separate OT checks. The sign-in demonstration is a different example. No intrusion is inferred. **Tsunami** under Flood review has no authoritative feed and cannot generate a review.
7. Open **Hydro**. Choose **Policy search**, **LangGraph** or **Google ADK** before asking. The case shortcuts choose LangGraph if search is selected. Check the case, owner, evidence and engine in the draft. **Create review** starts a new review of an existing fixture. Follow it via the bell or [Agentic actions](http://localhost:8870/#agent-contract). Approvals and referrals remain subject to the existing signed role checks. A hold cannot be released here. No ticket goes to a real utility.

## What the measurements support

| Evidence | Measured result | Operational limit |
| --- | --- | --- |
| 2025 Irwin Creek · 5 minute observations | 105,047 of 105,120 approved samples. 104,750 complete ten-sample windows. 104,631 started below 2.40 m. | This is a gauge crossing exercise. A crossing is not a confirmed flood, emergency or municipal alert. |
| Savages Crossing · 2025 | [Existing hourly replay](RIVER_MONITOR.md) at 6,864 origins. One-hour absolute error averaged 2.63 mm using level and rain, 7.65 mm with the previous reading. | Different station, horizon and outcome. Small errors do not demonstrate detection of rare crossings. |
| Electricity | Sydney annual intensity changed by −3.89%. Seoul pumping intensity reproduced to four decimals. | No matching meter pairs for a real intervention. No energy, cost or emissions savings established. |
| Images | Researchers compared masks on labelled public floods. | Segmentation maps visible water. It cannot identify a contaminant, determine potability, predict a tsunami or supply warning lead time. |
| Agent workflows | Tested source routing and receipt holds on fixtures. | Human response time, local protocol compliance and the accuracy of paid model suggestions remain unknown. |

### Early warning

[Irwin Creek at Charlotte](https://waterdata.usgs.gov/monitoring-location/USGS-02146300/) uses USGS parameter 00065. [ADR-025](ADR-025-MUNICIPAL-REPLAY.md) defines the split, exclusions and scoring. Seven contiguous observations inform a 15-minute forecast. Every comparator receives the same history. No future labels cross into the Rust process. An origin is positive if it precedes a crossing within three samples. Event lead uses the earliest true warning for each first crossing. True and false windows can repeat for a single rise. Precision is true windows divided by all warning windows.

| 2025 band | Method | Crossings warned | Median lead | Correct windows | False windows | Precision |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2.400 m · demonstration | Rust trend | 3/3 | 10 min | 6 | 29 | 17.14% |
| 2.400 m | Linear | 3/3 | 15 min | 7 | 15 | 31.82% |
| 2.400 m | Last reading | 0/3 | — | 0 | 0 | — |
| 2.051 m · 2024 p99 | Rust trend | 10/10 | 15 min | 26 | 19 | 57.78% |
| 2.051 m | Linear | 10/10 | 15 min | 24 | 21 | 53.33% |
| 2.051 m | Last reading | 0/10 | — | 0 | 0 | — |

The last reading achieved 99.991% window accuracy on the primary band while missing every crossing. It cannot forecast a rise from below. With only three primary events and a different ranking at the secondary band, neither the band nor the production algorithm should be selected on this year. Keep linear extrapolation as the comparator for another season.

### Electricity

The [NSW regulator's Table A.13](https://www.ipart.nsw.gov.au/sites/default/files/documents/performance_report_-_nsw_water_utilities_performance_2010-11_-_april_2012.pdf#page=92) gives Sydney's annual water asset intensity. Divide kWh/ML by 1,000 to obtain kWh/m³. From 2006/07 through 2010/11 the series is 0.283, 0.273, 0.276, 0.284 and 0.272. The endpoint change masks an intervening rise. Hunter's last value is withheld because the text and table disagree. [Seoul 2020, Table 5](https://www.mdpi.com/2073-4441/16/3/479) gives 133,654,324 kWh for 1,079,674,327 m³ of withdrawals, or 0.1238 kWh/m³. The script transcribes these public aggregates. It never estimates pump performance from city totals.

On **Compare shifts**, Rust computes 120/300 = 0.40 and 150/300 = 0.50 kWh/m³ on synthetic meter pairs. Changing the hourly target does not change consumption. Different delivery, pumping head, missing hours or zero volume block a comparison. To measure savings, collect synchronized power, flow, head, quality constraints and operating hours across matched periods before and after a documented change.

## Technical walkthrough

- The [Neon agent setup](https://neon.com/docs/ai/agent-setup) and [guided import](https://neon.com/docs/import/import-data-assistant) informed the sequence of choosing a tool, previewing data, verifying provenance and confirming a write. This workflow uses existing local stores. There is no Neon account connection, schema migration or hosted database copy.
- The Rust worker computes level and energy quantities. LangChain transformations and Google ADK handle the separate municipal exercise. PostgreSQL keeps its review record. Redis provides a short-lived snapshot. The historical panel reads static aggregates and cannot trigger that worker.
- Hydro searches an in-memory Qdrant sparse BM25 index. The service checks passage digests, tenant, corpus type, keyword coverage and score. Short phrases map to a case or heading and still require a matching passage. Site cases and background are separated. Health and control refusals take precedence. The public bulletin stays outside the synthetic policy index.
- A draft requires both a cited section and a matching held case or a verified research scene. The browser submits a fixed case identifier, question and selected engine. The server rebuilds evidence. A mismatched digest, missing receipt, provider usage or missing hold prevents a success message. An ambiguous write directs the operator to history before a retry.
- LangGraph uses a StateGraph, per-node input types and a hold that can only become stricter. The planner joins independent evidence and camera-readiness results or uses the satellite worker. The brief, triage, challenger, citation checks and guardrail lead to a human interrupt. ADK uses a Workflow, JoinNode, InMemoryRunner and RequestInput with the same case contracts. Rules can bypass model-only steps. Read [engine results](AGENT_ENGINES.md) and [the flow implementation](../backend/agents/flow.py).
- With an explicitly supplied key in a separately enabled workflow, an LLM can propose an allowed next check, cite a fact and flag weak support. The challenger can challenge a recommendation. The service validates the action and citations. Cost-free Hydro never attaches the optional key and refuses a configured server key. For an explicit Gemini-header request about ALARM-01, only the fixed demo passage and a two-choice routing schema go through the Gemini client. A bad enum falls back to the source. The provider tests use a mock transport. No paid or live model quality claim follows.

### Search validation

On revision `2202e07a1d19e8ff`, the first returned heading matched 4/7 short prompts with raw BM25 and 7/7 after routing. Tsunami requests with misleading case words returned no case in 2/4 and 4/4 respectively. Seven additional phrasings scored 4/7 under both paths. One rise description missed, a field-verification question retrieved FLD-01 instead of FLOOD-01 and a map question returned the roles section. These are deliberately small, developer-written checks. Use the exact case ID when a source is ambiguous. A larger evaluation should include operators' own wording with independent labels before operational deployment.

## Training history

The task is to outline visible water for a satellite analyst. SegFormer does not estimate rainfall, river height, turbidity, illness or the time staff take to act. A pixel labelled water can be a permanent river or a flood. Independent field evidence and change over time are still required.

### Data and split

The locked Sen1Floods11 manifest contains 232 pairs. The prior inclusion rule retained 217 and excluded 15. Only India (65) and Pakistan (20) contributed training images. Paraguay (65) provided validation. The US event (67) stayed out of this new comparison. There are two training events, one validation event and many correlated pixels. No labelled Brazilian intake event is in this split.

| Split | Labelled pixels | Water pixels | Water share |
| --- | ---: | ---: | ---: |
| India | 14,636,985 | 1,822,017 | 12.45% |
| Pakistan | 4,510,305 | 321,822 | 7.14% |
| Paraguay | 16,525,154 | 1,349,113 | 8.16% |
| US · prior aggregate only | 17,415,398 | 792,224 | 4.55% |

The upper layers see different mixes of water and land across events. The class proportions and number of independent floods limit how confidently a threshold transfers. Paraguay was already used in selecting the original LoRA checkpoint and is a development set. No independent generalization claim follows from this experiment.

### What the team ran

The [original published export](https://huggingface.co/0xRav/hydroshield-flood-segformer-lora) provides ONNX inference. Training used the verified local adapter and binary head. The [waterline model](https://huggingface.co/siavava/segformer-waterline-detection) describes a 150-class scene model without a validated river threshold for this site. The [81-part archive](https://huggingface.co/datasets/roisincrtai/floodmodel-data) lacked the label guide and license information needed for this exercise. Neither alternative was mixed into the experiment.

1. The approved private notebook (excluded from this release) completed 22 CPU steps in a free private Colab session. It received the model, training identifiers and checksums, and downloaded only the 85 approved pairs. The output SHA-256 was `90de6dc150eb2a89be4bf4845f2ff129b6647a3baed3b03b10fa1f914a124c0d`. The browser did not return a verifiable copy. No score is assigned to those weights.
2. Local CPU runs started with the same verified adapter, seed 42, order and cross-entropy plus Dice loss. Both used a batch size of four for one epoch. The binary head trained at 0.00005 and the adapter at 0.0001. One arm also trained the base encoder at 0.000006 with encoder dropout still disabled. It checked for finite gradients and a changed base weight. Both local frozen runs produced the same digest. First and last batch losses also matched Colab at six decimals, which does not establish byte equality.
3. Frozen training updated 428,034 parameters in 256.22 seconds. Unfrozen training updated 3,747,426 in 88.60 seconds. During the first run this Mac faced heavy memory pressure and swapping. Neither a speedup nor a doubling of compute time can be inferred from those wall times. CPU seconds and consumed electricity are separate quantities.
4. A small logistic regression model used red, green, blue, near infrared, shortwave infrared, NDWI and MNDWI. The combined version added the original LoRA water minus background logit. Both used the same random 2,048 valid pixels per training image, 174,080 samples in total. The head cutoffs (0.45 and 0.40) and MNDWI cutoff (0.18) maximized pooled overlap on the training sample and were saved before opening the validation images. The same training chips were previously used by the LoRA model. This is a development comparison, with no independent calibration split.
5. Products and checkpoints stay separate. Local candidate files and counts are in the ignored `runs/municipal-025/` folder. The UI receives aggregate results only. No checkpoint or threshold was promoted.

### Water mask results

All rows cover the same 65 validation images and same valid pixels. Overlap is water intersection divided by union. Recall counts labelled water found. Precision counts predicted water confirmed by the mask.

| Method | Overlap | Recall | Precision | Missed water pixels | False water pixels |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original LoRA | 28.43% | 38.99% | 51.19% | 823,046 | 501,586 |
| One more frozen epoch | 23.22% | 49.30% | 30.51% | 684,030 | 1,515,033 |
| One more unfrozen epoch | 23.95% | 48.96% | 31.91% | 688,610 | 1,409,125 |
| Spectral features alone | 53.89% | 54.32% | 98.56% | 616,255 | 10,711 |
| Spectral features and LoRA | 57.28% | 58.09% | 97.62% | 565,363 | 19,099 |
| MNDWI above zero | 42.58% | 97.34% | 43.08% | 35,890 | 1,734,939 |
| MNDWI above 0.18 | 60.36% | 74.66% | 75.91% | 341,920 | 319,639 |

The combined model improved overlap by 28.86 points over the original LoRA. The gain attributable to adding LoRA to the spectral inputs was 3.39 points in this experiment. It still missed 41.91% of labelled water. Plain MNDWI found more water at the cost of many false detections. Tuned MNDWI had the highest overlap. A decision to show one method first should consider which missed pixels matter and the analyst's tolerance for false water.

The [earlier larger study](MODEL_RESULTS.md) is distinct. A fully trainable RGB run on 85 images achieved 42.92% validation IoU after 11 epochs with augmentation. A different version trained on 189 images with water indices achieved 79.95% US test overlap against 79.15% for tuned MNDWI. That comparison used a different split and training schedule. Neither the published ONNX adapter nor the new one-epoch experiment represents that larger model.

### Next measurement

Keep the current serving model and display disagreements for an analyst. Lock the method, thresholds and intended cost of a missed detection before evaluating another untouched flood. Repeat over several random seeds and hold out whole events. Collect time-aligned, permissioned Brazilian labels for the specific river reach, sediment, shadows, cloud cover and permanent water. Keep the utility pilot separate. Its required records are raw sampling times, versioned site rules, operator events, actual metered shifts and independent outcomes.

## Reproduce locally

From the HydroShield checkout, these commands use the existing local environment. The optional public download needs no account. Omit it if the monthly CSVs are already present. The replay requires the existing Rust toolchain and worker.

```sh
export PYTHONPATH=src:.:tests
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PROJ_NETWORK=OFF OTEL_SDK_DISABLED=true
.venv/bin/python -B scripts/municipal_sources.py
.venv/bin/python -B scripts/replay_city.py
.venv/bin/python -B scripts/evaluate_support.py
.venv/bin/python -B scripts/optical_history.py
.venv/bin/python -B -m pytest -q tests/test_municipal_replay.py tests/test_operator_support.py tests/test_operator_browser.py
```

For a new CPU comparison, use a fresh folder. The following commands create research outputs and never publish or replace a checkpoint.

```sh
R=$(mktemp -d runs/municipal-repeat.XXXXXX)
.venv/bin/python -B scripts/optical_continuation.py ../HydroShield-data "$R/arms" --compare
for arm in frozen unfrozen
do
    sha=$(.venv/bin/python -c 'import json,sys;print(json.load(open(sys.argv[1]))["sha256"])' "$R/arms/$arm.json")
    option=""
    if [ "$arm" = unfrozen ]; then option=--full; fi
    .venv/bin/python -B scripts/validate_continuation.py "$R/arms/$arm.safetensors" "$sha" $option > "$R/${arm}_stats.json"
done
.venv/bin/python -B scripts/water_fusion.py "$R/fusion"
.venv/bin/python -B scripts/optical_history.py --folder "$R" --output "$R/optical-history.js"
```
