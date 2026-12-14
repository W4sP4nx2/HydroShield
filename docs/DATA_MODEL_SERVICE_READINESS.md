# Data-ready, model-ready and service-ready walkthrough

**14 December 2026.** The [current MVP](MVP_ARCHITECTURE.md) demonstrates two synthetic cases. The [satellite candidate](SATELLITE_EVALUATION.md) failed its comparison. [Camera training](MASTR1325_DUPLICATE_REVIEW_GATE.md) needs human duplicate review. The gates below apply independently to each proposed release.

Status date: 2026-12-13  
Current state: public-satellite research and gated vision feasibility. Utility service readiness remains blocked.

The operational baseline/tuning/release loop and failure responses are defined
in [ML lifecycle and fail-closed error handling](ML_LIFECYCLE_AND_ERROR_HANDLING.md).

## Current phase and exit gates

The Desktop `HydroShield` folder is the canonical source workspace. The
sibling `HydroShield-data` folder holds raw public bundles, frozen manifests,
review evidence and exploratory artifacts. Its model card and training report
describe a partial CPU experiment. Use the controlled receipts and
[ADR-012](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) to establish what the
files support.

| Track | Verified state | Next evidence |
| --- | --- | --- |
| Public-satellite executive view | The September Itajaí/Blumenau package measures 1.675 mm at one IMERG cell. The October flood-day replay verifies 69.225 mm at that cell and 10.76 m in the municipal stage register. A separate GEOID-Flood replay scores eight external activations. | The October case needs a usable co-temporal image and an independent event-extent reference. A named executive reviewer still needs to evaluate the research workflow. [October event alignment](#blumenau-october-event-alignment) · [External radar reference](#satellite-radar-reference) |
| Public water models | Three supervised rank-2 LoRA adapters reproduced across fits. ONNX preserved all 23,119 test classifications. Both turbidity models detected few new rises, including on the external USGS series. | Resolve the Queensland site and time zone. Define a new-rise target and workload with a study owner, then evaluate on new independent data. [Results and limitations](PUBLIC_INDICATOR_PIPELINE.md) |
| Camera waterline | 1,325 paired MaSTr1325 frames and masks. The pre-review manifest contains 1,065 train, 131 calibration and 129 test-role rows. The T4 rank-8 preflight passed uninterrupted and resumed runs on generated tensors. | Review the 22 flagged groups, refreeze, verify the three registered input hashes in live CUDA, then run the real-data smoke and learnability gates. Retain the post-review counts. [Current Colab handoff](COLAB_UPLOAD_HANDOFF.md#current-local-training-snapshot) |
| Utility water and wastewater | The pinned public distribution-system replay covers 178,707 turbidity rows and 87 log entries. Both prior windows were complete for 51 entries on the printed source clock. Target utility scope, qualified lab outcomes and time-aligned logs remain unverified. | Freeze station/tag IDs, timestamps and timezones, units, quality flags, methods, sampling lineage, incident outcomes and operator review denominators for an authorized site. Keep historian, lab, maintenance and security streams separately scoped. [Public sensor and maintenance replay](PUBLIC_BENCHMARK_REHEARSAL.md#mendeley-archive-and-maintenance-log-replay) |
| Defensive OT security | Two publisher-verified BATADAL development sources support a local replay. The exploratory PCA screen covered 4 of 5 approximately labelled windows. | Obtain independently labelled, authorized site telemetry and a new evaluation cohort before reviewing any shadow use. [Defensive telemetry replay](#defensive-telemetry-replay) |
| Service and RAG | The local browser dashboard, fixture API, two default read-only A2A skills and an optional third for public indicators, and scoped Qdrant retrieval are available. Utility feeds and an approved policy corpus remain pending. | Rehearse the fixture workflow locally. Keep actual utility routes gated on approved scope, auditable identity, effective policy and signed release. [Dashboard runbook](INTAKE_REHEARSAL.md#run-locally) · [Agent card](A2A_AGENT_CONTRACT.md) |

MaSTr1325 captures marine USV imagery and has zero genuine dry scenes in the
audit. Its portable masks can test camera learnability. A satellite flood
study needs event-disjoint, georeferenced pre/post observations, reviewed flood
extent references, permanent-water and cloud/nodata handling, and area-based
scores at native spatial resolution. Tile with explicit overlap and retain
transforms. Candidate FloodNet is UAV imagery. The supervised release lists
2,343 images and CDLA-Permissive-1.0. Record the exact approved release, imagery
terms and task mapping before acquisition or use. Great Lakes is catalogued.
The Clear Lake archive is unverified and contains tabular evidence and plots.
See [dataset inventory](DATASETS.md),
[MaSTr1325 publisher](https://vicos.si/resources/mastr1325/) and
[FloodNet supervised release](https://github.com/BinaLab/FloodNet-Supervised_v1.0#dataset-details).

### From checkout to evidence review

1. Start the disposable local workflow using the runbook and enable
   `--edge-api`. Open [Indicators](http://127.0.0.1:8765/), then use
   **Human controls** for case
   review and **Technical settings** for the local API, agent card and data
   review. Follow the runbook to add the duplicate-review pack and the pinned
   public satellite receipt. [Runbook](INTAKE_REHEARSAL.md#run-locally) ·
   [Satellite pin and A2A smoke](A2A_AGENT_CONTRACT.md)
2. Use **Flood review → Camera model** to inspect the API state and the
   release-bound training time, calibration threshold and held-out metrics.
   Unavailable metrics are part of the expected hold. The inference notebook
   exercises the local ONNX path. [Inference notebook](notebooks/hydroshield_onnx_inference.ipynb)
3. Compare traceable source coverage and matched human outcomes before
   claiming workflow improvement. Keep rule exceedance, camera water masks,
   observation formatting and public satellite context traceable to their
   own inputs and purposes. [QA and release gates](QA_RELEASE_ROADMAP.md) ·
   Source-derived figures (`outputs/HydroShield-chart-options/README.md`)

The 11 December checkout passed 660 tests and four subtests, including
loopback Chromium cases. The optional Google ADK check and two Keras runtime
checks were skipped in this uv environment. These results verify the checked
local paths. Model release and utility validation have their own entry gates.

### Freshness and model status for a future shadow study

The proposed 30-minute and two-hour views share one authorized intake feed.
Use the short window to review the most recent eligible reading and its
distance from the frozen same-unit threshold. Use the longer window to review
the trend and eligible coverage across the full window. Both need the station,
source, observation time and last successful fetch. Derive expected slots
from the registered feed schedule. Withhold a trend when the approved
coverage or freshness gate fails. The read window and refresh schedule are
separate from sensor sampling and training frequency.

The Queensland buoy archive tests this before a feed is commissioned. At its
ten-minute sampling rate, 254/336 short windows and 52/84 two-hour windows
contained every scheduled reading. The replay reports the latest eligible
reading, its age at the check and the signed distance to the FNU threshold.
It emits first-to-last change for complete windows and withholds it across
gaps. This tests the display and missing-data behavior on the archive's
source clock. Scheduled checks and receipt (`outputs/HydroShield-chart-options/README.md`)

| At a glance | Evidence and update gate |
| --- | --- |
| Intake evidence | Governed turbidity rule and optional SegFormer-B0 camera context. Show observation age, distance to the site rule and next scheduled check only for a registered feed. Colour supplements an explicit status and action label. |
| Public research and formatter | Show the original observation window and source coverage. The SmolLM2 LoRA formatter passed 40/40 original template cases and 8/16 supported cases on the wording challenge. It gave a supported category to 6/8 out-of-scope inputs. The two-hour view requires its own authorized time series. [Formatter wording challenge](#formatter-wording-and-scope-check) |
| Model quality and revision | Flood review shows signed target Boundary F1, dry-frame false positives and warm p95 alongside the approved limits. The optional signed public test receipt supplies the training date and public diagnostics. The Photi-LakeIce reference has its own published checkpoint panel. A named release owner approves replacements. [Camera dashboard](INTAKE_REHEARSAL.md#build-and-inspect-the-product) |
| Human outcomes and guard status | Show timely acknowledgements over independently qualifying cases, p90 delay, miss count and review load over eligible station-days. Show explicit feed, clock, scope and release reasons beside the next human review step. |

Windows require authorized measurements and agreed missing-data rules. The
current UI uses synthetic inputs and dated public research. The cameras,
formatter and policy retrieval each have separate evidence and release gates.
[Workflow study contract](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md)

### Public river source availability

**Site correction · 13 December 2026.** Queensland publishes the same 8,860,781-byte archive under Colmslie and Pumicestone. Both listings and the local file share SHA-1 `a9f3fb484bcbfc640301029531460ff0fcf20aaf`. Count this series once. The site and source clock offset remain unresolved. Treat the earlier Colmslie label as a catalogue name. [Colmslie listing](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy/resource/0ec4dacc-8e78-4c2a-aa70-d7865ec098e2) · [Pumicestone listing](https://www.data.qld.gov.au/dataset/wq-monitoring-pumicestone-passage/resource/37376629-2eb0-40bf-9509-069edcfb866c)

On 11 December 2026, the Queensland Colmslie publisher returned the same
SHA-256 as the pinned archive. Its last eligible turbidity reading was
4.959 FNU at 10:40 on 12 March 2025 in the source clock. A recent catalogue
update does not establish a recent measurement. Keep the replay labelled
historical, with the printed clock and unit visible.
[Colmslie catalogue and attribution](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy)

Queensland WMIP uses [AEST (UTC+10)](https://water-monitoring.information.qld.gov.au/state_hydrology_archive/WRM_WM_Hydrology_Archive_Data_Information_Sheet.pdf#page=7)
for Savages Crossing (143001C). The 13 December 2026 check (`outputs/HydroShield-Savages-clock.json`)
returned a gauge height of 1.411 m at 16:00 AEST (06:00 UTC), 33 minutes old
when checked. WMIP marked it unvalidated (130) and returned no turbidity
reading. This gauge provides regional context. The intake still needs its
authorized measurement point, turbidity series and update schedule.
[Brisbane basin stations](https://water-monitoring.information.qld.gov.au/mobile/basins/BRISBANE.htm) ·
[WMIP service guide](https://water-monitoring.information.qld.gov.au/wini/Documents/WMIP_API_2025.pdf#page=5) ·
[Quality-code glossary](https://water-monitoring.information.qld.gov.au/wini/documents/webglossary.pdf#page=4)

A separate WMIP request checked the latest returned value for turbidity
variable `2030.00` across 28 Brisbane basin stations on 11 December.
Eight returned values and 20 reported no data for the requested variable.
The newest returned value was dated 6 May 2014 at station 143110A. Keep that
station inventory as an availability check. The regional gauge and turbidity
checks cannot supply fresh intake measurements. The source response is stored as
`data/raw/brisbane/wmip-brisbane-turbidity-2026-12-11.json` in HydroShield-data
with SHA-256 `88756c01d3551d6b8762baed72d8f11a37cbe4115fa84026d108eedb3c3cdd96`.
[Publisher station list](https://water-monitoring.information.qld.gov.au/mobile/basins/BRISBANE.htm) ·
[WMIP API guide](https://water-monitoring.information.qld.gov.au/wini/Documents/WMIP_API_2025.pdf)

The optional [USGS Hackberry Bay check](https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous/items?monitoring_location_id=USGS-073802512&parameter_code=63680&f=json&limit=4)
reads Louisiana station `USGS-073802512`, parameter `63680`. The reader accepts
one matching FNU observation without qualifiers and preserves its Provisional
or Approved status. The 13 December 2026 check (`outputs/Station-replay/HydroShield-Hackberry-check.json`)
returned 81.9 FNU, Provisional, observed at 06:00 UTC and checked at 06:42 UTC.

The local server shares manual checks for one hour (WMIP) or 30 minutes
(USGS). Age runs from the observation time, including on cached responses.
**Delayed** at two hours is a local display rule. Failed checks clear the
reading. Neither check runs a forecast or supplies Mt Crosby intake evidence.

### Recreational laboratory evidence rehearsal

Brisbane City Council's public enterococci export contains 3,630 rows
across 27 historical sites and 298 sampling dates. The 11 sites represented
on the latest date (23 November 2026) reported two exact counts and nine
`NT` entries. The full export has 2,086 exact values, 80 lower-than
results, 10 greater-than results, 1,427 `NT` entries and 27 `NA` entries.
The audit counts those groups separately. Sample dates, the original
`CFU/100 mL` unit and Council site numbers belong to the laboratory
source. The export has day precision, so both indicator windows are
unavailable. Pairing Council's Colmslie samples with the state buoy requires
verified site geometry, sampling times, method, qualifiers and signed release.
[Council catalogue, attribution and license](https://data.brisbane.qld.gov.au/explore/dataset/waterway-health-recreational-enterococci-monitoring-results/) ·
[Council monitoring programme](https://www.brisbane.qld.gov.au/environment-and-water/water-and-air-quality/water-quality-monitoring)

Use the snapshot in HydroShield-data from the Desktop HydroShield checkout.
The offline audit checks row identity and valid date and result formats,
then reports coverage and last reported result date by site.

```sh
uv run --no-sync --offline python -m hydroshield.evaluation.brisbane_enterococci \
  --source "$HOME/Desktop/HydroShield-data/data/raw/brisbane/council-enterococci-2026-12-11.json" \
  --output /tmp/brisbane-enterococci-rerun.json
```

The snapshot, archive hash and public export query are registered in the
[water-quality source catalogue](../configs/water_quality_datasets.yaml).
The original receipt in HydroShield-data is
`data/reports/water_quality/brisbane_enterococci_coverage_2026-12-11.json`.
Use this rehearsal to verify that a future lab importer preserves reporting
limits, unreported results, site identity and sample age. Drinking-water
and wastewater reviews require their own qualified target-site lab records.

### Blumenau river campaign and satellite coverage

Blumenau's municipal dashboard returned 21 named river points in its
October 2026 campaign. All rows carry the same published timestamp,
5 October 2026 at 15:00 UTC. The audit treats this as a campaign timestamp
and withholds the 30-minute and two-hour windows. The source map defines
the native coordinates as EPSG:31982. The audit transforms them to WGS84
and retains the original coordinates in the receipt.
[Blumenau municipal dashboard](https://servicos.blumenau.sc.gov.br/monitoramento-hidrico/)

| Measurement | Sites with numeric results | Published range |
| --- | ---: | --- |
| Dissolved oxygen | 21/21 | 5.20–7.54 mg/L |
| Five-day biochemical oxygen demand | 21/21 | 2.00–14.85 mg/L |
| pH | 21/21 | 6.7–8.0 |
| IQA | 21/21 | 45–70 |

Three sites (Pontos 4, 14 and 16) fall inside the frozen Itajaí/Blumenau
satellite rectangle. Zero sites match both place and time because the satellite
window was September 2023. The municipal summary preserves four fields with
verified units or scale. Turbidity and the other fields with incomplete unit
metadata remain in the raw snapshot. The source requires separate confirmation
of reuse terms before publishing derived records.
[Public satellite context contract](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md) ·
[Water-quality source registry](../configs/water_quality_datasets.yaml)

From Desktop HydroShield, use the pinned snapshot in HydroShield-data.
The audit uses Rasterio from the project's `geo` extra.

```sh
uv run --no-sync --offline python -m hydroshield.evaluation.blumenau_surface_water \
  --source "$HOME/Desktop/HydroShield-data/data/raw/blumenau/surface-water-campaign-2026-10.json" \
  --satellite-context configs/public_satellite_context.json \
  --output /tmp/blumenau-surface-water-rerun.json
```

The original receipt in HydroShield-data is
`data/reports/water_quality/blumenau-surface-water-audit-2026-12-11.json`.

### Blumenau campaign evidence manifest

Version 1 of the campaign manifest (`../HydroShield-data/data/evidence/blumenau-2026-10-v1/CAMPAIGN_MANIFEST.v1.json`)
links the 21 municipal stations to their published measurements, the campaign
date, and native Sentinel-2 scene classification (SCL) checks at each station.
The field source uses a campaign timestamp. The manifest leaves sample-level
laboratory outcomes, task labels, and spatial split groups unassigned.

| Local date | Imagery checked | Sites with a usable SCL centre pixel |
| --- | --- | --- |
| 5 October 2026 | Sentinel-2C at 13:29 UTC | 0 of 21 |
| 7 October 2026 | Sentinel-2A at 13:29 UTC | 5 of 21 |

The 5 October clip had zero usable pixels across all 1,404,238 pixels.
The 7 October clip had 191,873 usable pixels, or 13.7%, and its native 10 m
true-colour image is stored with the manifest as nearby context. The archived
radar searches returned zero scenes for the 2–9 October local window. The two
Landsat records are from 6 October and both report 100% scene cloud cover.
Usable SCL pixels indicate observation quality. The study still needs qualified
laboratory reports, task labels, and independent spatial groups before scoring
classification, segmentation, anomaly detection, or RAG on this cohort.
[Earth Search catalogue](https://github.com/Element84/earth-search/blob/main/README.md) ·
[Municipal field source](https://servicos.blumenau.sc.gov.br/monitoramento-hidrico/).

Rebuild the manifest offline from Desktop HydroShield. The command verifies
the catalogue pages, raster hashes, and municipal source digest.

```sh
data="$HOME/Desktop/HydroShield-data"
uv run --offline --no-sync python -m hydroshield.evaluation.blumenau_campaign_manifest \
  --hydroshield-data "$data" --snapshot "$data/data/evidence/blumenau-2026-10-v1" \
  --source-register configs/water_quality_datasets.yaml \
  --output /tmp/blumenau-campaign-manifest-rerun.json
```

The separate [western Lake Erie pilot](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#offline-public-data-pilot)
uses laboratory and field results from the same archived samples. The v3
cohort adds two archived 2017 holdout dates. On the 16-sample spatial holdout,
average precision changes from 0.578 to 0.673 after adding imagery. The
visit-date uncertainty interval includes zero gain. The forward-time subset
remains below the required lower-class count.

### Blumenau October event alignment

The municipal flood register records **10.76 m of river stage on 12 October
2023**. It supplies a date without a peak timestamp. The replay uses the
local civil day in `America/Sao_Paulo`, from 03:00 UTC on 12 October to
03:00 UTC on 13 October, with the end excluded. NASA IMERG Final Run V07
accumulated **69.225 mm** across **48 of 48** half-hours in the same native
0.1° cell used for September. The stage is a point reading, and the rainfall
value represents a satellite grid cell.
[Municipal flood register](https://defesacivil.blumenau.sc.gov.br/p/enchentes) ·
[NASA image service](https://gis.earthdata.nasa.gov/portal/rest/services/GESDISC/GPM_3IMERGHH/ImageServer)

| Evidence | What the replay found |
| --- | --- |
| Sentinel-1 | The queried RTC and ASF catalogues returned a September pass and no observation on the registered October flood day. |
| Sentinel-2A on 11 October | 50,260 of 71,093 pixels in the 20 m quality clip passed the SCL filter. The image predates the registered day. |
| Landsat 9 on 14 October | 0 of 31,416 pixels in the 30 m clip passed the USGS QA_PIXEL filter. The image follows the registered day. |
| Independent flood extent | The complete retained public CEMS Rapid Mapping listing had five October 2023 activations and none in Brazil. The package has no observed event-extent reference. |

Keep the October event at **HOLD for extent validation**. The verified
rainfall and river stage support a historical context card. Scoring mapped
flood area still requires a usable image with a relevant acquisition time
and an independent extent for that event. The September package retains its
own observations and dates. [CEMS API scope](https://mapping.emergency.copernicus.eu/about/how-to-harvest-cems-mapping-data/emergency-response-data/) ·
[USGS quality flags](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands) ·
Repeatable October report (`../HydroShield-data/satellite/blumenau_october_2023_alignment_2026-12-11/EVENT_ALIGNMENT.json`)

```sh
case_data="$HOME/Desktop/HydroShield-data/satellite/blumenau_october_2023_alignment_2026-12-11"
uv run --offline --no-sync python -m hydroshield.evaluation.blumenau_event_alignment \
  --data-root "$case_data" --output /tmp/blumenau-october-alignment.json
```

The research environment needs rasterio and an HTML parser supported by pandas.
The command checks the archived input hashes and replays the rainfall equation,
source clocks and pixel-quality tests without contacting providers.

### Satellite radar reference

The staged GEOID-Flood v1.1 subset contains 32 paired 10 m grid tiles across
eight flood activations. Selection used the publisher's held-out catalogue and
coverage flags before the labels were read. The radar, label and validity
GeoTIFFs matched all 128 indexed SHA-256 values, the same-tile grids aligned,
and acquisition product identities matched the catalogue. The rules scored
31,639,114 of 33,554,432 tile pixels on the common radar and reference
footprint. [Publisher dataset and license](https://huggingface.co/datasets/links-ads/geoid-flood) ·
[Frozen selection and scoring rules](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md#held-out-satellite-reference)

| Target | Reference rule | Pooled IoU | Mean IoU across activations |
| --- | --- | ---: | ---: |
| Total surface water | Fixed post-event VH | 55.5% | 38.2% |
| Total surface water | Post-event Otsu | 22.2% | 18.6% |
| Floodwater | Fixed post-event VH | 48.3% | 26.8% |
| Floodwater | Fixed pre/post transition | 49.8% | 25.8% |
| Floodwater | Otsu pre/post transition | 21.0% | 13.5% |

The fixed transition reduced false-positive floodwater pixels from 2.57 million
to 1.54 million. Its recall dropped from 93.2% to 77.6%, and its equal-weight
mean IoU across activations also fell. One activation had 70.7% of the labelled
floodwater pixels in this sample. The pre/post radar intervals span 17 to 774
days, and the post-event radar time differs from the reference-delineation
clock by up to 4.5 days. A pre/post transition can include seasonal changes
and acquisition differences. Keep these results separate from the local
Itajaí/Blumenau case and from the MaSTr1325 camera model.
Scored reference and acquisition dates (`../HydroShield-data/satellite/geoid_flood_v11_heldout_reference_2026-12-11/REFERENCE_EVALUATION.json`) ·
Verified tile inventory (`../HydroShield-data/satellite/geoid_flood_v11_heldout_reference_2026-12-11/inputs.json`)

Reproduce from the staged files with rasterio and PyArrow in the research
Python environment. The run records dependency versions and source hashes.
Choose a fresh output path.

```sh
sample="$HOME/Desktop/HydroShield-data/satellite/geoid_flood_v11_heldout_reference_2026-12-11"
uv run --offline --no-sync python -m hydroshield.evaluation.geoid_flood_reference \
  --data-root "$sample" --output /tmp/geoid-flood-reference-rerun.json
```

To restore the subset from the publisher, point the
[staging command](../src/hydroshield/pipelines/stage_geoid_flood_reference.py)
at the retained catalogue and shard index with `--metadata-dir "$sample"`
and choose a new `--output` directory. It reads only selected byte ranges
and checks every raster before writing the input inventory.

### Formatter wording and scope check

The saved SmolLM2 rank-8 adapter learned to classify four public observation
types through supervised tuning on labelled examples. A separate fixed
diagnostic used 16 public observations rewritten in English and Portuguese
and eight constructed scope controls. The public records use unused IMERG
intervals from one original event, new dates at the same buoy archive,
and an additional year for Erie and Ontario. The check measures wording
sensitivity on these sources. Independent site and language validation
remains open.

| Arm | Correct intent and valid JSON on supported inputs | Schema-valid category on out-of-scope inputs |
| --- | ---: | ---: |
| Unadapted SmolLM2 | 0/16 | 0/8 |
| Saved rank-8 adapter | 8/16 | 6/8 |
| Exact English variable names | 3/16 | 0/8 |

The adapter got 6/8 English and 2/8 Portuguese supported prompts right. It
reported 1.0 confidence on every schema-valid reply, including two wrong
supported labels and six out-of-scope labels. Keep it research-only. Use the
verified variable and unit from typed source records where available. Test
deliberate abstention on independently adjudicated sources and locales before
considering live use. The archived training receipt omits its completion
timestamp. The trainer now records that timestamp for future runs, and the
demo displays the archived date as unrecorded. [Frozen challenge](../configs/formatter_wording_challenge.json) ·
[Run receipt and predictions](../tests/fixtures/public/HydroShield-formatter-wording-audit.json) ·
[NOAA GLSEA source](https://apps.glerl.noaa.gov/coastwatch/webdata/statistic/) ·
[NASA IMERG source](https://doi.org/10.5067/GPM/IMERG/3B-HH/07)

Repeat offline from the Desktop source workspace with Transformers and PEFT
installed. Choose a new output file.

```sh
HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 uv run --no-sync python \
  -m hydroshield.pipelines.evaluate_evidence_formatter \
  --challenge configs/formatter_wording_challenge.json \
  --data-root "$HOME/Desktop/HydroShield-data" \
  --output outputs/HydroShield-formatter-wording-audit-rerun.json
```

### Defensive telemetry replay

BATADAL supplies hourly pressure and level observations from the simulated
C-Town water distribution network. Local CSVs 03 and 04 matched the two
publisher files byte for byte. CSV 03 supplies chronological normal fit,
calibration and evaluation periods. CSV 04 supplies a disjoint diagnostic
period with 219 known-positive and 3,958 unknown hours. The five positive
windows are contiguous runs of the supplied approximate labels.
[Publisher files and definitions](https://www.batadal.net/data.html) ·
[Frozen method and scope](ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md#offline-defensive-telemetry-benchmark)

| Screen | Labelled windows covered | False review starts over 46 normal days | Review starts on unknown hours |
| --- | ---: | ---: | ---: |
| No review | 0 of 5 | 0 | 0 |
| Maximum median/MAD deviation | 0 of 5 | 0 | 0 |
| PCA reconstruction residual | 4 of 5 | 0 | 38 |

For PCA, the median among detected windows was **12.5 hours from the first
known-positive hour**, with a range of 1 to 72 hours. One window was missed.
Unknown-hour review starts have no adjudication, so precision and F1 remain
unavailable. Forty-six simulated-network days provide the denominator for
the normal-period workload estimate. The replay yields aggregate offline
results. A new, independently labelled cohort is needed to measure site
performance, actual review workload and acknowledgement delay.
Aggregate result (`../HydroShield-data/data/reports/ot/BATADAL_DEFENSIVE_REPLAY_2026-12-11.json`)

```sh
uv run --offline --no-sync python -m hydroshield.evaluation.batadal_replay \
  --data-root "$HOME/Desktop/HydroShield-data/data/raw/batadal" \
  --output /tmp/batadal-defensive-replay.json
```

Use a fresh output path. This command reads the registered inputs and writes
aggregate evidence. The passive OT dashboard exercise remains a synthetic
rehearsal and the local benchmark has no service or plant-control connection.

### Colab camera run

1. Use the [duplicate-review procedure](MASTR1325_DUPLICATE_REVIEW_GATE.md) to
   validate and finalize the accountable human worksheet for all 22 groups.
   Refreeze the portable manifest, audit/EDA and data ZIP. Preserve the original
   bundle and retain explicit dependency-group and label mappings.
2. Regenerate the project archive and reconcile the new data and project
   digests with the pinned thesis-only authorization. Register and verify all
   three files in the same live CUDA runtime. Run the canonical project CLI
   through [Colab](COLAB_GPU_SEGMENTATION_RUNBOOK.md) with Drive outputs.
   [Kaggle](KAGGLE_MVP_RUNBOOK.md) is an alternate CUDA runner under the same
   evidence and authorization gates. Available hardware is verified at runtime.
3. Use the shared 512 × 512 RGB, ImageNet-normalized letterbox preprocessing.
   Resize masks with nearest-neighbour interpolation, preserving ignore padding.
   Run shape smoke, then ten distinct train groups without augmentation.
   Require finite nonzero gradients and water IoU ≥0.95 on those ten frames.
   Warm-train only after that gate passes. Select the checkpoint on calibration
   Boundary F1 at 3 pixels. Augment training frames and masks together.
4. Verify the exported ONNX variants on calibration frames, then lock the
   checkpoint, model digests, preprocessing, thresholds and split identities
   before scoring the test role. Report water IoU, Dice/F1, precision, recall,
   Boundary F1, waterline error, trivial baselines and slice denominators.
   Record calibration and dry-scene coverage. The proposed IoU >0.82, F1 >0.85,
   precision >0.80 and recall >0.85 are unmeasured goals. Use a consistent
   aggregation rule because IoU 0.82 implies Dice about 0.90 for the same
   confusion counts. This split supports exploratory diagnostics.
5. Retain the checkpoint as `model.safetensors` with its config and immutable
   artifact dossier. The FP32 export contract is one file with `pixel_values`
   `[1,3,512,512]` and `logits` `[1,2,128,128]` plus `embedding` `[1,256]`.
   Verify with ONNX Runtime and compare both outputs and thresholded masks
   against PyTorch on the same frozen inputs. Measure cold start, warm p50/p95
   latency, peak RSS and artifact bytes for a named provider and device.
   The <100 ms, <450 MB and <8 MB figures are proposed targets. FP32 parameters
   alone are about 14.8 MB. Treat any smaller precision variant as a separately
   measured candidate, with parity and quality regression evidence.
   [ONNX Runtime quantization](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html).

Run the CPU benchmark with `onnx_verification/benchmark_input.npy` from the
passing export check. The file contains the first manifest-selected calibration
frame preprocessed to float32 `[1,3,512,512]`. Match the model and input hashes
in the benchmark to the parity report. Record the machine and thread count.
The command measures batch-one inference and its own process RSS. Full FastAPI
ingest-to-response latency and service RSS require a whole-path measurement.

```bash
uv run python -m hydroshield.evaluation.benchmark_onnx \
  --run-dir /approved/run \
  --output /approved/run/cpu_runtime.json --threads 4
```

The 512 × 512 FP32 fixture on an Apple M3 Mac with 8 GiB RAM recorded 214.4 ms
warm p95 on one ONNX Runtime CPU thread and 84.7 ms on four, over 40 measured
runs in each profile. The four-thread process peaked at 393.0 MB RSS. The
16.13 MB graph exceeds the 8 MB target. These measurements use an initialized
test checkpoint. Rerun the measurement on the eventual trained candidate and
device profile before making deployment claims.

Run the same CPU benchmark with `--variant int16_weights` when
`int16_export.status` is `PASS`. A passing `compact_export.status` supports
`--variant fp16_weights`. Use a fresh output path for each artifact. Match
the model digest to the corresponding verification entry's `onnx_sha256`
and the input digest to `benchmark_input_sha256`. The locked report records
held-out metrics for each ONNX digest that passed pre-test verification.
Deployment review uses the selected artifact's quality and runtime evidence.

An earlier FP16 512 × 512 fixture retained a 7.50 MB graph and changed 2 of
4,096 restored mask pixels on its calibration frame. On the same Apple M3 Mac,
the six-thread runs measured 89.9 and 90.9 ms warm p95, with 431.9 and 405.7 MB
peak process RSS. Four-thread p95 varied from 74.3 to 100.8 ms. These are
initialized-checkpoint measurements. Repeat the workload on the exact
trained variant before release review.

To rerun the 512 px INT16 fixture runtime and signed loopback checks from the
project root, choose a fresh output file. The command uses the locally pinned
NVIDIA weights and deletes the temporary model and fixtures after measuring.

```sh
PYTHONPATH=src:. .venv/bin/python tests/run_pretrained_segformer_smoke.py \
  --model-dir "$HOME/Desktop/HydroShield-data/models/segformer-b0-pretrained" \
  --training-config configs/kaggle_train.yaml --benchmark-runtime \
  --output /tmp/hydroshield-compact-runtime.json
```

Compare each model-only run with the exploratory limits in its receipt. Use
the signed service sweep to see how latency and process memory vary with
concurrency. The compact fixture qualified for size, with inconsistent CPU
latency and memory across retests. [Measurements](QA_RELEASE_ROADMAP.md#full-size-compact-runtime-rehearsal)


The existing CPU graph and sidecar total 16,321,915 bytes. The graph passed
ONNX structure checks. Its output is logits only, and candidate lineage is
unverified. A legacy mask loader counted sky and ignore as water. The controlled
mask audit found 40.4% water among valid pixels, versus about 91.9% positives
with the legacy rule over all pixels. Keep this candidate on HOLD.

### Optional LangGraph pipeline

Install the optional LangChain and LangGraph research packages in an
existing HydroShield uv environment with:

```zsh
uv pip install --python .venv/bin/python -r backend/requirements-agent-research.txt
uv run --no-sync python -m hydroshield.pipelines.vision_lifecycle_graph --help
```

The installed environment can run the commands below with `uv run --no-sync`
in place of the temporary `--with-requirements` environment.

The graph runs the existing project tools as typed stages. The MaSTr1325
branch verifies the reviewed manifest, the three registered input hashes, and
the owner authorization for the dataset and checkpoint before issuing a plan
digest. The approval interrupt pauses before any GPU work. Re-run with the exact
digest to resume. The graph rechecks the approval, stages the registered project
and data archives in a private directory under the new run output, and runs the
archived T4 preflight against the archived training profile. A failed preflight
stops the run before smoke or training. Smoke, overfit, warm training, ONNX
parity and locked evaluation all use the staged inputs. The resulting research
candidate still requires signed release approval. Checkpoints and the
`CUDA_RESUME_PREFLIGHT.json` receipt remain in the run output. The CLI rebuilds
its approval state and revalidates the inputs on each invocation.

| Stage | Satellite evidence | SegFormer research |
| --- | --- | --- |
| Data | Query public Sentinel STAC and GPM CMR. Sample the native IMERG cell using the exact image catalog slice for each half-hour. | Bind the local MaSTr1325 manifest and human-reviewed refreeze receipt. |
| Validate | Verify matching IMERG times, raster IDs, location, resolution and complete numeric coverage before accounting for the rainfall layer. | Audit file hashes, masks, grouping, data contract and the registered inputs. |
| Train | Satellite layers stay with climate evidence. | After plan approval and a passing T4 preflight, run the archived CUDA smoke, overfit and warm training commands. |
| Export | Retain the source and cleaning receipts. | Verify ONNX structure and calibration-frame parity, then save the benchmark tensor and freeze eligible artifact digests. |
| Evaluate | Retain the bounded evidence claims. | Reserve one test attempt for the checkpoint and the verified ONNX digests, then record held-out metrics for each. |

Run the vision preflight from the source workspace. The current unreviewed
bundle should report `HOLD` before CUDA or any gradient update:

```zsh
data_root="$HOME/Desktop/HydroShield-data"
uv run --with-requirements backend/requirements-agent-research.txt \
  python -m hydroshield.pipelines.vision_lifecycle_graph \
  --bundle "$data_root/mastr1325/exploratory-bundle" \
  --authorization "$data_root/colab/RUN_AUTHORIZATION.json" \
  --output "$data_root/colab/segformer-graph-run"
```

After the duplicate review, pass the refrozen `--bundle`, its `--data-archive`,
the `--project-archive`, and `--registry` in the locked single-T4 environment
described in the [Colab runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md). Use
persistent run storage. Inspect the plan before passing `--approve-plan DIGEST`. The same module accepts `--satellite-config configs/satellite_research_aoi.yaml`
and a fresh `--output` for the independent public satellite branch. That command
can acquire and process public Sentinel data and verifies GPM rainfall at the
native 0.1° cell enclosing the AOI. The source manifest binds each acquisition,
the raw numeric service replies and the resulting receipt. The current run is
under `~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1`.
The rainfall window is a separate observation day. Inspect the Sentinel scene
timestamps before interpreting any cross-sensor relationship.
[NASA Final Run image service](https://gis.earthdata.nasa.gov/portal/rest/services/GESDISC/GPM_3IMERGHH/ImageServer).

During the live graph check, the image service timed out after the direct NASA
responses had been collected. The stored package binds those responses to the
existing Sentinel receipt. To reproduce the rainfall validation from them, pass
`--imerg-evidence` with the saved JSON. The graph checks the same CMR intervals
and native grid cell, recomputes the accumulation, and records the input digest.

```zsh
satellite="$HOME/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1"
uv run --extra geo --with-requirements backend/requirements-agent-research.txt \
  python -m hydroshield.pipelines.vision_lifecycle_graph \
  --satellite-config configs/satellite_research_aoi.yaml \
  --imerg-evidence "$satellite/raw/gpm_imerg_native_cell_samples.json" \
  --output /path/to/new-research-run
```

### Scoped retrieval, caching and OpenRouter

Reuse the existing release-bound SOP ingestion and local Qdrant retrieval.
Require exact basin, jurisdiction and effective policy dates before ranking.
Return cited source IDs and revisions. Missing scope, stale or missing policy
and unsupported citations yield the deterministic evidence-only view. Test
cross-scope and expired-policy cases with fixture corpora before onboarding an
approved corpus. See [RAG integration](NATIVE_RAG_INTEGRATION.md).

Keep OpenRouter as an optional research formatter for approved public
aggregates and licensed excerpts. Evaluate summary and translation fidelity,
citations, latency and cost against the deterministic template and local
formatting. Use a pinned model and provider allowlist, disable provider
fallbacks, apply eligible zero-data-retention routing, and validate a small
structured output. Record model/provider, request ID, input receipt digest,
token count and latency. Keep raw laboratory, OT, utility and identity records
local. Provider failures return the deterministic view. No case decisions,
commands, alert dispatch or public messages come from the formatter.
[OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection).

Create an API key and enter it as the value of `OPENROUTER_API_KEY` in the
source-workspace `.env`. Use owner-only permissions (`0600`). The file stays
out of Git and the Colab source archive. The data workspace holds datasets and
review artifacts. The run command loads the key into the process environment.
The request uses the OpenAI Python SDK, a catalog model slug and a single
allowlisted provider. The CLI sends one fixed synthetic fixture. It validates
the response schema and source ID, then returns request metadata and the summary.
It produces an actionable error if authentication, credits, routing, timeout or
schema validation fails. No tools or data-file inputs are exposed.
[API keys](https://openrouter.ai/keys) · [Quickstart](https://openrouter.ai/docs/quickstart) ·
[Model catalog](https://openrouter.ai/models).

```zsh
cd "$HOME/Desktop/HydroShield"
uv run --env-file .env --with 'openai>=2,<3' python -m hydroshield.cli.openrouter_smoke
```

The live synthetic smoke reached OpenRouter on 10 and 11 December and
received HTTP 401 with the configured environment credential. The earlier successful
fixture receipt remains historical. Replace the key in the owner-only `.env`
and repeat the smoke before comparing providers.

The default is `openai/gpt-4.1-mini` through Azure. OpenRouter lists the
Azure endpoint for this model in its zero-data-retention catalog. Use
`--model` and `--provider` to choose another compatible pairing.
[Zero-data-retention endpoints](https://openrouter.ai/api/v1/endpoints/zdr).

If the default route returns HTTP 402, the free router can run the same fixed
synthetic fixture. This mode validates the returned JSON locally and allows
the free router to choose a provider without a zero-data-retention requirement.
Use it only for this built-in fixture. The CLI accepts no evidence-file input.
[OpenRouter free router](https://openrouter.ai/openrouter/free).

```zsh
uv run --env-file .env --with 'openai>=2,<3' python -m hydroshield.cli.openrouter_smoke --free-fixture
```

Add `--cache-dir artifacts/cache/openrouter-smoke` to reuse a successful
synthetic summary for 24 hours. The cache stays outside the Colab source archive.
Omitting it sends a live request. The cache key includes
the exact synthetic evidence, prompt, schema, language and routing options.

The paired fact-order eval (`outputs/HydroShield-openrouter-fact-order-eval.md`) compares
12 built-in satellite cases against missing-first wording and records action
changes under a first-fact proxy, request latency, usage cost, and failures.

For a provider experiment, cache successful, validated presentation results
in a bounded local store. Bind the key to the canonical input and cited
evidence digests, approved scope, task, target language, corpus/policy
revision, formatter model/provider and prompt/schema versions. Expire or
invalidate on permission, policy or version changes. Recheck scope and
citation validity before serving a hit. The data workspace's prototype
image-hash cache is unsuitable for these summaries.

### Codex tracing with the shared credential file

Keep both provider credentials in the source workspace's owner-only `.env`.
Set `OPENROUTER_API_KEY` for inference and `LANGSMITH_CODEX_API_KEY` for Codex
tracing. Keep the LangSmith endpoint, workspace and agent settings in
`~/.codex/langsmith.json`. The installed plugin reads its tracing key from
the process environment. [LangSmith Codex tracing guide](https://docs.langchain.com/langsmith/trace-with-codex#settings).

For OAuth, leave the tracing key fields empty. HydroShield's uv environment
can run the official CLI installed with `uv pip install langchain-langsmith-cli`:

```zsh
uv run --no-sync langsmith auth login
```

Complete the browser sign-in as the workspace user with trace-write access.
[LangSmith CLI authentication](https://docs.langchain.com/langsmith/langsmith-cli#authenticate).

Start Codex from the source workspace with:

```zsh
cd "$HOME/Desktop/HydroShield"
uv run --no-project --env-file .env -- codex
```

In that session, use `/hooks` to trust the LangSmith tracing hooks. Restart with
the same command and verify a non-sensitive prompt under **bob → Tracing →
Production** in LangSmith.

### ISO evidence themes

| Reference | Evidence the research view can organize |
| --- | --- |
| ISO 50001:2018 | Meter coverage, energy baseline, kWh per m³ treated or pumped, throughput and data-quality notes. |
| ISO 14001:2026 | Environmental aspects, applicable obligations, monitoring and discharge records, review owner and document provenance. |
| ISO 14064-1:2018 | Organizational boundaries, activity data, emission factor revision, units, estimates and uncertainty for the GHG inventory. |

Use approved excerpts or organization-owned summaries with edition, scope,
source and review status. Keep ISO context distinct from local plant procedures
and applicable legal authority. Qualified people interpret results for
compliance, drinking-water safety and disclosure. The research service may
display source quality, evidence gaps and review notes. Operational warnings,
public flood notifications, automated decisions and pump/valve control are
outside scope.
[ISO 50001](https://www.iso.org/standard/69426.html) ·
[ISO 14001](https://www.iso.org/standard/14001) ·
[ISO 14064-1](https://www.iso.org/standard/66453.html).

## One-sentence product rule

HydroShield may start its process for diagnostics at any time, but it may not
evaluate a case until a signed release ties permissioned data evidence, a
frozen detector, calibration, grouped evaluation, approved scope and policy to
the exact runtime revision.

## End-to-end lifecycle

```mermaid
flowchart TB
    accTitle: HydroShield readiness lifecycle
    accDescr: Independent utility sources pass a data gate, a transparent detector and optional vision model pass a model gate, and a signed release bundle unlocks the local case API while preserving human authority.

    subgraph S["1. Independent raw sources"]
        IOT["IoT"]
        SCADA["Read-only SCADA"]
        LAB["Laboratory"]
        CLIMATE["Climate context"]
        CAMERA["Optional camera"]
        POLICY["Approved policy"]
    end

    subgraph D["2. Data-engineering gate"]
        HASH["Immutable files and hashes"]
        CONTRACT["Source contracts: scope, UTC, units, quality, methods"]
        EDA["Missingness, validity, drift, groups and outcome coverage"]
        SPLIT["Facility, event and time-blocked replay"]
        DATA_READY{"DATA_READY?"}
    end

    S --> HASH --> CONTRACT --> EDA --> SPLIT --> DATA_READY

    subgraph M["3. Model gate"]
        RULES["Operator rules + station median/MAD baseline"]
        VISION["Optional SegFormer-B0"]
        CAL["Frozen thresholds and grouped calibration"]
        EVAL["Event, workload, boundary and resource evaluation"]
        MODEL_READY{"MODEL_READY?"}
    end

    DATA_READY -->|Primary telemetry| RULES
    DATA_READY -->|Reviewed camera masks| VISION
    RULES --> CAL
    VISION --> CAL
    CAL --> EVAL --> MODEL_READY

    subgraph R["4. Service gate"]
        BUNDLE["HMAC-signed release bundle"]
        HEALTH["FastAPI health-only startup"]
        READY["GET /ready"]
        CASE["POST /cases/evaluate"]
        HUMAN["Duty-operator review"]
    end

    MODEL_READY --> BUNDLE --> HEALTH --> READY
    READY -->|Pass| CASE --> HUMAN
    DATA_READY -->|Fail| BLOCK["Block and report exact gap codes"]
    MODEL_READY -->|Fail| BLOCK
    READY -->|Fail| BLOCK
```

## Gate 1: data ready

### Required evidence

- written authorization naming permitted stations, sources, compute locations,
  users, retention and training rights;
- native exports and data dictionaries, not screenshots;
- explicit jurisdiction, basin, station, UTC time, source revision and quality;
- source-specific units, calibration, analytical methods, limits and qualifiers;
- facility/event/time groups frozen before sampling or imputation;
- anomaly onset, acknowledgement, review episode and station-day definitions;
- normal, anomaly, maintenance, outage, drift and missing-communication periods.

### Cleaning rules

1. Never rewrite raw data. Create a hashed derivative.
2. Normalize timestamps to UTC while retaining the original offset.
3. Convert units only through a reviewed allow-list.
4. Preserve suspect values with quality flags; never delete them solely because
   they are statistically unusual.
5. Fit imputers and transformations on training groups only.
6. Keep IoT, SCADA, lab, climate and camera tables separate.

### EDA proof

The readiness report must show completeness and validity by source/site/time,
duplicate and gap counts, measurement ranges, sensor downtime, event and label
coverage, group sizes and train/calibration/test shift. Passing EDA means the
known gaps are understood and governed; it does not mean every feature is
complete.

The current public potability table fails this gate because it has no station,
time, units, methods, group identity or label-adjudication record. The included
blocked example can be checked with:

```bash
uv run hydroshield-release data \
  --receipt configs/data_readiness.example.json
```

An exit code of 1 is correct until a real audited receipt replaces it.

## Gate 2: model ready

### First detector

Start with operator limits plus per-station median/MAD scoring. This is easier
to audit and cheaper to disprove than a neural network. Select persistence and
thresholds on development replay, then freeze them before an untouched grouped
test. Optimize event recall subject to the operator's false-review budget.

The file `configs/robust_rules.example.json` demonstrates the schema only. Its
numbers are not approved operating limits.

### Optional camera branch

Do not train SegFormer until target or permitted warm-start image-mask pairs
pass the active manifest and leakage audit. Then require, in order:

1. ten-image no-augmentation overfit;
2. finite nonzero gradients and improvement over trivial masks;
3. grouped calibration and untouched site/sequence test;
4. water IoU, Boundary F1, dry-scene and missed-waterline reporting;
5. PyTorch/ONNX parity and a named Mac resource measurement.

Every completed supervised run must also emit `artifact_manifest.json` and
`preprocessing_contract.json`. The manifest binds the input manifest, training
configuration, authorization receipt, training report, base checkpoint,
`config.json`, safe weights and optional ONNX file by SHA-256. Its default
promotion state is `HOLD`; a valid storage dossier is necessary but not
sufficient for model readiness.

The [local ONNX inference notebook](notebooks/hydroshield_onnx_inference.ipynb)
uses the application's decoder, preprocessing and ONNX Runtime session. Its
synthetic example displays the input image, water mask and pixel scores. For a
research run, the notebook checks the artifact dossier before loading the
model and displays grouped ONNX test metrics for the selected variant when
its digest matches the locked report. Historical FP32 reports identify the
checkpoint metric scope. The frame score is the mean of the highest water scores in 10%
of its pixels. The prediction set uses a separately frozen conformal
calibration. Candidate previews display their uncalibrated state. A frame
quality hold shows the reason, leaves per-frame scores and masks unavailable,
and retains grouped metrics from a matching locked test report.

Produce the aggregate JSON from a completed run with:

```bash
uv run python -m hydroshield.evaluation.vision_preview --run-dir /path/to/run/train --variant fp32 --output /path/to/vision_metrics.json
```

An approved vision bundle can include the optional artifact role
`vision_metrics` after review. FastAPI verifies that the artifact refers to
the signed ONNX SHA-256 and that its threshold matches frozen calibration.
Flood review uses that release's metrics to display the grouped public water
IoU, frame and group counts, and the completion dossier's UTC timestamp where
available. The timestamp is the training receipt creation time. Release
readiness and target-site validation have their own evidence. Older metrics
remain usable when their training timestamp is unavailable.
Use `--variant int16_weights` or `--variant fp16_weights` to export the
corresponding verified compact artifact's held-out metrics. The reported IoU, Dice, precision, recall, calibration measures and
denominators come from its own ONNX predictions on the original image grid.
The linked checkpoint keeps its letterboxed-grid metrics. Evaluate quality
in each new image domain before release approval. This command leaves the
candidate on HOLD.

The exact loss, robust score, calibration, conformal and pilot equations are in
[`product_thesis_eq.md`](product_thesis_eq.md).

## Gate 3: service MVP ready

FastAPI exposes process health and release readiness.

| Endpoint | No valid release | Valid release |
| --- | --- | --- |
| `GET /health` | `200`, `NOT_READY`, blocker codes | `200`, `READY`, release ID |
| `GET /ready` | `503` | `200` when the enabled runtime checks pass |
| `POST /cases/evaluate` | `503` | Evaluates approved-scope evidence |
| `POST /analyze` | `503` | Available only when the signed release enables optional vision; deprecated |

The current application routes have different gates. They support research
fixtures, not an authorized utility service:

| Route | Current behavior | Current gates and limits |
| --- | --- | --- |
| `GET /health` | Returns release status, blockers and configuration summary. | No token or release required; health does not prove pilot readiness. |
| `GET /ready` | Checks the signed capture index and one ONNX startup inference when vision is enabled. | Returns 503 when vision lacks capture authorization or the release or runtime is unavailable. |
| `GET /v1/vision/readiness` | Returns vision-specific startup and release blockers for the dashboard. | Shares its status checks with the read-only A2A vision skill. |
| `POST /cases/evaluate` | Evaluates submitted evidence in an approved release scope. | Release required; scope must be approved. A bearer token is required only when configured. No plant command or case persistence. |
| `POST /metrics/pilot/evaluate` | Computes acknowledgement and review-burden summaries from submitted records and eligible station-days. | A bearer token is required only when configured; no release gate. Input and output are not persisted by this endpoint. |
| `POST /ingest-sop` | Upserts supplied SOP content into the evidence store. | Requires an ingestion credential and exact content and authority from the active release policy snapshot. It writes the local research index. |
| `POST /ingest-incident` | Upserts supplied visual-incident evidence into the evidence store. | Requires a configured bearer token; no release gate. This mutates the evidence store and is not an approved production ingestion pipeline. |
| `GET /v1/vision/metrics` | Returns approved grouped checkpoint metrics and the validated release manifest SHA-256. The camera view requires the same release ID and hash from readiness. | Requires a ready release and the `case:evaluate` permission. Returns 404 without an approved vision metrics artifact. |
| `POST /v1/vision/analyze` | Returns camera evidence and the verified capture receipt. | Requires vision and RAG enabled, a signed capture record and the `case:evaluate` permission. |
| `POST /analyze` | Legacy camera analysis and evidence synthesis. | Deprecated. Requires a ready release with optional vision and RAG enabled. Credential requirements depend on configuration. |

### Vision inference capacity

The published 150-class ADE20K reference now has checked FP32 and
FP16-weight ONNX graphs. The compact graph is 7.67 MB. On the measured
8 GB Apple M3 laptop it ran at 127.8 ms graph p95 and used 451.8 MB peak
process RSS. The compact graph preserved the reference's rounded 30.3%
water IoU over all 2,096 scored Photi-LakeIce frames. It marked some water in
612 of 1,288 dry frames. The trained HydroShield binary graph requires its
own resource, accuracy, and release evidence.
[Published ONNX benchmark and rerun](research/RESEARCH_SOURCES.md#published-onnx-runtime-reference)

Each edge worker defaults to four ONNX Runtime CPU threads and two concurrent
inferences. Set `HYDROSHIELD_VISION_CPU_THREADS` and
`HYDROSHIELD_VISION_MAX_INFERENCES` to positive integers for an approved
device profile. Count the limits across all serving processes when sizing
the deployment. Tune them on the trained artifact and the agreed workload.

After scope, capture digest and sensor-quality checks, a valid frame
acquires an inference slot before letterboxing and tensor normalization.
Frames that find all slots occupied return HTTP 503 with code
`VISION_INFERENCE_BUSY`. `Retry-After: 1` gives the earliest retry time. A caller can retry the same
approved capture with bounded backoff or keep the review pending for the
operator. Track busy responses separately from completed inferences and
runtime failures. The startup and readiness paths continue to check whether
the model is usable.

#### Measure a fixed offered workload

Use a fresh output path to compare one and two inference slots with the same
generated 512 px model, one worker, and four ONNX CPU threads. Each rate runs
for 15 seconds. Returning to the initial rate probes recovery after load.

```sh
PYTHONPATH=src:. .venv/bin/python tests/run_pretrained_segformer_smoke.py \
  --model-dir "$HOME/Desktop/HydroShield-data/models/segformer-b0-pretrained" \
  --training-config configs/kaggle_train.yaml --arrival-rates 6 12 18 24 32 6 \
  --output /tmp/hydroshield-paced-vision.json
```

The rate covers the mixed stream of usable frames, degraded frames, and denied
scopes. Count completed and busy responses out of all eligible offered frames.
Review dispatch lag and client drops before interpreting the server's results.
A short loopback run supports local configuration decisions. The field gate
uses the approved device, actual workload and candidate, with agreed limits on
completed-request latency, busy responses, and memory.

### Vision capture contract

Store a JSON artifact with `schema_version: 1` and a `frames` mapping under
the release's artifact directory. Each key is the canonical path relative to
`HYDROSHIELD_DATA_ROOT`. Each entry contains `record_id`, `basin_id`,
`jurisdiction`, `station_id`, `camera_id`, `observed_at_utc`,
`source_revision`, `frame_bytes` and `frame_sha256`. Derive identifiers and
capture time from the authorized source record, then add the artifact's
relative path and SHA-256 to the signed release under role
`vision_capture_index`. Every entry must map to a station in the signed
`approved_scopes`.

Clients keep sending `frame_path`, the basin, jurisdiction and case time.
They may also provide `station_id`; a supplied value must agree with the
signed record. ONNX receives the same encoded bytes whose length and hash
matched the release. Results include the verified capture metadata, including
when a validly registered frame is too degraded for segmentation.

For target cameras, both analysis routes return a shoreline row in native
pixels when one is detected. Callers can keep sending the legacy reference
row and scale fields. The signed synthetic fixture is the only profile
that uses them, and it labels any illustrative metre value. An offline
study measures the exact serving estimator against synchronized gauge
readings in a named datum. [Camera-to-gauge evidence](evaluation_contract.md#camera-to-gauge-stage-study)

| Condition | HTTP result |
| --- | ---: |
| Vision-enabled legacy release lacks a capture index | 503 with `VISION_CAPTURE_INDEX_MISSING` on analysis and deployment readiness. |
| Frame is unregistered or the signed scope differs from the request | 403 before decode or ONNX loading. |
| Capture occurs after the case time or its signed path is unavailable | 422. |
| Encoded file size or SHA-256 differs from the capture record | 409 before decode or ONNX loading. |

This contract supports a fixed, signed capture set. Live use requires
approved capture custody, station and camera registration, clock validation and
an authorized process for registering incoming frames. Test fixtures validate
the software boundary. A utility owner still supplies data authority and an
approved model release. The [signed vision rehearsal](../tests/run_signed_vision_rehearsal.py)
creates a generated capture set for testing.

Versioned routes apply role permissions when a named token registry is
configured. With neither a registry nor a legacy token, local diagnostic calls
can use read permissions subject to their route gates. Writes return 503
without configured credentials. Verify named identities, revocation,
audit, deployment isolation and fail-closed authentication before any
utility pilot. Ingestion and review routes can write local records.

The service loads neither training frameworks nor optional model/RAG components
to answer health checks. A valid sensor case can proceed without a camera.
Missing policy prevents grounded synthesis and actions, while retaining a
human-review case.

### Package one ONNX candidate for review

Use the selected variant's completed locked report and benchmark to make a
local review archive. Pass the same refrozen MaSTr bundle that the warm run
used and choose fresh output paths.

```sh
uv run python -m hydroshield.evaluation.benchmark_onnx \
  --run-dir "$reviewed_run" --variant int16_weights --threads 4 \
  --output "$candidate_benchmark"
uv run python -m hydroshield.vision_handoff build \
  --run-dir "$reviewed_run" --variant int16_weights --benchmark "$candidate_benchmark" \
  --reviewed-bundle "$reviewed_bundle" \
  --output "$candidate_archive"
uv run python -m hydroshield.vision_handoff verify \
  --archive "$candidate_archive" --expected-sha256 "$recorded_archive_sha256"
```

Record the archive SHA-256 returned by the build in the handoff record. The
ZIP carries the single-file graph, preprocessing contract, aggregate held-out
metrics, fixed-baseline margins, runtime benchmark, model card and file
hashes. The model card shows seven research target results for that exact
export. Pooled water IoU, pixel F1 (Dice), precision and recall must exceed
82%, 85%, 80% and 85%, respectively. Warm CPU graph p95, peak benchmark
process RSS and graph size must be under 100 ms, 450 MB and 8 MB. Runtime
measurements cover the isolated graph benchmark. Boundary F1 remains a
separate diagnostic. Verification recomputes the checks from the packaged
metrics and benchmark, including unavailable scores and exact threshold ties.

The ZIP omits source images, calibration tensors, raw run reports,
authorization documents and local paths. A benchmark for another variant,
test report or calibration input blocks the build. The receipt is marked
`HOLD` for independent review.

Stage the candidate in a new local directory using the recorded archive
digest. The command verifies the same archive snapshot it copies, checks
each member against the manifest, and preserves the `HOLD` status.

```sh
uv run python -m hydroshield.vision_handoff stage \
  --archive "$candidate_archive" --expected-sha256 "$recorded_archive_sha256" \
  --output-dir "$hub_review_dir"
```

For approved Hub storage, the owner confirms derivative sharing rights and
the exact private model repository. Use the staged members as repository
contents after approval. Keep `README.md` at the root for the model card.
Record the resulting Hub commit alongside the archive and model digests.
Deployment approval follows the separate signed-release procedure below.
[Hub model-card format](https://huggingface.co/docs/hub/model-cards) ·
[Private repository settings](https://huggingface.co/docs/hub/repositories-settings)

### Release contents

Copy `configs/release_bundle.example.json` into the controlled release
directory. Place the data-readiness receipt, robust rules, calibration report,
grouped evaluation and policy snapshot beside it. If vision is enabled, also
include the exact ONNX candidate, its frozen calibration and the signed
release's capture index. Add the target-site receipt as the
`vision_target_validation` artifact. The release signature binds each artifact
digest.

#### Prepare target-camera evidence

1. Freeze the [version 2 target acceptance contract](../src/hydroshield/vision_target_sources.py)
   before scoring. Bind the release ID, ONNX, calibration and pre-test parity
   report digests, authorized
   station, cameras, holdout digest, separate benchmark capture index digest,
   device and serving thread and slot counts. The owner registers the exact
   contract SHA-256 and the site limits for Boundary F1, dry-frame support and
   false positives, parity disagreement, p95 latency and peak RSS. Obtain the
   measured device label on the named host with
   `python -m hydroshield.evaluation.benchmark_target_camera device`.
2. Build the [development inventory](../src/hydroshield/evaluation/build_target_development_inventory.py)
   for the exact locked ONNX variant and the reviewed MaSTr bundle. It binds
   the warm training report, refreeze and locked test to the inventory. Public
   test rows count as development for the separate target test. Version 2
   records both native Pillow RGB and the pixels decoded by the serving
   pipeline, including orientation. Rebuild a version 1 inventory before
   approving its holdout. The producer covers the executable MaSTr manifest.
   The owner accounts for other development data and reviews near-duplicates
   before freezing the target holdout. Foundation-model training overlap
   remains unresolved.
3. Run [target holdout evaluation](../src/hydroshield/evaluation/evaluate_target_camera.py)
   with the approved holdout, capture index, development inventory, model and
   calibration. The holdout records the independently adjudicated masks and
   stable event, sequence and duplicate group IDs. Its digest pins both
   inventories. The evaluator screens exact file bytes, both RGB fingerprints,
   and shared group IDs. Assign every capture sequence and duplicate group
   to one event so a dependent group contributes to a single event score.
   Keep the masks, frames and attempt record in the
   approved evidence workspace. Boundary F1 gives each event with an
   annotated reference boundary equal weight. Dry-frame false positives
   carry their own denominator.
4. Run the [device benchmark](../src/hydroshield/evaluation/benchmark_target_camera.py)
   in a fresh CLI process on the approved device. Use its fixed benchmark
   capture index and configured threads and slots. The warm p95 covers verified
   frame reads through result construction. Peak process RSS includes startup
   and warmup. The benchmark records the device label, Python, ONNX Runtime,
   loaded OpenCV and NumPy versions, and a digest of the serving preprocess
   and ONNX inference source files. Camera startup checks that exact identity
   and the configured threads and slots before loading ONNX. The signed
   evidence reports one measured process. The service load and recovery
   tests separately measure HTTP, overload, RAG where enabled, and rollback.
5. Use the exact pre-test ONNX verification report from the locked candidate.
   The candidate reader checks the training dossier, checkpoint and source
   manifest digests and validates the recorded FP32 and selected compact
   probe verdicts. Record the locked report's `onnx_verification_sha256` as
   `onnx_parity_sha256` in the acceptance contract. The signer and API verify
   the report against that pin and derive maximum mask disagreement from the
   selected variant's probe counts. Keep the checked source bytes beside the
   final release.

From the approved environment, set the shell paths to the controlled inputs and
choose new report paths. `$approved_acceptance_sha256` is the independently
recorded digest.

Build the inventory before approving the holdout, then register
`development_inventory.json` by its SHA-256. Keep its provenance receipt with
the reviewed dossier. Use the chosen variant in `$variant`, for example
`fp32` or `int16_weights`.

```bash
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.build_target_development_inventory \
  --run-dir "$locked_run" --reviewed-bundle "$reviewed_bundle" --variant "$variant" \
  --calibration "$calibration" --output-dir "$new_inventory_dir"
```

Set `$development_inventory` to that exact JSON file.

```bash
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.evaluate_target_camera \
  --approval "$acceptance" --approved-acceptance-sha256 "$approved_acceptance_sha256" \
  --holdout "$holdout" --capture-index "$holdout_index" \
  --development-inventory "$development_inventory" --data-root "$holdout_root" \
  --model "$onnx" --calibration "$calibration" --output "$target_evaluation_dir"

PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.benchmark_target_camera measure \
  --acceptance "$acceptance" --acceptance-sha256 "$approved_acceptance_sha256" \
  --model "$onnx" --calibration "$calibration" --capture-index "$benchmark_index" \
  --data-root "$benchmark_root" --requests "$approved_requests" --warmups "$approved_warmups" \
  --output "$runtime_benchmark"

uv run hydroshield-release build-vision-target \
  --acceptance "$acceptance" --evaluation "$target_evaluation_dir/target_evaluation.json" \
  --parity "$onnx_verification_report" --benchmark "$runtime_benchmark" \
  --calibration "$calibration" --output "$target_validation"
```

Include the four source artifacts in the unsigned release inventory along with
`vision_target_validation`.

| Artifact role | Use the exact file |
| --- | --- |
| `vision_target_acceptance_contract` | Approved acceptance contract |
| `vision_target_evaluation` | `target_evaluation.json` from the holdout evaluator |
| `vision_onnx_parity` | Pre-test `onnx_verification/report.json` |
| `vision_target_runtime_benchmark` | Runtime benchmark receipt from the approved device |

The signer and API derive the same summary from the signed source bytes and
hold on missing files, mismatched evidence or failed limits. The release owner
verifies data authority, independent review and the machine and workload used.
Previously measured public-camera scores remain research evidence.
`GET /v1/vision/target-metrics` returns the signed target measurements and
limits with required `case:evaluate` permission and successful camera
startup. It binds the response to the release ID and manifest SHA-256 used
by readiness. `GET /v1/vision/metrics` serves the optional public-test receipt.

Sign or verify a generated rehearsal bundle using the signed
`"vision_use": "synthetic_fixture"` marker and `--allow-synthetic-vision`.
Start the disposable fixture service with
`HYDROSHIELD_ALLOW_SYNTHETIC_VISION=1`. Other vision bundles require target
validation. The vision hold appears in `/v1/vision/readiness` while a valid
telemetry-only case can still be evaluated through the same service.

Prepare a new unsigned manifest with artifact hashes. Preparation leaves the
status and owner fields as provided and needs no signing key.

```bash
uv run hydroshield-release prepare \
  --input /approved/release/release_bundle.draft.json \
  --output /approved/release/release_bundle.review.json
```

The named owner reviews the artifact digests and scope, sets the approved
status and owner in the final unsigned manifest and records the SHA-256 of
those exact bytes. Use the digest from that recorded approval. Any edits
after review require a new approval digest.

```bash
# Set reviewed_release_sha256 from the release owner's approval record.
uv run hydroshield-release sign \
  --input /approved/release/release_bundle.review.json \
  --reviewed-sha256 "$reviewed_release_sha256" \
  --output /approved/release/release_bundle.json

uv run hydroshield-release verify \
  --bundle /approved/release/release_bundle.json
```

The signer preserves the reviewed hashes and checks the files against them.
The signing CLI and API check the same signed camera prerequisites. Both
output steps create new files. Supply
`HYDROSHIELD_RELEASE_HMAC_KEY` through the approved process environment or
secret manager. Verification covers the signed manifest and artifact
prerequisites. Start the named runtime and check `/ready` for ONNX startup.

### Start and inspect the server

Use one worker for the measured single-process camera profile. The research
container sets one worker explicitly. Re-measure the service workload if the
deployment adds workers or replicas. Camera runtime mismatches leave
telemetry available and appear in REST, dashboard and A2A readiness.

```bash
uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
curl http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/ready
```

Without a valid bundle the expected result is a healthy `NOT_READY` process and
a `503` readiness response. That is safe behavior, not a failed deployment.

## Current gaps and next actions

| Priority | Gap | Evidence that closes it |
| ---: | --- | --- |
| 1 | No target-utility authorization or source sample | Signed scope plus audited dictionaries and receipt |
| 2 | No time-aligned incident/outcome records | Grouped replay manifest with acknowledgements and dispositions |
| 3 | No approved rules, workload budget or calibration | Frozen detector artifact and grouped report |
| 4 | No target image-mask data | Optional reviewed manifest and leakage audit |
| 5 | No controlled vision candidate | Calibrated checkpoint, locked test scorecard, ONNX parity and digest |
| 6 | No approved SOP snapshot | Effective exact-scope policy artifact |
| 7 | No whole-path Mac measurement | p95 latency, peak RSS, cold start and failure report |
| 8 | No field outcome | Read-only shadow pilot against the recorded baseline |

The immediate camera dependency is the accountable duplicate decision. The
future utility track starts with a permissioned schema sample and a signed
study scope.
