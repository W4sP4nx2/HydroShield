# Datasets and the product pipeline

Counted on 17 December 2026 from `HydroShield-data`, which stays outside Git. "License not recorded" means that you must confirm it before any use outside local research.

**No dataset here stands for a drinking-water utility.** The product runs on synthetic cases, and fixed rules decide them. Real data supports research and background only.

## 1. Collect: what each sample can and can't show

| Dataset | Kind | Sample | Stands for | Main bias or limit | License |
| --- | --- | --- | --- | --- | --- |
| Demo and review cases | Synthetic | 6 dashboard and 24 test cases | Nothing outside the demo | We wrote them | Project |
| Sen1Floods11 | Real, labeled by hand | 446 images, 11 floods | Floods seen from space, 2016 to 2019 | Floods and clear skies only. 11 events, not 446 | Described as CC BY 4.0. The publisher has no license file |
| MaSTr1325 | Real, labeled by hand | 1,325 camera images | The sea from a small boat | Never dry, not a river. 22 groups may be duplicates | CC BY 4.0 |
| USGS Hackberry Bay | Real | 13,572 readings, 2025 | One Louisiana station | One site, one year | US public domain |
| BATADAL | Simulated | 8,761 normal hours, 5 attack periods | One test network, C-Town | Five attacks. 95% of the second file has no label | Not recorded |
| Blumenau rain and satellite | Real | 48 half-hours, 2 scenes | One event in Brazil, 2023 | Background only | Open data |
| Brisbane enterococci | Real | 3,630 lab results, 15 years | Recreation sites | Not drinking water | CC BY 4.0 |
| Colmslie buoy, Brisbane | Real | 68,159 rows | One river buoy | 211,638 empty cells | Not recorded |
| Kaggle Water Potability | Not proven | 3,276 rows | Unknown | No place, date or method. 1,434 empty cells | CC0 |
| LeakDB and Cyprus repairs | Simulated, real | 600 networks, 6 areas | Leaks in pipes | No water quality | EUPL 1.2, CC BY 4.0 |
| GEOID-Flood and FloodPlanet | Real | 32 tiles, 65 files | Floods, mostly radar | Small samples | CC BY 4.0, CC BY-SA 4.0 |

The other folders hold small or unchecked copies that no feature uses.

## 2. Summarise: the satellite images

| Set | Images | Floods | Share of water | MNDWI IoU |
| --- | --- | --- | --- | --- |
| Training | 189 | 9 countries | Mixed | 56.7% |
| Validation | 70 | The same 9 | Mixed | 59.6% |
| US flood test | 67 | USA, May 2019 | 4.6% | 76.5% |
| Official test | 82 | The same 9, plus 14 images of the US flood | Mixed | 66.6% |
| Bolivia test | 13 | Bolivia, not seen in training | Mixed | 54.7% |

- No US or Bolivia image was used for training. We also left out images with fewer than half of their pixels labeled.
- Water is rare, so we report IoU. A map without any water would be 95% accurate on the US flood.
- The set's 4,385 automatically labeled images were not used. Their labels come from a water index.
- Larger sets were not downloaded. S1S2-Water (CC BY 4.0) needs 165 GB. WorldFloods v2 needs 310 GB and forbids commercial use.

## 3. Conclude: from data to a decision

```mermaid
flowchart LR
  accTitle: From data to a decision in HydroShield
  accDescr: Synthetic readings go through quality checks and fixed rules, then to the agents and a person, and the decision is recorded. Satellite images go through the water index and SegFormer. Their result joins the case as research and always keeps it on hold.
  readings[Synthetic readings] --> checks[Quality checks] --> rules[Fixed rules] --> agents[Agents suggest] --> person[Person decides] --> record[Record]
  images[Satellite images] --> index[Water index and SegFormer] -->|research, on hold| agents
```

In words: fixed rules decide which steps are allowed. The agents suggest one of them, a person decides, and the decision is saved. A satellite map joins only as research and keeps the case on hold.

| Step | Code | Runs with |
| --- | --- | --- |
| Get and check images | `cli/fetch_sen1.py`, `cli/fetch_sen1_rest.py` | Command |
| Water index, training, comparison | `cli/score_sen1.py`, `cli/finetune_sen1.py`, `cli/compare_sen1.py` | Command |
| Read a case and apply the rules | `backend/intake_rehearsal.py`, `backend/signal_cases.py` | `scripts/run_demo.sh` |
| Suggest one step | `backend/agents/flow.py`, `crew.py` | The same |
| Decide and record | `backend/agents/records.py` | A person |

Paths that start with `cli/` are in `src/hydroshield/`.

Get the larger satellite set and train again:

```zsh
D=../HydroShield-data
RAW=$D/data/raw/sen1floods11-optical-v1
.venv/bin/python -m hydroshield.cli.fetch_sen1_rest $D/external/sen1floods11 $RAW
.venv/bin/python -m hydroshield.cli.finetune_sen1 $RAW $D/models/segformer-b0-pretrained \
  $D/models/segformer-b0-sen1-optical-v1/manifest.json $D/models/my-new-run --external $D/external/sen1floods11
```

**The MVP needs next:** permitted readings from one utility site, that site's own limits, and frames from one fixed river camera with dry and night scenes.

See also [Feature status](FEATURE_STATUS.md), [Model results](MODEL_RESULTS.md) and [Dataset rules](DATASETS.md).
