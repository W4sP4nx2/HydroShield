# Data pipeline evidence gates

Status date: 2026-11-27. This page converts the five recurring thesis-defence
questions into executable receipts. Passing a local code gate is not target-site
validation.

## Current receipt status

| Evidence path | Current receipt | Honest decision |
| --- | --- | --- |
| Public water proxy | Hashed source, cleaning/audit tables, exploratory metrics | EDA and pipeline learning only |
| Public satellite | Bounded real Sentinel-1 RTC and Sentinel-2 L2A clips for `itajai_blumenau_research_aoi_v1`; 48 GPM CMR granules pinned | Sentinel pipeline execution proved; GPM accumulation, thresholds and product value remain unproved |
| Target utility | Fail-closed preflight receipt only | Blocked until owner authorization, native files and dictionaries arrive |
| Matplotlib figures | Seven per-figure JSON receipts plus a provenance manifest | Each figure has sources, columns, counts, state, units, missingness, grouping, code hash, evidence class and claim ceiling |
| RAG | Exact basin, jurisdiction, active policy ID and effective-date filtering before vector search; release-snapshot match required for ingestion | Remains disabled until an approved corpus and retrieval evaluation exist |

Real satellite and utility receipts are kept outside Git under the controlled
HydroShield data root. Repository configuration and tests contain no utility
records or temporary signed asset URLs.

## Five critical thesis-defence questions

1. **Who supplied each dataset, under what licence or written authority, and may
   HydroShield use it for this exact purpose and compute location?** Public
   catalogue lineage is pinned; target-utility use remains blocked until its
   owner signs the bounded authorization.
2. **What happened between the raw file and every analytical table?** The
   receipt must show hashes, row/pixel counts before and after exclusions,
   missingness, duplicates, units, methods, range checks, transformations,
   quarantine decisions and the responsible revision. Structural cleaning does
   not establish semantic validity.
3. **What exactly does each scatterplot or Matplotlib figure establish?** Every
   figure receipt names sources and columns, denominators, data state, units,
   missing-value treatment, grouping, code hash, random seed or `null`, evidence
   class, supported interpretation and prohibited interpretation.
4. **Which mathematical equations actually ran on real inputs, and which
   decision did each output change?** The trace must connect equation, function,
   test, real input, frozen rule and measured output. The real Sentinel trace is
   present; GPM accumulation remains `null` rather than invented.
5. **How are satellite, utility and RAG contexts aligned without manufacturing
   evidence?** Basin/jurisdiction, station or AOI, UTC window, revision, units,
   quality and policy effective dates must agree. RAG prefilters exact scope and
   date before similarity search and remains disabled without an approved corpus
   and retrieval evaluation.

## Gate 1: preprocessing and cleaning

The utility intake command requires a signed authorization and source inventory.
It hashes each file, preserves row counts, reports missing and duplicate rows,
validates declared UTC timestamps and numeric ranges, and stops on unapproved or
out-of-root sources. It does not silently impute or convert a structural pass
into a semantic-validity claim.

```bash
python -m hydroshield.pipelines.audit_utility_intake \
  --authorization /CONTROLLED/authorization.json \
  --inventory /CONTROLLED/inventory.json \
  --controlled-data-root /CONTROLLED/raw \
  --output /CONTROLLED/receipts/utility_intake.json
```

The current target-utility preflight is `BLOCKED_NO_AUTHORIZATION_OR_TARGET_FILES`.
That is the correct receipt until a data owner approves a bounded package.

## Gate 2: visualization provenance

[`figure_provenance_manifest.json`](research/evidence/figure_provenance_manifest.json)
is generated with the figures. The Water Potability scatterplot uses 3,276 input
rows, 2,785 pairwise-complete pH/hardness rows and 3,114 pairwise-complete
turbidity/trihalomethane rows. Source units are absent, so the axes say “source
units” rather than inventing physical units. The plot proves overlap and exposes
changing denominators; it does not prove causality, contamination, transfer or
operator benefit.

Regenerate figures and receipts together:

```bash
MPLBACKEND=Agg MPLCONFIGDIR=/tmp/hydroshield-mpl \
  python docs/research/build_analysis_figures.py
```

## Gate 3: equation-to-decision trace

The controlled satellite receipt records the complete trace:

\[
\text{equation}\rightarrow\text{function}\rightarrow\text{test}
\rightarrow\text{real item/assets}\rightarrow\text{bounded rule}
\rightarrow\text{measured output}.
\]

The first real run processed 283,810 analysis-grid pixels. Sentinel-2 quality
screening retained 283,305 pixels. NDWI and MNDWI were executed on real L2A
reflectance, while Sentinel-1 VV/VH RTC arrays were clipped and aligned to the
same grid. The 0.0 index thresholds are explicitly exploratory and uncalibrated;
their fractions are not flood, contamination or potability measurements.

GPM has 48 real half-hourly CMR granule records for the frozen day, but no pixel
accumulation was computed because the protected asset path requires an
authorized Earthdata retrieval. The receipt stores `null`, not a synthetic
rainfall value.

Reproduce the public run locally:

```bash
uv sync --extra geo
python -m hydroshield.pipelines.prepare_satellite_context \
  --config configs/satellite_research_aoi.yaml \
  --controlled-root /CONTROLLED/HydroShield/satellite
```

## Gate 4: context alignment

Every case must agree on basin, jurisdiction, station, explicit UTC time window,
source revision and quality status. Satellite context additionally carries AOI,
grid, CRS, resolution and item/asset lineage. Mismatched or stale evidence is
rejected or routed to human review; it is never averaged into a clean case.

## Gate 5: RAG authority and evaluation

SOP ingestion now requires revision, effective dates, source URI and approver,
and the content, actions and scope must match the active signed release snapshot.
Retrieval prefilters by basin, jurisdiction, active policy ID and effective time
before vector similarity search. Citation and allowed-action gates still apply
after retrieval.

This closes the local alignment contract, not the empirical RAG gap. Enabling
RAG still requires an approved SOP corpus, corpus/index digests, stale and
revoked documents, injection/poisoning negatives, clean rebuild evidence and a
comparison with deterministic templates.

## Next data-driven sequence

1. Obtain an Earthdata-authorized GPM subset and add the accumulation/coverage
   result to the existing satellite receipt.
2. Review the Sentinel clip, alignment, cloud mask and threshold choice against
   an independent event reference; freeze development thresholds without using
   the test event.
3. Send the bounded utility request. On receipt, run the structural intake before
   any cleaning, joining, notebook analysis or upload.
4. Have the data owner approve units, methods, clocks, station/event keys and
   outcome definitions; then create accepted and quarantined canonical tables.
5. Build a deterministic replay and frozen denominator tables before training.
6. Run satellite-context hidden versus shown on the same cases and reviewers.
7. Only after these gates, decide whether model training or an approved RAG
   corpus adds measurable value.
