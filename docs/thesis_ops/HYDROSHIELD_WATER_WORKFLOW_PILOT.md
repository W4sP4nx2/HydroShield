# HydroShield water workflow and pilot contract

**Users.** Duty operators review time-sensitive incidents and own acknowledgement.
Water-quality analysts verify samples, methods and interpretations. An OT lead
adjudicates security cases in a separate defensive queue.

**Value hypothesis.** HydroShield reduces the time needed to review and
acknowledge evidence while preserving coverage and keeping review workload within
the utility’s agreed limits. Start with one authorized site and one frozen intake
turbidity rule. The broader screens show the product structure with synthetic fixtures.

## Offline public-data pilot

Use one historical question for the first pilot. **Does same-day satellite
imagery add value to field measurements when prioritizing a western Lake Erie
sample for chlorophyll-a review?** A water-quality analyst can inspect the
source evidence and the model's abstentions. Budget five working days for data
and evaluation work and two short sessions with an independent reviewer.
The pilot is a read-only retrospective experiment.
Versioned public pilot evidence (`../HydroShield-data/data/evidence/PUBLIC_PILOT_EVIDENCE.v14.json`).

Use the
Lake Erie v1 manifest (`../HydroShield-data/data/evidence/lake-erie-2020-21-pilot-v1/LAKE_ERIE_PILOT_MANIFEST.v1.json`).
It binds 272 NOAA surface samples from eight stations and 37 sampling days
to field readings, laboratory outcomes and satellite coverage checks. The
NOAA dictionary says the sample clock is Eastern Time. The manifest converts
it to UTC and preserves measurement units and censored laboratory results.
Report issue times are unavailable. The pilot measures retrospective
association and makes no claim about result availability at review time.
[NOAA accession 0254720 v1.1](https://www.ncei.noaa.gov/metadata/granule/geoportal/rest/metadata/item/GLERL-CIGLR-HAB-LakeErie-water-qual.0254720/html) ·
[Sampling and laboratory methods](https://essd.copernicus.org/articles/15/3853/2023/) ·
[Satellite catalogue](https://github.com/Element84/earth-search/blob/main/README.md).

Reserve the nearshore block (WE6 and WE9) in 2021 for spatial and temporal
holdout. Develop on the other six stations in 2020 and group all records from
each sampling day together, including nearby scene crops. Leave the other
year–station combinations excluded. Use measured sample coordinates. An
imagery match needs the same local date, at most three hours of separation,
and a water-class centre plus at least five water-class pixels in the native
20 m 3×3 scene-classification window. Treat this as an image-quality check.
Reference masks need separate review.

| Coverage | Development | Proposed holdout |
| --- | ---: | ---: |
| Samples with a scene in the catalogue window | 16 | 16 |
| Independent sampling days in that window | 6 | 8 |
| Samples passing the native pixel check | 8 | 2 |
| Independent days passing the native pixel check | 3 | 1 |

Retained Sentinel-2 rasters link both held-out stations to the 2 August 2021
visit. The other candidate days stay visible in the coverage denominator.

### Evidence for the next decision

1. **Admit a cohort before fitting.** Require six usable development visit
   dates across at least four stations and four usable held-out dates with
   both reserved stations represented. Require at least four reference samples
   per classification class across at least two dates per class. A reviewer
   checks the join, sample qualifiers, scope, and study split while held-out
   values are sealed from model selection. Report reasons for all exclusions.
2. **Make the imagery comparison once.** Freeze the 75th percentile of exact
   development chlorophyll-a results as the research threshold. Compare
   field-only logistic regression with the same model plus one fixed image
   feature. Use the same paired holdout for both. Report average precision,
   precision and recall at the frozen operating point, prevalence, and a paired
   sampling-day uncertainty interval. Advance to a second offline replication
   if the gain in average precision is at least 0.05 absolute and the paired
   interval supports improvement. Treat these as pilot decision criteria.
3. **Score the companion tasks separately.** Compare surface-water masks with a
   fixed water-index baseline using water IoU and Boundary F1 on independent
   reviewed masks. Report event recall and false reviews per eligible site-visit
   for independently adjudicated anomalies. For RAG, use 20 held-out reviewed
   questions, including five requiring abstention, and report Recall@5, source
   and citation accuracy, and correct abstention. Keep any metric pending if
   its reference labels or denominator are missing. An invalid citation,
   unsupported health claim, or split leak stops progression.

### Extended cohort evidence

Manifest v2 (`../HydroShield-data/data/evidence/lake-erie-2018-22-pilot-v2/LAKE_ERIE_PILOT_MANIFEST.v2.json`)
keeps the original split. It adds earlier 2018 and 2019 development visits
outside WE6 and WE9 and 2022 holdout visits at those two stations. The same
quality rule identifies 18 development samples on seven dates across four
stations and 12 holdout samples on six dates at both stations.

The inclusive 75th percentile of the 18 exact, paired development assays is
20.055 µg/L. The cutoff applies only to this research comparison. The held-out
cohort has nine samples above it and three at or below it, from five and two
dates respectively.

**Version 2 decision.** The date and geography check passes. The forward-time
classification cohort remains below the lower-class requirement. Preserve the
reserved sites and avoid selecting individual samples by their assay.
[NOAA archive series](https://doi.org/10.25921/11da-3x54) ·
[2018 and 2019 archive paths](https://noaa-glerl.github.io/R-NCEI-data-retrieval.html) ·
[2022 archive](https://www.ncei.noaa.gov/archive/archive-management-system/OAS/bin/prd/jquery/accession/details/292222).

Reproduce the extended intake evidence offline from the Desktop HydroShield
checkout.

```sh
evidence="$HOME/Desktop/HydroShield-data/data/evidence"
uv run --offline --no-sync python -m hydroshield.evaluation.lake_erie_pilot_extension \
  --base "$evidence/lake-erie-2020-21-pilot-v1" \
  --extension "$evidence/lake-erie-2018-22-pilot-v2" \
  --output /tmp/lake-erie-pilot-extension-rerun.json
```

### Spatially held-out chlorophyll-a comparison

Manifest v3 (`../HydroShield-data/data/evidence/lake-erie-pilot-v3/LAKE_ERIE_PILOT_MANIFEST.v3.json`)
adds the full archived 2017 reserve-station season, screened using the same
spatial and imagery rules. It contributes four matched observations across
two dates. The combined test has 16 samples, eight dates and both reserved
stations. Eleven samples exceed the fixed development cutoff and five are
at or below it. The 2021–22 subset remains separate and below the four-sample
lower-class requirement.

Fit two fixed L2 logistic regressions on 18 development cases. Both use
turbidity, CTD temperature and dissolved oxygen with development-set median
imputation and scaling. The imagery model adds the difference-to-sum ratio of
Sentinel-2 B05 and B04 at the same 20 m footprint. Select scenes by frozen
water-pixel quality and time difference. For the 10 scenes where legacy Earth
Search band metadata advertised a nonzero offset and the item flagged that it
had already applied it, apply scale only. The 2020 exact-product Collection 1
check found a 1,000-DN difference. The 2022 same-datatake, same-baseline
Planetary Computer comparison found differences of 1,001 to 1,003 DN.
[Reference index](https://doi.org/10.1016/j.rse.2011.10.016) ·
[Earth Search offset issue](https://github.com/Element84/earth-search/issues/66) ·
Raster cross-check (`../HydroShield-data/data/evidence/lake-erie-pilot-v3/RADIOMETRY_CROSSCHECK.json`).

| Spatial holdout model | Average precision | Precision at 0.50 | Recall at 0.50 |
| --- | ---: | ---: | ---: |
| Field only | 0.578 | 0.600 | 0.545 |
| Field and imagery | 0.673 | 0.733 | 1.000 |

The test positive fraction is 0.688, which is also the average precision of
a constant score. The imagery model's gain over field only is 0.095. The
95% paired visit-date bootstrap interval runs from −0.101 to +0.333.
**Keep the expansion decision on hold.** The interval includes no gain and
the imagery score is below the constant-score baseline. A larger independent
forward-time cohort is needed for a useful replication decision. This
comparison addresses prioritization for an archived chlorophyll-a assay.
Drinking-water safety and field anomaly performance remain unverified in
this cohort. The following comparisons cover shoreline mapping and
public archive retrieval.
Classification scorecard (`../HydroShield-data/data/evidence/lake-erie-pilot-v3/CLASSIFICATION_SCORECARD.v2.json`).

```sh
snapshot="$HOME/Desktop/HydroShield-data/data/evidence/lake-erie-pilot-v3"
uv run --offline --no-sync python -m hydroshield.evaluation.lake_erie_chlorophyll_pilot \
  --manifest "$snapshot/LAKE_ERIE_PILOT_MANIFEST.v3.json" \
  --pixels "$snapshot/CLASSIFICATION_PIXELS.v2.json" \
  --output /tmp/lake-erie-chlorophyll-scorecard-rerun.json
```

### Forward-time check on the same reserved stations

Manifest v4 (`../HydroShield-data/data/evidence/lake-erie-forward-pilot-v4/LAKE_ERIE_PILOT_MANIFEST.v4.json`)
adds 43 NOAA surface records at WE6 and WE9 in 2026. Of those, 12 have
a scene in the time and location window and five from three dates pass the
water-pixel screen. Require an overpass within three hours of both recorded
visit endpoints. The live feed has no per-row time zone. This replay uses
Eastern local time, the convention documented for the earlier weekly
archive. The reported clock is arrival and departure. Lab issuance times
remain unknown. [GLERL weekly data](https://www.glerl.noaa.gov/res/HABs_and_Hypoxia/wle-weekly-current/).

Keep the same 18 development cases, two model specifications, scaling
rule and 20.055 µg/L target cutoff. The combined 2021, 2022 and 2026
holdout has 17 cases across nine dates, with 12 above and five at or
below the cutoff. The five 2026 cases alone have insufficient class
support for a score under the pilot rule.

| Forward holdout model | Average precision | Precision at 0.50 | Recall at 0.50 |
| --- | ---: | ---: | ---: |
| Field only | 0.647 | 0.600 | 0.500 |
| Field and imagery | 0.791 | 0.769 | 0.833 |
| Constant ranking | 0.706 | | |

The increase in average precision is 0.144, with a paired visit-date
bootstrap interval from −0.003 to +0.329. **Keep expansion on hold.** The
combined comparison uses previously inspected 2021–22 cases and five new
2026 cases. A new cohort with sufficient examples in both classes remains
the test for independent replication. Forward scorecard (`../HydroShield-data/data/evidence/lake-erie-forward-pilot-v4/CLASSIFICATION_FORWARD_SCORECARD.v1.json`) ·
Source and pixel receipts (`../HydroShield-data/data/evidence/lake-erie-forward-pilot-v4/EVIDENCE_INDEX.json`).

### What the imagery result supports

**Decision. Hold expansion and run one independent offline replication.**
On 17 paired samples across nine held-out dates, adding imagery raised
average precision from 0.647 to 0.791. The visit-level 95% interval for
the gain runs from −0.003 to +0.329. The gain stayed positive after
omitting each date individually (+0.099 to +0.248) and each year
individually (+0.090 to +0.102). These sensitivity checks reuse the same
predictions. Neither the 2021, 2022 nor 2026 subset meets the standalone
class requirement, and the two published comparisons share 12 identical
predictions across six dates. Temporal consistency remains unverified.

Bar chart of imagery coverage and average precision gain. Seventeen of 124 samples were scored. The pooled interval crosses zero, and all three leave-one-year-out estimates stay positive. (`../HydroShield-data/data/evidence/lake-erie-temporal-diagnostic-v1/LAKE_ERIE_TEMPORAL_EVIDENCE.png`)

- **Coverage and class mix.** Of 124 reserved-station samples, 52 had a
  catalogue match and 17 passed the water-pixel screen. The scored samples
  were above the research cutoff in 12 of 17 cases. The unscored samples
  were above it in 62 of 107. The 2022 subset contributed nine of the 12
  scored higher results. A different mix of visits could change the
  comparison. The 2026 archive identifies where imagery was lost. Of 43
  station records, 31 had no scene returned by the archived same-day
  search, five had cloud codes at every sampled center, two had only
  no-data centers, and five passed. The largest recorded loss occurred
  at catalogue matching. Retain field-only visits and record expected
  and actual acquisition times, the catalogue query, and the local
  pixel quality result during replication.
  Coverage audit (`../HydroShield-data/data/evidence/lake-erie-2026-imagery-coverage-v1/LAKE_ERIE_2026_IMAGERY_COVERAGE.v1.json`)
  · [Copernicus scene classes](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S2L2A.html#units).
- **Date and scene effects.** Of three same-date station pairs whose lab
  results fell on opposite sides of the cutoff, the imagery model ranked
  two correctly and the field-only model ranked one. The imagery model
  still reversed the 18 July 2022 pair. Seasonal conditions or scene
  characteristics could contribute to the pooled gain. For all 17 scores
  the selected scene agrees with the first quality-screened scene and the
  pixel receipt. For 12 of those scores, it differs from the manifest's
  summary retained-scene field. Use the per-record pixel receipt to trace
  the actual assessed imagery. The joined classification manifest (`../HydroShield-data/data/evidence/lake-erie-classification-evidence-v1/LAKE_ERIE_CLASSIFICATION_EVIDENCE_MANIFEST.v1.json`)
  includes all 603 source observations and gives each record its site,
  visit, field and lab values, classification target, and reason for
  inclusion or exclusion. Read `scoring_imagery.scene_id` and the pixel
  receipt record ID for the evaluated input. The join reproduced all
  reported held-out metrics. [Reproduction code](../../src/hydroshield/evaluation/lake_erie_evidence_join.py).
- **Missing decision-time and independent evidence.** None of the 124
  records contains the lab issue time. Future visits need independently
  timed field readings, usable imagery, exact lab results and their
  report issue times. Log the reason for every unavailable image or
  assay. Open the locked cohort only after the matchup and split rules
  are frozen.

Use a second read-only cohort with new sites and future visits. Apply the
existing development cutoff, image-quality rule, and field-only, combined
and constant-ranking baselines to the same eligible cases. Require at
least four lab outcomes on each side of the cutoff, with each class
represented on at least two visits. Advance to further research only if
the imagery gain is at least 0.05, the visit-level 95% interval supports
improvement, and the combined ranking beats the constant baseline.
Report the eligibility denominator and keep the companion segmentation,
anomaly and retrieval gates in scope.

**Check the visit budget before funding collection.** The 2026 archive has
23 visit dates, six dates with a catalogue scene, three with usable imagery,
and two with a paired higher and lower lab result. Four dates of that
paired pattern would meet the existing class, visit and station minimums.
Reusing the historical mix of date patterns gives the following sensitivity
for collection planning.

| Visit dates | All archived date patterns | Only dates with a scene in the archive |
| --- | ---: | ---: |
| 8 | 0.3% | 25.9% |
| 16 | 4.5% | 83.4% |

The catalogue-conditioned scenario uses scene availability observed after
the visits. Its 16-date estimate ranges from 40.2% to 93.5% when one
archived date is omitted. The calculation uses two successful paired dates
and assumes independent future date slots with the observed mix. It
estimates collection eligibility and has no model-performance criterion.
Check planned acquisition opportunities prospectively, keep field-only
visits in the coverage denominator, and set a visit cap before examining
the lab outcomes. Visit-budget sensitivity (`../HydroShield-data/data/evidence/lake-erie-visit-planning-v1/LAKE_ERIE_VISIT_PLANNING.v1.json`).

> We saw a promising increase in ranking accuracy on the visits we could
> match. Coverage was low and the uncertainty still includes no gain.
> A new blind replication is the next decision, and the question is
> whether imagery helps prioritize lab review.

Verified diagnostic and figure (`../HydroShield-data/data/evidence/lake-erie-temporal-diagnostic-v1/EVIDENCE_INDEX.json`)
· [Reproduction code](../../src/hydroshield/evaluation/lake_erie_temporal_diagnostics.py).

### Spatially held-out shoreline comparison

A fixed satellite baseline covers two nonoverlapping Maumee Bay areas on
six of the reserved 2021–2022 dates. Both indices use a threshold above
zero on the same 20 m Sentinel-2 grid and the same eligible pixels. The
reference raster uses USGS mapped water polygons, with mapped wetlands
and unsuitable Sentinel scene classes excluded. All 12 chips passed the
quality gate, yielding 272,117 of 304,320 pixels. [USGS NHDPlus HR](https://hydro.nationalmap.gov/arcgis/rest/services/NHDPlus_HR/MapServer).

| Fixed baseline | Water IoU | Water precision | Water recall | Mean Boundary F1 |
| --- | ---: | ---: | ---: | ---: |
| NDWI | 0.843 | 0.916 | 0.914 | 0.690 |
| MNDWI | 0.853 | 0.914 | 0.927 | 0.702 |

Water metrics pool pixel counts. Boundary F1 averages the 12 chips at a
tolerance of three native pixels. The scores quantify agreement with a
static USGS map in one bay. The optical flood-event check below uses
separate same-day hand labels. Local shorelines still need their own
reference where the decision depends on shoreline accuracy.
Shoreline scorecard (`../HydroShield-data/data/evidence/lake-erie-shoreline-pilot-v1/SHORELINE_SCORECARD.v1.json`) ·
Evidence index (`../HydroShield-data/data/evidence/lake-erie-shoreline-pilot-v1/EVIDENCE_INDEX.json`).

```sh
evidence="$HOME/Desktop/HydroShield-data/data/evidence"
uv run --offline --no-sync python -m hydroshield.evaluation.lake_erie_shoreline_pilot \
  --snapshot "$evidence/lake-erie-shoreline-pilot-v1" \
  --output /tmp/lake-erie-shoreline-scorecard-rerun.json
```

### Optical surface water in two held-out flood events

The FloodPlanet pilot carried the Lake Erie NDWI and MNDWI thresholds
above zero to two geographically separate flood events. The publisher’s
hand labels are based on same-day 3 m PlanetScope imagery. The reference
was transferred by area to the Sentinel-2 grid and scored on a common
optical footprint. Two of the six preselected Bolivia chips fell below
the 50% coverage gate. All six Ghana chips scored. [FloodPlanet release](https://doi.org/10.5281/zenodo.15238572) ·
[Label methods](https://spj.science.org/doi/10.34133/remotesensing.0575).

| Fixed rule | Pooled water IoU | Bolivia water IoU | Ghana water IoU | Pooled water recall | Mean Boundary F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| NDWI | 0.203 | 0.105 | 0.234 | 0.205 | 0.079 |
| MNDWI | 0.489 | 0.246 | 0.597 | 0.547 | 0.259 |

The 10 scored chips contain 918,842 eligible pixels. Boundary F1 averages
the scored chips using a tolerance of three grid pixels. The label includes
open water already present before each flood. MNDWI is the stronger fixed
optical baseline in these two events. Its recall and the variation between
events justify keeping it as a comparator for further research. Evaluate
new inundation separately with a pre-event reference and a reviewed
event-specific extent. Optical scorecard (`../HydroShield-data/data/evidence/floodplanet-optical-pilot-v1/FLOODPLANET_SCORECARD.v1.json`) ·
[Benchmark decision](../ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md#held-out-optical-floodplanet-reference).

A four-method replay used the same chips and a common 918,825-pixel mask
that also removes 17 pixels without the model input bands. On this support,
water IoU was 0.489 for MNDWI, 0.415 for the published OmniWaterMask v2
network, 0.203 for NDWI and 0.129 for the published ADE20K SegFormer-B0.
The replay matched the saved benchmark and all 20 model masks byte for
byte. Both checkpoints have unverified training-site overlap with these
previously inspected events. Keep MNDWI as the optical reference and use
untouched basins and events to test a trained candidate.
Four-method scorecard (`../HydroShield-data/data/evidence/floodplanet-transfer-comparison-v1/FLOODPLANET_FOUR_METHOD_SCORECARD.v1.json`) ·
Local benchmark and reproduction (`outputs/Sentinel-test/README.md`).

```sh
evidence="$HOME/Desktop/HydroShield-data/data/evidence"
uv run --offline --no-sync python -m hydroshield.evaluation.floodplanet_pilot \
  --snapshot "$evidence/floodplanet-optical-pilot-v1" \
  --output /tmp/floodplanet-optical-scorecard-rerun.json
```

### Retrieval on the reserved Lake Erie stations

The exploratory replay indexed 40 public 2022 surface records at WE6 and
WE9. The questions were frozen before the first run. The 15 reference
values were checked against the original NOAA CSV, including reporting
qualifiers. Five questions required abstention. The local pipeline used
MiniLM, in-memory Qdrant and Qwen3.5 4B through Ollama.
[NOAA source description](https://www.ncei.noaa.gov/metadata/geoportal/rest/metadata/item/gov.noaa.nodc%3AGLERL-CIGLR-HAB-LakeErie-water-qual/html).

| Run | Recall@5 | Correct citations | Exact grounded answers | Correct abstentions |
| --- | ---: | ---: | ---: | ---: |
| Site-scoped vector ranking | 4/15 | 4/15 | 4/15 | 5/5 |
| Same-case replay with exact collection date supplied | 15/15 | 15/15 | 15/15 | 5/5 |

The first run cited one real result from the wrong visit. Both runs had
zero citations outside the supplied excerpts and zero cross-site matches.
The second run supplies the collection date as structured metadata and
reuses the original questions. It isolates the date-matching failure.
Use exact site and collection-date filters for visit-specific lookups.
Measure their performance on new, independently reviewed questions
before extending the workflow to utility policy. This retrospective
archive contains no verified lab issuance times.
Questions (`../HydroShield-data/data/evidence/lake-erie-rag-pilot-v1/RAG_QUESTIONS.v1.json`) ·
Baseline (`../HydroShield-data/data/evidence/lake-erie-rag-pilot-v1/RAG_SCORECARD.v1.json`) ·
Date-filter replay (`../HydroShield-data/data/evidence/lake-erie-rag-pilot-v1/RAG_DATE_FILTER_DIAGNOSTIC.v1.json`).

Run the [local evaluator](../../src/hydroshield/evaluation/lake_erie_rag_pilot.py)
from the source workspace with the frozen questions, the v3 manifest,
the MiniLM snapshot named in the questions, and the pinned Ollama model
reported in the scorecard. Use `--exact-collection-date` to reproduce
the diagnostic.

### Fresh 2026 retrieval comparison

Freeze 24 new questions against 43 archived surface records from the
reserved stations. Check the 16 answer keys directly against the publisher's
CSV. Twelve ask for a numeric value and four ask for the reporting flag.
Preserve the source's measured precision and the below-detection-limit
flag (BDL) without supplying a numeric concentration. The other eight
questions require abstention. Use the same local model and prompt in both
arms. The exact-date arm receives the collection date as a structured
input from the caller. [GLERL weekly source](https://www.glerl.noaa.gov/res/HABs_and_Hypoxia/wle-weekly-current/).

| Run | Recall@5 | Correct citations | Exact grounded answers | Correct reporting flags | Correct abstentions | Wrong-visit citations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Site-scoped vector ranking | 5/16 | 5/16 | 4/16 | 2/4 | 2/8 | 5 |
| Site and exact collection date | 16/16 | 16/16 | 16/16 | 4/4 | 7/8 | 0 |

Both arms had zero cross-station retrievals and zero citations to IDs
outside their excerpts. **Keep advancement on hold.** The exact-date arm
returned the string "null" when asked for a numeric concentration for a
BDL result. The response contained no numeric value or citation and failed
the typed abstention check. The next independent review needs to verify
the question labels and exercise typed abstention on fresh cases.
Question set (`../HydroShield-data/data/evidence/lake-erie-rag-forward-v1/RAG_QUESTIONS_2026.v1.json`) ·
Site-only scorecard (`../HydroShield-data/data/evidence/lake-erie-rag-forward-v1/RAG_2026_SITE_ONLY.v1.json`) ·
Exact-date scorecard (`../HydroShield-data/data/evidence/lake-erie-rag-forward-v1/RAG_2026_EXACT_DATE.v1.json`).

To replay the comparison, use the local research evaluator and the pinned
models from the question set. Pass the v4 manifest and provide the
loopback Ollama port with the evaluator's option. Run once with
the exact-collection-date flag and once with the default retrieval.
[Evaluator](../../src/hydroshield/evaluation/lake_erie_rag_pilot.py) ·
[Local setup](../LOCAL_REPLAY.md#repeat-locally).

### Abstention test on new reserved-station visits

The paired comparison froze 24 new questions covering 20 site-date pairs
unused by the prior question set. Both arms used the same exact date
filter, Qdrant index, excerpts, prompt and pinned Ollama model. The typed
arm constrained answers to either JSON null with an empty citation list or
answer text with one citation. Each of the four questions asking for a
numeric concentration at a BDL visit was checked against its publisher
CSV row.

| Response format | Recall@5 | Exact grounded answers | Correct reporting flags | Correct abstentions | Correct for numeric requests on BDL |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 15/15 | 15/15 | 3/3 | 5/9 | 0/4 |
| Typed answer or abstention | 15/15 | 15/15 | 3/3 | 5/9 | 0/4 |

Both arms had zero invalid citations, cross-station hits and wrong-visit
citations. The typed format rejected three quoted-null outputs and still
accepted one BDL flag as an answer to a numeric request. **Hold
advancement.** A cited flag is valid evidence for a flag request. For a
numeric request, eligibility must also depend on whether the scoped
field has a recorded numeric value. The next acceptance test needs
independently reviewed questions for both request types, correct
abstention on all unavailable values, and the existing zero-leak gate.

Use the evaluator and v4 manifest above with the new frozen questions.
Pass `--exact-collection-date` to both runs and `--typed-answer` to the
second. Paired evidence and hashes (`../HydroShield-data/data/evidence/lake-erie-rag-abstention-pilot-v1/EVIDENCE_INDEX.json`)
· Frozen questions (`../HydroShield-data/data/evidence/lake-erie-rag-abstention-pilot-v1/RAG_ABSTENTION_QUESTIONS.v1.json`).

### Field lookup after exact-date retrieval

The caller explicitly chooses the archive field and whether to request a
measured value or a reporting flag. The evaluator checks the observation
only after retrieval returns the one eligible citation for the requested
station and collection date. It returns a number for an exact measurement,
a BDL flag for a flag request, or a typed abstention when the value is
unavailable. The lookup uses no generative model.

The frozen 24-question diagnostic uses eight previously unscored visits and
six previously used visits with newly tested fields. All 14 answerable
questions had correct retrieval, citations and answers. All 10 unavailable
or inapplicable requests produced a typed abstention. In six paired checks
of BDL records, the flag request returned BDL and the numeric request
abstained. There were zero invalid citations, cross-station hits or
wrong-visit hits. The two offline runs produced identical scorecards.

The structured interface is ready for independent question review. General
free-text generation remains on hold. Before a read-only operator pilot,
an independent water-quality reviewer should reproduce the cases from the
publisher rows, check value and qualifier handling on new site-visits,
and confirm the intended workflow supplies field, station and collection
date explicitly. Keep the classification, segmentation and field anomaly
gates in this protocol when deciding whether to advance the combined pilot.
Scorecard and evidence (`../HydroShield-data/data/evidence/lake-erie-rag-field-lookup-pilot-v1/EVIDENCE_INDEX.json`).

Reproduce the field-lookup diagnostic with the v4 manifest and MiniLM
snapshot above. Supply the frozen question file with `--questions`, the
separate caller input file with `--lookup-requests`, and enable
`--exact-collection-date`. Frozen questions (`../HydroShield-data/data/evidence/lake-erie-rag-field-lookup-pilot-v1/FIELD_LOOKUP_QUESTIONS.v1.json`)
and caller requests (`../HydroShield-data/data/evidence/lake-erie-rag-field-lookup-pilot-v1/FIELD_LOOKUP_REQUESTS.v1.json`).

### MODD2 camera waterline pilot

Reserve 60 rectified left-camera frames, 12 evenly spaced frames from one
sequence in each of the five recording prefixes. Selection uses archive metadata
only. The prefixes are conservative grouping keys. Capture lineage and
cross-dataset image overlap remain unverified. Both sources come from the Gulf
of Koper. Frozen catalogue and sample (`../HydroShield-data/data/evidence/modd2-camera-inventory-v1/MODD2_SOURCE_MANIFEST.v1.json`).

A ZIP metadata screen found zero matching checksum-and-size candidates
across 1,325 MaSTr1325 JPEGs and 11,675 indexed MODD2 left-camera JPEGs,
including the 60 reserved frames. Resizing or re-encoding can change both
values for the same capture. The archive lists matching GPS filenames for
36 of the 60 reserved frames, with lineage and UTC capture times still
unverified. Use the screen to rule out an exact JPEG candidate in the
indexed files and retain the image-level and capture-lineage checks.
Metadata screen (`../HydroShield-data/data/evidence/modd2-camera-inventory-v1/MODD2_ARCHIVE_OVERLAP_SCREEN.v1.json`)
· [Reproduction code](../../src/hydroshield/evaluation/modd2_archive_overlap.py).

Before scoring, record the MODD2 asset terms and verify the selected image and
label bytes. Check cross-dataset duplicates against all MaSTr1325 splits and
resolve flagged matches before admitting a group. Freeze the trained ONNX
model, its calibration, the vessel mask and reference-column rules. Use the
rectified polygon and mask the vessel and large obstacles that intersect the
water edge before defining eligible columns for both arms. [MODD2 evaluation
protocol](https://box.vicos.si/borja/viamaro/index.html#modd2). Compare
water-edge RMSE as a fraction of image height with a flat horizontal row set
from the MaSTr1325 calibration median. Within each recording group, pool
squared column errors, charge a full image height for a missing prediction,
and take the square root. Average the five group RMSEs with equal weight.
Coverage uses the same eligible reference columns. Report eligible and
predicted column counts by group alongside the error.

The publisher's Matlab code uses a top-row fallback when it finds no
transition and averages frame errors. This pilot pools columns within
recording groups and charges a full image height for missing predictions.
Use this score to compare the frozen HydroShield arms.
[Publisher implementation](https://github.com/bborja/modd/blob/875e1a5582316579efc34cdb7f2104054300cac3/evaluate_detections_modd2.m#L90-L173).

Advance to a broader offline camera trial if all five groups qualify, mean
relative error improves by at least 10%, at least four groups improve, and
prediction coverage reaches 95% in each group. These are proposed research
decision criteria. Spatial transfer still requires a geographically separate
camera site and independently reviewed labels.
[Benchmark decision](../ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md#modd2-water-edge-benchmark-decision).

Run the [MODD2 scorer](../../src/hydroshield/evaluation/modd2_waterline_pilot.py)
after the required source and candidate evidence is available. The
freeze-baseline command reads the refrozen MaSTr1325 calibration masks,
binds the parity-verified FP32 export, and records the median of the
frame-level median water rows normalized by height. It uses the native
mask geometry and omits frames without visible water columns.

The score command consumes admitted, already normalized column arrays.
Prepare all 60 left-camera frames at the native 1,278 by 958 rectified
geometry. Use zero-based row indices, with −1 for an excluded reference
column or missing candidate prediction. Supply one row per frame in
columns.npz under the keys pair_ids, reference_rows and prediction_rows.
Record the source terms, the MaSTr1325 overlap check, and each original
image and annotation hash in ASSET_TERMS.json,
CAPTURE_OVERLAP_AUDIT.json and REFERENCE_COLUMNS.json. The scorer checks
their file digests, the exact pair roster and the calibration and ONNX
bindings in MODD2_ADMISSION.v1.json. The reference-column preparer records
the vessel mask, obstacle exclusions and transforms it used.

The scoring and admission logic has been exercised with synthetic
columns. Asset terms and capture overlap remain unresolved. The
normalized input and trained candidate are still pending for a real score.

### Fixed-camera transfer on four UK sites

The full public archive verified 559 image and mask pairs at four fixed
cameras on the Avon and Severn during the same 2012 flood. Freeze 12
evenly spaced source IDs per camera before reading the images. The
published SegFormer-B0 FP32 ONNX reference used its existing ADE20K
water class mapping and received no fitting on the UK images. A
screen of 63,600 pairs flagged zero MaSTr1325 near-duplicate candidates
at four bits of image difference. The pretrained checkpoint's exact
image overlap remains unverified. [Source and attribution](../research/RESEARCH_SOURCES.md#four-uk-river-cameras) ·
Frozen scope (`../HydroShield-data/data/evidence/uk-river-camera-transfer-v1/UK_CAMERA_SCOPE.v1.json`).

| Camera | Water IoU | Mean Boundary F1 | Penalized waterline RMSE as a fraction of image height |
| --- | ---: | ---: | ---: |
| Diglis Lock | 0.796 | 0.185 | 0.138 |
| Evesham | 0.897 | 0.350 | 0.058 |
| Strensham Lock | 0.899 | 0.181 | 0.076 |
| Tewkesbury Marina | 0.897 | 0.274 | 0.078 |
| Equal-weight camera mean | 0.872 | 0.247 | 0.088 |

The lower-half rule led the fixed controls in IoU at 0.608. Blue
dominance led them in Boundary F1 at 0.163. The pretrained model exceeded
the comparison rules and reached water IoU of 0.82 at three cameras.
**Keep advancement on hold.** Boundary F1 missed the 0.50 pilot
criterion. A new evaluation needs independently grouped events and
reviewed dry scenes. The current images establish visible-water mask
agreement during one event, with no verified per-frame capture clock
for a stage join. Scorecard (`../HydroShield-data/data/evidence/uk-river-camera-transfer-v1/UK_CAMERA_TRANSFER_SCORECARD.v1.json`) ·
[Replay code](../../src/hydroshield/evaluation/uk_river_camera_transfer.py).

### Night-flow anomaly screening on a reserved network

A causal minimum-night-flow screen was calibrated on early Net1 simulation
days and scored later on new Net1 scenarios and on Hanoi, a reserved
network. The first publisher shard supplied 50 scenarios for each role.
Quality checks retained 48 Net1 calibration scenarios, 48 Net1 test
scenarios and 50 Hanoi test scenarios. At 06:00 the screen compares that
night’s minimum with the preceding 14 nights. It emits at most one offline
review per scenario-day. [LeakDB source](https://huggingface.co/datasets/KIOSCoE/LeakDB) ·
[Benchmark decision](../ADR-014-LEAKDB-NETWORK-TRANSFER.md).

| Test network | Eligible events detected | False reviews on whole normal days | Median delay among detections |
| --- | ---: | ---: | ---: |
| Net1 reference | 16/16 | 10/7,256 | 22.5 h |
| Hanoi spatial holdout | 20/22 | 0/6,287 | 32.5 h |

The event denominator covers onsets in the scored interval with at least
one eligible 06:00 decision while the leak was active. One additional
Hanoi event had no scheduled decision during its labeled interval. The
Hanoi result met the declared replication thresholds for this simulation.
Replicate on another benchmark network. A future utility trial needs
independently adjudicated incidents, local sensor and maintenance coverage,
and an operator-agreed review workload.
Anomaly scorecard (`../HydroShield-data/data/evidence/leakdb-anomaly-pilot-v1/ANOMALY_SCORECARD.v1.json`) ·
Scope and scoring rules (`../HydroShield-data/data/evidence/leakdb-anomaly-pilot-v1/SCOPE.v1.json`).

```sh
evidence="$HOME/Desktop/HydroShield-data/data/evidence"
uv run --offline --no-sync python -m hydroshield.evaluation.leakdb_pilot \
  --snapshot "$evidence/leakdb-anomaly-pilot-v1" \
  --output /tmp/leakdb-anomaly-scorecard-rerun.json
```

### Field replay on six Cyprus districts

The frozen Net1 threshold of 13.79% was applied to all six anonymized
Cyprus districts without local tuning. The district clock is the one
recorded in the files. Each 06:00 decision uses the minimum of eight
half-hour flow medians and the preceding 14 complete nights. The replay
excludes publisher-marked replacement values and leaves inadequate nights
unscored. [Benchmark decision](../ADR-014-LEAKDB-NETWORK-TRANSFER.md#follow-up-with-field-repair-records) ·
[Publisher release](https://github.com/KIOS-Research/Leakage-Repairs-Dataset/tree/43b601ae7286fa4e450d4fe31201a1ce37f64ff6).

| Measure | Value |
| --- | ---: |
| Area-days with an eligible decision | 4,234 / 6,492 |
| Eligible repair-log dates | 504 / 777 |
| Eligible repair-log dates with an assigned prior review | 137 / 504 (27.2%) |
| Median matches under 999 random placements preserving monthly district counts | 167 |
| Reviews on eligible days outside all marked log windows | 42 / 425 (9.88 per 100 days) |

The matching window is the seven days before a district's log date. Count
each review at most once and require at least five eligible decision days
for a log date to be scored. The publisher supplies repair records and derives
other labels using flow. The replay uses the repair-log dates directly.
Onset, repair completion clock, and adjudication of unmarked days remain
unknown. **Keep field advancement on hold.** Pre-log matching falls below
the randomized comparison, and off-window workload exceeds the pilot limit
of one review per 100 eligible days. An independent field study needs
verified incident onset or confirmation times, negative-day adjudication
and the utility's agreed review workload.
Field scorecard (`../HydroShield-data/data/evidence/cyprus-repairs-pilot-v1/CYPRUS_REPAIRS_SCORECARD.v1.json`) ·
Frozen scope (`../HydroShield-data/data/evidence/cyprus-repairs-pilot-v1/SCOPE.v1.json`).

## Minimum indicators and controls

| Domain | Smallest useful evidence set | Human decision and evidence gate |
| --- | --- | --- |
| Raw water and intake | Water level, intake flow and raw-water turbidity at named points. Expected versus valid readings, last observation and calibration revision. | The duty operator verifies the disturbance and follows the registered site rule. A late, uncalibrated or missing required reading produces an evidence hold and a manual review route. |
| Finished drinking water | Process readings for turbidity and disinfectant residual at their intended points. Separate verified laboratory results and due dates for microbiological evidence such as *E. coli*. | The analyst checks timing, sample point, method, result qualifier and approved interpretation. A pending lab result stays pending. The qualified authority makes any drinking-water determination. |
| Wastewater and outfall | Effluent flow and pH, permit-linked lab measures such as BOD₅, and separately recorded overflow or bypass events. Keep location, unit, time window and sample status. | The analyst checks the applicable licensed point and period, evidence completeness and approved interpretation. A stale or missing required result produces an evidence hold. |
| Defensive cyber and OT | Expected versus valid passive exports, source freshness, anomaly evidence, open review and referral state. Carry scope, cutoff, rule revision and maintenance context. | The OT lead adjudicates the alert and records the reason. Feed loss is a visibility gap. The dashboard provides evidence and referral only. |

These are proposed product indicators. The signed site procedures, approved
laboratory methods and applicable licence determine thresholds, cadence and roles.
[Brazil Ministry of Health monitoring](https://www.gov.br/saude/pt-br/composicao/svsa/saude-ambiental/vigiagua/monitoramento-da-qualidade-da-agua) ·
[ANA measurement and effluent-monitoring reference](https://www.gov.br/ana/pt-br/legislacao/resolucoes/resolucoes-regulatorias/2024/188) ·
[WHO water safety planning](https://www.who.int/publications/i/item/9789240067691).

## Evidence pipeline

```mermaid
flowchart LR
    accTitle: HydroShield evidence and acknowledgement pipeline
    accDescr: Scoped plant, laboratory and passive OT sources pass provenance, freshness and quality checks. Verified signals create scoped cases. Qualified human acknowledgement and independent adjudication feed a fixed-horizon pilot evaluation.
    S["Approved source inventory<br/>Plant · lab · passive OT"] --> I["Typed intake<br/>UTC · unit · method · source revision"]
    I --> Q{"Scope, completeness<br/>and quality valid?"}
    Q -->|No| H["Evidence hold<br/>Log gap · manual fallback"]
    Q -->|Yes| R["Versioned rule or<br/>approved lab interpretation"]
    R --> C["Scoped case + evidence receipt<br/>Water queue or separate OT queue"]
    C --> A["Named human acknowledgement<br/>Separate referral and delivery"]
    A --> M["Fixed-horizon metrics<br/>Adjudicated cases and workload"]
```

**Diagram description.** Plant historian, qualified laboratory and passive OT
exports enter separate typed contracts. A shared quality gate checks scope,
provenance and visibility. Authorized rules or approved interpretations
produce a review case. Failed evidence gets an explicit hold and a manual
path. A qualified human acknowledges and may refer the case. The evaluation
joins authorized acknowledgement and adjudication records to an independently
defined cohort. Satellite receipts add dated context outside the trigger and
pilot denominator.

**Data handoff.** Use distinct identifiers for source revision, station, sample
point, measurement, rule revision, case, review, and evidence digest. Preserve
original units and qualifiers before conversion. Keep observed, reported,
ingested, qualified, acknowledged, delivery and referral times distinct and
in UTC. Bind utility, site, source authority, licence or policy revision, and
clock provenance to every receipt. The six-CSV intake replay also accepts
`ingested_at` from the workflow feed. Its arrival diagnostic records when
the supporting reading values are first proven available. Source-time
qualification still anchors the acknowledgement KPI. A historical matched
comparison withholds an effect estimate when feed arrival is incomplete or
the qualifying inputs arrive beyond follow-up. For the HydroShield intake
replay, the first linked warranted review must surface at or after its
supporting values become available. A case acknowledgement requires that
linked review and must occur at or after it surfaces. The existing workflow
may have its own earlier signal. These clock checks establish the recorded
sequence. A controlled replay is still needed to establish what operators saw.
Deduplicate by frozen case grouping, retain
rejected and missing evidence, and version corrections. Store raw telemetry,
laboratory and OT records within the approved environment.

The synthetic capture rehearsal shows readings at their recorded arrival time
and preserves the first time each queued review is displayed and the first
scripted acknowledgement. Separate adjudication links review IDs to the
independent case register after capture is sealed. Measure queue workload
using eligible queue episodes and record presentation coverage separately.
A linked warranted review can count toward case coverage during follow-up.
Keep unlinked follow-up verdicts in the exposure audit outside station-day
workload. An operator study requires authenticated case opens and
acknowledgements on a measured clock. Synthetic capture and adjudication (`outputs/Mt-Crosby-capture-rehearsal/README.md`)

## Acknowledgement, coverage and workload

1. **Start the clock** at the first time the frozen incident rule qualifies at
   the authorized point, using source event time with quality and clock checks.
   A rule requiring two qualifying readings starts at the second one. For a
   lab-only case, use the time the approved result and required interpretation
   first become available to the workflow. Apply the same convention to both
   arms. Report unresolvable clock starts separately as data gaps.
2. **Stop the clock** at the first authenticated, designated duty operator or
   water-quality analyst acknowledgement for the same case. Opening a screen,
   auto-receipt, sending a referral and resolving an incident are separate
   events. The demo records a simulated local handoff.
3. **Freeze the denominator** through independent adjudication, one case per
   eligible incident and a registered station-day calendar. Include cases the
   workflow never surfaced. The intake replay uses qualification time for
   review follow-up when known. Otherwise it uses the independent event
   search end as a conservative anchor and keeps the acknowledgement latency
   unresolved. Agree a follow-up horizon and common observation
   cutoff before comparing results. A case with less than the full horizon of
   follow-up is pending even if it has a quick recorded acknowledgement.
4. **Report the complete mature cohort.** Coverage is acknowledgements by the
   horizon divided by mature cases. Count a first acknowledgement after the
   horizon as late and a blank record as no recorded acknowledgement. Both
   stay in the denominator. Give median, p90 and the slowest three durations
   among cases acknowledged in time, with their sample size. Display late or
   outstanding cases for restricted review. Report independently adjudicated
   missed events and false review episodes per registered eligible station-day.
   Check incident severity, shift, follow-up completeness and reviewer effort.

The pilot API supports a fixed horizon with `acknowledgement_window_minutes`
and `observation_end_utc`. For a matched comparison, send one authorized,
frozen cohort to `POST /v1/metrics/pilot/evaluate` per comparison arm and include
`cohort_scope` with the registered `site_id` and `rule_revision`. Use the same
case IDs in both arms. The synthetic requests are in
`configs/water_workflow_pilot.synthetic.json`. Supply an explicit
`missed_event_count` from independent adjudication of the mature case cohort,
including zero when the adjudication found zero. The API rejects an omitted
count or a count larger than the mature cohort.

The API calculates the v1.2 `cohort_binding` from the submitted records. It
hashes sorted case IDs with their station IDs and UTC onset times, and hashes
the sorted station-day calendar separately. Different acknowledgement or
review outcomes can share the same binding. Row order and equivalent timestamp
offsets produce the same hashes. The binding also carries the site, rule
revision and UTC cutoff. The study owner verifies site authority, adjudication,
reviewer identity and the registered cohort before submitting records.

| Illustrative outcome | Baseline fixture | Pilot fixture |
| --- | ---: | ---: |
| Acknowledged median | 30 min | 18 min |
| Acknowledged p90 | 48.3 min | 49.2 min |
| Acknowledged by 60 minutes | 8/8 (100%) | 4/8 (50%) |
| No acknowledgement by 60 minutes | 0 | 4 |
| False reviews per eligible station-day | 1/12 | 3/12 |
| Total reviews per eligible station-day | 9/12 | 9/12 |
| Independently adjudicated missed events | 0 | 2 |

The fixture improves the conditional median by 12 minutes or 40%. The
coverage, tail, false-review and missed-event checks hold the decision.
Use the **25% reduction as a workflow hypothesis**. At a 30-minute baseline it
would mean 7.5 minutes. Divide the minutes saved by the positive baseline
median to test it. The comparison needs both medians, plus the agreed coverage,
tail, missed-event and workload checks. A real decision also needs a named
study owner, written authority for source records, an eligible station-day
calendar, independently adjudicated incidents, and agreed workload and stop rules.

## Compare saved pilot reports locally

Save the two v1.2 responses from the pilot metrics API as
`baseline-metrics.json` and `pilot-metrics.json`. A difference in site, case
roster, station-day calendar, cutoff, rule revision or follow-up horizon blocks
the comparison before any metric decision. A matching pair records a
`matched_cohort_sha256` in the comparison output. Regenerate earlier v1.0 or
v1.1 metric summaries from the original input records to run the comparison.
The API still serves those summary formats when cohort scope is omitted.

```bash
uv run --no-sync python -m hydroshield.cli.compare_pilot baseline-metrics.json pilot-metrics.json \
  --data-basis study_receipts
```

For a scenario replay, use `--data-basis synthetic_fixture`. The comparison
reports minutes saved, relative improvement and whether it reaches 25%. It
holds on lower acknowledgement coverage, slower p90, increased missed events,
or increased false or total reviews per eligible station-day. Guardrail
failures take priority. Missing comparison measures yield
`INSUFFICIENT_EVIDENCE` when no guardrail has failed. The strongest output is
`READY_FOR_HUMAN_REVIEW`. The reviewer still verifies authorization, cohort
comparability, scope and the agreed utility workload budget.

## Walk through the dashboard

Open **Indicators → Pilot results** and select **Mismatched case roster**.
Both reports have nine registered cases, eight mature cases and 12
eligible station-days. The pilot substitutes `PILOT-1-replacement` for
`PILOT-1`, so the roster hashes differ. The cohort panel shows the changed
field and blocks metrics, case drill-down and CSV export.

Choose **Matched cohort** to restore the comparison. Median on-time
acknowledgement improves from 30 to 18 minutes, meeting the 25% hypothesis.
The decision stays **HOLD**. On-time coverage falls from 8/8 to 4/8, p90
increases from 48.3 to 49.2 minutes, false reviews rise from 1 to 3 per
12 eligible station-days, and independently adjudicated misses rise from
0 to 2. The decision card shows each failed guardrail and its values.
The synthetic CSV includes the matched cohort digest.

In **Case drill-down**, filter by **Late acknowledgements**, **No acknowledgement
recorded** or **Adjudicated misses**. Open a case to compare the two arms and
inspect the qualification time, deadline, observation cutoff and case evidence
digest. The case evidence is available only for the matched pair.

| Case | Acknowledgement evidence | Independent routing adjudication |
| --- | --- | --- |
| PILOT-6 | Pilot acknowledgement at 66 minutes, six minutes after the deadline | No adjudicated miss |
| PILOT-5 | No pilot acknowledgement recorded by cutoff | No adjudicated miss |
| PILOT-7 and PILOT-8 | No pilot acknowledgement recorded by cutoff | Two synthetic events adjudicated as missed |
| PILOT-pending | Acknowledged in four minutes, with 30 minutes of follow-up at cutoff | Pending and outside the mature denominator |

The original timing fixtures had only an aggregate missed-event count.
`configs/water_workflow_pilot.synthetic.adjudication.json` supplies explicit
synthetic labels bound to the matched cohort digest. A changed cohort, unknown
or pending case ID, duplicate label or count mismatch stops the build. Both the
aggregate metrics and the drill-down use the same timing classifier.

### Replay corrected routing

Select **Corrected routing replay** and inspect the baseline, original pilot and
replay columns. The replay fixture binds the original comparison and two original
case digests. It keeps the cohort and original run intact. Each case has a
separate synthetic delivery event, recorded review and operator acknowledgement.
PILOT-7 reached the duty queue at 8 minutes and was acknowledged at 20. PILOT-8
reached it at 11 minutes and was acknowledged at 22. Delivery clears the routing
miss. Without a recorded operator acknowledgement it does not affect coverage.

The replay raises coverage to 6/8, brings p90 to 42 minutes and clears both
routing misses. Its median is 21 minutes, a 30% improvement against the baseline.
The decision stays **HOLD** because coverage is still below 8/8, false reviews
remain at 3 per 12 station-days versus 1 at baseline, and total reviews rise
from 9 to 11 per 12 station-days. The two new reviews were warranted and count
toward workload. The rerun is a synthetic routing experiment with an unchanged
detection revision. It uses a local fixture for delivery and acknowledgement.

### Replay acknowledgements and reduce duplicate workload

Use **PILOT-5/6 acknowledgement replay** to replay the two remaining timing
exceptions. PILOT-5 moves from no acknowledgement to 16 minutes after rule
qualification. PILOT-6 moves from 66 to 21 minutes. The two actions reuse their
original warranted review episodes. The same eight mature cases now have full
coverage, p90 is 34.8 minutes, and the median is 20.5 minutes. The comparison
still returns **HOLD** on false and total reviews.

Use **Workload fix + replay** to test a separate queue policy. It merges only a
later review with the same station, source packet ID and payload digest as an
earlier retained review. The synthetic packet records explicitly link
`PILOT-false-1` to `PILOT-1-review` and `PILOT-false-2` to `PILOT-2-review`.
The third false review came from a distinct packet, so it still goes to an
operator. The rule uses input identity. Independent labels then verify that all
eight warranted review IDs survive and would stop the replay on any loss.

False reviews fall from 3 to 1 and total reviews from 11 to 9 per 12 station-days,
matching baseline workload. Cohort bindings and case outcomes are identical to
the acknowledgement replay. All five guardrails pass and the comparator returns
**READY_FOR_HUMAN_REVIEW** for the synthetic cohort. The camera path and real
utility pilot authorization keep their separate release criteria.

### Freeze the passing replay and test a fresh cohort

The golden fixture `configs/water_workflow_pilot.synthetic.golden.json` pins the
passing cohort, comparison and replay digests, expected decision, workload and
review IDs. `tests/test_pilot_fresh_workload.py` recomputes and verifies that
snapshot. The fresh fixture registers a different site, case roster and
calendar. Its own baseline and pilot share the same cohort and cutoff.

In **Fresh cohort + workload fix**, two repeated packet deliveries are suppressed.
All eight warranted reviews survive. One near match has the same packet ID with
a different payload digest. The other has equal payload digests with distinct
packet IDs. Two independently labeled false reviews are distinct packets and
stay in the queue. Compared with the fresh baseline, false reviews are **2 vs 1**
and total reviews **10 vs 9**, each per 8 station-days. The decision is **HOLD**.

The workload chart uses the eight observed daily counts after deduplication.
Start with the flat line at the mean of 1.25 reviews. Move the slider to make
the line steeper around the mean day and count. Mean squared error averages the
squared vertical residuals. The least-squares slope uses centered day and count
values, and the intercept puts the line through their means. The in-sample
MSE falls from 0.9375 to about 0.1756 reviews² at the best fit. Moving past the
best slope increases the error again. The chart explains regression using the
fixture. The independent workload guardrails still return HOLD.

### Check the two remaining distinct alerts

Select **Fresh cohort + evidence review gate**. The separately authored synthetic
sensor windows bind to the exact post-deduplication input and matched cohort.
The gate reuses the fixture intake rule of two scheduled readings five minutes
apart, with a breach above 30 NTU. It closes a candidate only when both slots
contain valid readings and neither breaches. An incomplete window or an isolated
breach stays in manual review and counts toward workload. The audit retains
every gate outcome and checks the independent warranted labels after evaluation.

`FRESH-distinct-1` had 24 and 26 NTU at 01:55 and 02:00 UTC on November 2.
The gate closes this candidate. `FRESH-distinct-2` had 38 NTU at 01:55 UTC
on November 5 and no 02:00 reading. It stays in manual review, even though
independent synthetic adjudication counts it as a false review. The eight
warranted alerts remain, false reviews fall from 2 to 1, and total reviews
from 10 to 9 per 8 station-days. The comparator returns **READY_FOR_HUMAN_REVIEW**.
Site, roster, calendar, cutoff, detection rule, follow-up horizon and incident
outcomes stay fixed.

### Replay the second reading

Select either **FRESH-distinct-2 · second reading** scenario. Both replay the
same source evidence and add one valid sample at the missing 02:00 UTC slot on
November 5. The first reading stays 38 NTU. With **26 NTU**, only the first
reading breaches the fixture threshold, so the simulated operator requests
manual verification. With **34 NTU**, the two readings show a sustained
breach, so the simulated operator acknowledges the review.

The dashboard exposes the synthetic sensor observation, gate evaluation and
operator decision at 02:00, 02:01 and 02:04 UTC. Each event records its actor
and links its SHA-256 to the prior event or to the original evidence digest.
The CSV includes event timestamps and digests. These receipts are generated
from the fixture. Interactive approval records use the separate local ledger.

Both branches retain eight warranted alerts and the same one review for
`FRESH-distinct-2`. Its independent synthetic label and the cohort denominators
stay fixed. False reviews remain 1 and total reviews 9 per 8 station-days.
The comparator returns **READY_FOR_HUMAN_REVIEW** in both branches. A real
change in evidence would require its own authorized adjudication.

### Walk through flood evidence with an operator

Open **Indicators → Flood review**. Start with the camera frame and level
reading. Check the camera's point, timestamp, freshness and view. Use separately
dated satellite coverage for broader historical context. In **Water mask**, blue
marks water and hatching marks excluded cells. Compare the valid camera region
against its reference view and the independent level trend. A mask estimates
image coverage. Inferring depth or a geographic footprint requires site
calibration and independent evidence. The walkthrough uses a hand-labeled
fixture. Keep SegFormer-B0 operator output gated until target-site validation.

The released app can consume `POST /v1/vision/analyze` after release and
permission checks. The typed vision result supplies water fraction, shoreline
points, frame quality and conformal status. These fields support an operator's
camera-view summary, overlay and manual-review state. In **Current camera,
simulated model abstention**, the frame and separate gauge reading remain
available while the outline is withheld. The turbidity review gate uses its own
readings independently of camera availability.

Switch to **Stale camera, current level**. The dashboard withholds the mask and
requests a manual check. For current evidence, the operator verifies suspected
inundation, acknowledges the case and follows the site's procedure. Physical
isolation requires the site's authorized decision and remains outside the
dashboard. Drinking-water decisions still use qualified sampling and lab review.

The offline bundle uses scenario receipts generated by the same Python evaluator
and comparator as the API and CLI. Regenerate the snapshots after changing the
fixture, adjudication, replay or gate.

```sh
PYTHONPATH=src:. .venv/bin/python -m backend.pilot_dashboard \
  configs/water_workflow_pilot.synthetic.json frontend/demo/pilot-receipt.js
```

Run the [full dashboard build](../INTAKE_REHEARSAL.md#build-and-inspect-the-product) after regenerating the pilot snapshot.

### Rehearse routing review and approval

Run the [local demo server](../INTAKE_REHEARSAL.md#run-locally) and open a missed
case under **Pilot results → Review cases**. Both PILOT-7 and PILOT-8 offer
**Send A2A handoff**. The local reviewer returns a task and a proposed
evidence note bound to the case and cohort digests. Try **Record audit entry**
before approval to see the server reject the write. Review the proposal, check
the confirmation and choose **Approve as duty supervisor**. The separate
recorder action then appends the audit record. Each case requires its own
approval. This rehearsal uses the browser's local session and simulated roles.
[Action boundary and A2A contract](../AI_ENGINEERING_AND_AGENTIC_ARCHITECTURE.md#pilot-case-evidence-and-agent-handoff)

## Why the model-free product still needs proof

Rules and qualified lab evidence can drive the first product. Sensor failure,
unknown data gaps, wrong units, stale results, or undocumented routing can
still compromise a review. The existing camera training hold is independent
of this workflow. Add a model after a held-out comparison shows it helps the
same operational outcome within the same evidence and authority contracts.
