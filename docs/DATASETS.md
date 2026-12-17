# HydroShield datasets and required records

Two public camera-segmentation sources and three public satellite product
families are in the current research scope. Large camera training remains a
remote/accelerated option; a bounded satellite AOI may be audited and summarized
locally. `configs/datasets.yaml` is the camera catalog and
`configs/satellite_context.yaml` is the satellite contract. Raw datasets and generated reports live under
`~/Desktop/HydroShield-data/data/`. The `data/raw` and `data/reports` paths
below are relative to the external workspace. Null revisions and
`REVIEW_REQUIRED` still block admission.

The counts, problems and uses of every dataset are in [Datasets and the product pipeline](DATASET_DEEP_DIVE.md).

## Current answer: what feeds which model

The [satellite experiment](SATELLITE_EVALUATION.md) used Sen1Floods11 hand masks paired with Sentinel-2 imagery. The [split record](../tests/fixtures/optical/splits.csv) separates training, validation and test events. Only public counts, provenance and hashes are included. Raw inputs, predictions and weights stay in the data workspace.

MaSTr1325 is reserved for a separately authorized camera training run after [duplicate review](MASTR1325_DUPLICATE_REVIEW_GATE.md). Keep tabular, security, language and public context studies independent of both segmentation studies.

| Dataset or product | Present now | Label status | Learning role now | Metrics or calculations | GPU vision run |
| --- | --- | --- | --- | --- | --- |
| MaSTr1325 | 1,325 image/mask pairs outside Git; archive and manifest hashes frozen | Human-reviewed pixel labels: environment `0`, water `1`, sky `2`, ignore `4`; HydroShield maps `0/2` to background, `1` to water and `4/255` to ignore | **Supervised** binary semantic segmentation and transfer learning | BCE + Dice loss; water IoU; mean IoU; Boundary F1 at 3 px; mean absolute waterline error in pixels; dry-scene false-positive rate; PyTorch/ONNX parity | **Yes: sole active dataset** |
| FloodNet Track 1 | Catalog only; files not attached | About 400 labeled UAS images with ten-class masks and about 1,050 unlabeled training images | Candidate **semi-supervised** aerial stress test; only explicit `Water` would map to water | Per-class IoU/mean IoU and boundary error, reported separately | No; terms and groups unresolved |
| RIWA | Metadata audit only; not downloaded into the run | Published binary river-water masks, with source-level provenance and checkpoint-overlap questions | Candidate supervised freshwater comparison | IoU and boundary metrics after rights, provenance and independent-test review | No |
| Kaggle Water Potability | 3,276 rows in `data/raw`; 1,434 missing cells | Binary row label `Potability`; nine numeric predictors | **Supervised CPU baseline** for exploratory risk screening, not image learning | Average precision, ROC AUC, balanced accuracy, sensitivity, specificity, F1, Brier score, expected calibration error | No |
| Brisbane water monitoring | 30,894 timestamped rows; 20 columns; 50,159 missing cells | No potability, incident or segmentation target; quality fields are observations, not outcome labels | EDA and possible future **unsupervised** time-series/shift work after provenance and station-group recovery | Missingness, coverage, drift, robust median/MAD anomaly and station/time slices | No |
| Kaggle Water and Air Quality | 3,963 city-index rows plus 9,450 WHO particulate rows | City `WaterPollution` index and air-quality fields; not lab potability labels | Context EDA only | Descriptive distributions and missingness; no model score accepted | No |
| NASA Clear Lake WQ | Official catalog plus an unverified local archive | Environmental physical, chemical and biological observations; no potable/non-potable label | Future representation/shift evaluation after an official release is pinned | Coverage, missingness, temporal/site shift and measurement-specific summaries | No |
| NASA Great Lakes WQ | Official catalog only | Environmental measurements; no potability label | Future geographic stress-test candidate | Coverage and geographic/temporal shift; no current model metric | No |
| NASA coastal ancillary | Catalog only | Geospatial grids, centroids and EEZ buffers; no water-quality target | Excluded until license and modeling value are justified | None | No |
| BATADAL development CSVs 03/04 | 8,761 normal rows and 4,177 partially labelled rows in `data/raw` | CSV 03 uses `0` for normal. CSV 04 has 219 known-positive and 3,958 `-999` unknown rows. | Separate normal-only defensive replay for simulated pressure and level readings | Labelled-window coverage and delay, false review starts on assured-normal days, unknown-hour workload. [Replay](DATA_MODEL_SERVICE_READINESS.md#defensive-telemetry-replay) | No |
| OT-ICS CyberSecReason | 504 training and 56 test question/answer rows | Supervised language pairs, not sensor or water labels | Excluded from both the water model and operator formatter | No accepted HydroShield metric | No |
| Sentinel-1 RTC and Sentinel-2 L2A | One bounded real item from each sensor is processed | No HydroShield outcome label; derived surface-water indices are context | Deterministic/unsupervised context calculations, not learned segmentation | NDWI, MNDWI, quality-masked water fraction, change and cross-sensor gap | No |
| GEOID-Flood v1.1 | 32 pinned pre/post Sentinel-1 RTC tiles across eight held-out flood activations | CEMS-derived background, permanent water, flooded water and ignore labels | External satellite threshold comparison on a 10 m grid | Pooled and per-activation surface-water and flooded-water IoU, precision and recall. [Replay](DATA_MODEL_SERVICE_READINESS.md#satellite-radar-reference) | No |
| NASA GPM IMERG | 48 half-hour observations in one native cell for the Itajaí/Blumenau research window | No outcome label | Rainfall context only | 1.675 mm accumulated and 48/48 interval coverage on 2023-09-09 UTC | No |

There is **no active clustering model** in the GPU pipeline. Spherical
prototypes, k-means and PCA remain proposed research methods until an executed,
revision-bound report exists. The implemented unsupervised elements are
diagnostics: robust median/MAD anomalies and satellite index calculations.
AutoLabeler is not a dataset or a mask generator; it only ranks whole images
for human review and leaves `mask_path` empty.

## Current GPU training gate

The MaSTr structural audit passed for all 1,325 pairs. The revision-bound visual
EDA gate also passed: 1,065 train, 131 calibration and 129 test-role rows, zero
sensor-degraded frames and nine reverse-normalized overlays. All 1,325 rows lack
publisher condition tags, and the source archives do not expose true capture
groups. The current split therefore supports **exploratory learnability only**;
it cannot support a capture-independent, freshwater, utility or drinking-water
safety claim. The next executable step is the authorized ten-image overfit gate
on Colab GPU, followed by warm training only if water IoU reaches `0.95` on the
same ten images.

## Core public satellite context

| Source | Product role | Implemented maths | Evidence still missing |
| --- | --- | --- | --- |
| NASA GPM IMERG | Half-hourly gridded precipitation accumulation and anomaly context | `precipitation_accumulation`, coverage counts, robust median/MAD anomaly | 48 real CMR records are pinned; authorized pixels, accumulation, gap audit and event comparison remain |
| Sentinel-1 GRD/RTC | Cloud-robust radar water-extent context | RTC VV/VH clipping/alignment; quality-masked fraction and cross-sensor gap require a reviewed derived mask | One real RTC item is processed; independent backscatter/mask policy, threshold and ground truth remain |
| Sentinel-2 Level-2A | Clear-sky optical surface-water context | NDWI, MNDWI, quality-masked water fraction and baseline change | One real L2A item is processed; independent mask/alignment review, calibrated threshold and event ground truth remain |
| OGC STAC | Searchable item/collection/asset provenance | Required manifest fields and bounded Earth Search/Planetary Computer items are recorded | Provider/revision review and future immutable run receipts remain required |

These sources are core because they make flood/drought context measurable, not
because they solve drinking-water contamination. They cannot replace online
sensors, laboratory methods, operator outcomes or approved procedures. The
current code and bounded real Sentinel run prove pipeline execution only; no
satellite performance or operator-value result exists.
See [ADR-005](ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md).

### Current storage boundary

- `~/Desktop/hydroshield-data/` contains the MaSTr1325 and Colab workspaces; it
  contains no GPM or Sentinel assets today.
- `HydroShield-controlled/satellite/itajai_blumenau_research_aoi_v1/` contains
  the bounded public satellite run. Because that path is inside the project tree
  and not covered by the current `.gitignore`, move it to an approved external
  controlled root or add an explicit exclusion before repository
  initialisation or packaging.
- Do not concatenate satellite context with MaSTr masks. The paths differ in
  units, labels, evidence class and permitted claims.

## Public segmentation sources

| Dataset | Project use | Labels used | Domain limitation | Required action |
| --- | --- | --- | --- | --- |
| [MaSTr1325](https://www.vicos.si/resources/mastr1325/) | Authorized thesis-only warm-start and ten-image overfit source | `0` environment, `1` water, `2` sky, `4` ignore; mapped to background/water/ignore by `configs/data_contract.yaml` | 1,325 images from a coastal USV around the Gulf of Koper; it is not a fixed freshwater camera or a multi-basin LOSO dataset | Run overfit and exploratory transfer-learning gates; still obtain true capture groups or an independent holdout before any generalization claim |
| [FloodNet Track 1](https://github.com/BinaLab/FloodNet-Challenge-EARTHVISION2021) | Secondary aerial-view domain stress test; report separately from MaSTr1325 | Only the explicit `Water` class maps to water by default; flooded-road/building semantics require review | Post-Hurricane Harvey UAS imagery; it does not demonstrate eye-level shoreline accuracy | Verify download/use terms, attach only labeled semantic-segmentation data, record checksum/revision, and define UAS capture groups |

The MaSTr1325 publisher documents pixel labels and CC BY 4.0 directly. The FloodNet repository documents 2,343 UAS images, its train/validation/test split, and ten semantic classes, but the repository page does not state a dataset license. HydroShield therefore keeps FloodNet at `REVIEW_REQUIRED` until the release owner records the applicable terms.

The metadata-level [RIWA and MaSTr1325 audit](ADR-006-PUBLIC-VISION-DATA-AUDIT.md) records RIWA’s noncommercial terms, the ADE20K pretraining-overlap risk and the independent-test gates. RIWA is a candidate, not an added training source.

## Model source

The zero-shot and warm-start code is configured for
[`nvidia/segformer-b0-finetuned-ade-512-512`](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512)
at revision `489d5cd81a0b59fab9b7ea758d3548ebe99677da`. An external
receipt authorizes this exact revision only for the named noncommercial,
thesis-only exploratory run. It does not authorize product, commercial or
generalization claims. ADE pretraining may overlap RIWA source images, so RIWA
is excluded from this run; see [ADR-006](ADR-006-PUBLIC-VISION-DATA-AUDIT.md).
The resolved `water`, `sea`, `river`, and `lake` mappings remain a baseline
mapping, not a binary head or target-site result.

This is an upstream pretrained starting checkpoint, not a HydroShield
foundation model and not evidence that HydroShield training occurred. The
external `TRAINING_STATUS.json` records `training_started: false` and
`project_bundle_executed_in_colab: false`; no project weights, locked test result
or ONNX candidate exists. DINOv2, SigLIP and SAM 2 remain proposed offline
research components without an executed project receipt.

## Required manifest evidence

Before a row enters training or evaluation, record:

- immutable `sample_id`, dataset name, source revision, and reviewed license record;
- image and mask paths;
- `site_id`, `camera_id`, capture `sequence_id`, and defensible `group_id`;
- train, calibration, or test split with no group crossing;
- observed condition tags when available, never guessed tags;
- exact or visual duplicate audit result;
- mask mapping revision and the observed source-label set.

## Target-site request after the public baseline

Public experiments can establish performance only on their declared public benchmark, not utility performance. After the public model and reproducible benchmark are ready, and after reviewing their failures, seek permitted fixed-camera frames from the intended site with timestamps, camera identity, sequence grouping, and simple reviewed waterline/mask annotations. Sampling should cover the failures actually observed—such as glare, darkness, shadow, turbidity, wet pavement, debris, or dry scenes—rather than promising a target accuracy in advance.

No stakeholder frame should be uploaded to Kaggle or a public Hub until the data owner authorizes that processing and artifact-release path.

## Tabular water-quality and adjacent sources

These datasets belong to a separate human-reviewed risk-screening track. They
must not be joined row-wise merely because their titles contain “water”.

| Source | Observed content | Decision |
| --- | --- | --- |
| [Kaggle Water Potability](https://www.kaggle.com/datasets/adityakadiwal/water-potability) | 3,276 rows, nine measurements, binary `Potability`; 1,434 missing cells | Exploratory supervised baseline only |
| [Kaggle Water and Air Quality](https://www.kaggle.com/datasets/patricklford/water-and-air-quality) | City air/water-pollution indices plus WHO particulate data | Context EDA only; exclude from drinking-water training |
| Kaggle OT-ICS CyberSecReason | 560 security Q&A rows across train/test | Separate security research; exclude from water and formatter training |
| [NASA Clear Lake WQ](https://data.nasa.gov/dataset/water-quality-wq-monitoring-program-for-clear-lake-ca-99c8e) | Environmental lake monitoring, 2019–2023 | Pin official release for representation/shift work; not a potability label |
| [NASA Great Lakes WQ](https://data.nasa.gov/dataset/water-quality-measurements-from-the-great-lakes-a9b22) | Environmental measurements, 2008–2026 catalog coverage | Candidate geographic stress test; not a potability label |
| [NASA coastal ancillary](https://data.nasa.gov/dataset/indicators-of-coastal-water-quality-ancillary-data) | Historic geospatial grids, centroids, and EEZ buffers | Exclude until license and modeling value are reviewed |
| Existing Brisbane monitoring file | 30,894 time-series rows | Audit provenance, units, station groups, and target before use |
| [Brisbane City Council recreational enterococci](https://data.brisbane.qld.gov.au/explore/dataset/waterway-health-recreational-enterococci-monitoring-results/) | 3,630 date-only site records, including qualified counts and `NT`/`NA` codes | [Offline lab evidence rehearsal](DATA_MODEL_SERVICE_READINESS.md#recreational-laboratory-evidence-rehearsal) |
| Existing BATADAL files | Industrial control telemetry | Separate defensive-anomaly track |

The machine-readable catalog, checksums, and explicit stop conditions are in
`configs/water_quality_datasets.yaml`. The generated audit in
`data/reports/water_quality/dataset_audit.json` records structure and
missingness without reproducing source rows.

## Curated LLM behavior data

The operator formatter accepts conversational JSONL only after authorization and
case-level leakage checks. Fine-tuning data teaches response structure,
citation/refusal behavior, and allowed-action copying. Current thresholds, SOP
facts, water measurements, and regulatory applicability remain in scoped RAG.
OT-ICS is deliberately excluded because its exploit-heavy generic Q&A does not
match this mission.

## Primary source index

- [MaSTr1325 publisher page](https://www.vicos.si/resources/mastr1325/) and
  [publisher download page](https://data.vicos.si/borja/viamaro/index.html)
- [FloodNet challenge repository](https://github.com/BinaLab/FloodNet-Challenge-EARTHVISION2021)
- [RIWA dataset card](https://www.kaggle.com/datasets/franzwagner/river-water-segmentation-dataset)
  and [dataset DOI](https://doi.org/10.34740/kaggle/dsv/4901781)
- [Kaggle Water Potability](https://www.kaggle.com/datasets/adityakadiwal/water-potability),
  [Water and Air Quality](https://www.kaggle.com/datasets/patricklford/water-and-air-quality),
  and [OT-ICS CyberSecReason](https://www.kaggle.com/datasets/mahmoudrabie2004/ot-ics-cybersecreason)
- [NASA Clear Lake WQ](https://data.nasa.gov/dataset/water-quality-wq-monitoring-program-for-clear-lake-ca-99c8e),
  [NASA Great Lakes WQ](https://data.nasa.gov/dataset/water-quality-measurements-from-the-great-lakes-a9b22),
  and [NASA coastal ancillary](https://data.nasa.gov/dataset/indicators-of-coastal-water-quality-ancillary-data)
- [BATADAL official dataset description](https://www.batadal.net/data.html)
- [NASA GPM IMERG collection directory](https://cmr.earthdata.nasa.gov/search/site/collections/directory/GES_DISC/gov.nasa.eosdis),
  [Copernicus Sentinel-1 documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html),
  and [Sentinel-2 documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html)
- [Pinned SegFormer-B0 model card](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512)

The Brisbane file has no retained authoritative publisher URL or station
identifier in the current receipt. It remains local audit material, not an
approved source, until that provenance is recovered.
