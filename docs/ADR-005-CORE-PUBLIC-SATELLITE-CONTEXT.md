# ADR-005: Core public satellite context with a non-contamination boundary

Status: accepted, 2026-11-27  
Supersedes: the satellite-deferred statements in ADR-003 and the current phase
documents; the security, RAG, edge and human-authority decisions in ADR-003
remain accepted.

## Decision

HydroShield will treat public satellite observations as a core **context** stream
for the thesis and MVP ablation. The minimal portfolio is GPM IMERG precipitation,
Sentinel-1 GRD radar water context, Sentinel-2 Level-2A optical water context,
and STAC-compatible provenance. Satellite data do not become a contamination
label, a primary incident trigger, or a replacement for utility sensors,
laboratory methods or operator judgement.

The testable question is whether showing traceable rainfall and surface-water
context improves evidence completeness or operator routing beyond the same
read-only workflow without that context, while the two product outcomes remain
acknowledgement delay and false reviews per eligible station-day. Satellite
metrics are secondary explanatory and ablation variables.

The controlled run processes real Sentinel-1 RTC and Sentinel-2 L2A windows
for `itajai_blumenau_research_aoi_v1`. It also retrieves 48 numeric GPM
IMERG Final Run V07 values for the 2023-09-09 UTC window from NASA's public
image service. Each raster slice matches its CMR half-hour. The configured AOI
falls inside one native 0.1° cell, so the run reports one cell's 1.675 mm
accumulation and retains the original resolution. Independent scene/alignment
review, threshold calibration, event labels and empirical decision value are
still pending.
[NASA Final Run image service](https://gis.earthdata.nasa.gov/portal/rest/services/GESDISC/GPM_3IMERGHH/ImageServer).

A separate October 2023 replay pins an officially registered local flood
stage, verifies 48 IMERG samples for the matching civil day, and checks the
nearby image candidates and their pixel quality. The current October evidence
lacks a co-temporal usable image and independent event extent. Keep this case
available for historical rainfall and stage context. [October alignment report](DATA_MODEL_SERVICE_READINESS.md#blumenau-october-event-alignment)

## Mathematical contract

For precipitation rate \(r_t\) in millimetres per hour and step duration
\(\Delta t_t\), accumulation is

\[
P_{a:b}=\sum_{t=a}^{b} r_t\Delta t_t.
\]

Coverage is reported from the expected time grid; missing or invalid intervals
are not silently treated as zero rain. A robust anomaly uses the baseline median
and MAD only when the scale is identified:

\[
z_P=\frac{P-\widetilde P}{1.4826\,MAD(P_{base})}.
\]

For Sentinel-2 reflectance, the implemented indices are

\[
NDWI=\frac{Green-NIR}{Green+NIR},\qquad
MNDWI=\frac{Green-SWIR}{Green+SWIR}.
\]

With quality mask \(q_i\) and a development-frozen threshold \(\tau\), the
valid-pixel and water fractions are

\[
Q_{valid}=\frac{\sum_i I(q_i=1\land x_i\ finite)}{N},\qquad
f_w=\frac{\sum_i I(q_i=1\land x_i>\tau)}
          {\sum_i I(q_i=1\land x_i\ finite)}.
\]

Change is \(\Delta f_w=f_w(t)-\operatorname{median}(f_w^{base})\). For aligned
optical and radar estimates, \(D_{S1,S2}=|f_{S1}-f_{S2}|\) is a diagnostic;
HydroShield does not adopt a universal disagreement threshold. Undefined scale,
insufficient valid coverage, or unresolved cross-sensor disagreement routes the
record to review.

## Data-engineering contract

Every observation must retain provider, collection, item, asset, acquisition
time, processing level and revision, AOI, CRS, resolution, quality-mask revision,
terms, source-reference hash, dependency group and split. Spatially or
temporally dependent observations stay on one split side. Bands and masks are
aligned to a declared grid; resampling choices are recorded. Raw source assets
remain immutable and derived arrays receive revision-bound manifests.

The 8 GB Mac may run catalogue checks, small-area preprocessing, deterministic
summaries and reports. It will not perform global tiling or load satellite
backbones into the edge API. Only compact, provenance-linked context summaries
enter a case. Remote or accelerated compute is optional after a bounded local
sample and rights review; Kaggle is not required to establish the contract.

## Current storage and learning boundary

The verified satellite run is stored under
`~/Desktop/HydroShield-data/satellite/itajai_blumenau_research_aoi_v1/`. The package includes the
bounded Sentinel clips, derived optical indices, the CMR metadata and the
original numeric IMERG sample responses. The executive walkthrough verifies
the sample artifact against the source manifest before giving the rainfall
layer credit. The older metadata-only receipt remains available as a historical
run.

Train the camera model with the reviewed MaSTr1325 image–mask manifest. Use the
GPM and Sentinel layers for public context and subsequent satellite evaluation.

## Held-out satellite reference

Use GEOID-Flood v1.1 for a bounded, offline radar comparison. The publisher
ships co-registered pre/post Sentinel-1 RTC in linear sigma-zero, 10 m grid
spacing, and manually checked CEMS-derived labels for background, permanent
water and flooded water. The comparison measures pixel agreement and reports
variation by flood activation. HydroShield's public case workflow instead
measures evidence coverage and the quality of a human research decision.
The global tiles supply neither local labels for Blumenau nor evidence of
contamination, warning value or operator outcomes. The Sentinel-2 layer in
this benchmark predates the floods and cannot serve as post-event optical
input. [Dataset card and CC BY 4.0 attribution](https://huggingface.co/datasets/links-ads/geoid-flood)

Freeze the catalogue and member digests at GEOID-Flood revision
`5952ee373f64fdb2a8f45705d78e78d44a62afcd`. From the publisher's held-out
catalogue retain test tiles marked valid with at most 20% invalid pixels.
Represent every activation that has at least four eligible tiles. Choose
four tiles per activation by ascending SHA-256 of their canonical tile ID,
with the ID as a tie-breaker. Select using catalogue fields before reading
raster labels. Keep the complete selected cohort and report the excluded
activations and the common scored pixel denominator.

Compare no-water, a fixed −20 dB VH rule and a 256-bin tilewise Otsu VH rule
for total surface water. Compare no-flood, fixed post-event water, and dry-to-wet
transitions from fixed and Otsu thresholds for flooded water. Fit Otsu on the
common positive finite radar footprint only. Score every method on that
footprint intersected with the publisher's mapped validity and label coverage.
Use the GeoTIFF native grid without resampling. Keep precision, recall and
IoU separate for the two targets. Report the time between the acquisitions,
as pre/post threshold transitions can capture seasonal changes. These are
untuned reference rules for comparison. Deployment, local calibration and
end-user evaluation require separate evidence. [Published SAR comparison methods](https://nhess.copernicus.org/articles/26/2387/2026/)

### Held-out optical FloodPlanet reference

Use FloodPlanet for a separate, frozen optical transfer comparison.
Its hand labels come from PlanetScope and were reviewed by the dataset
authors. The target is open surface water observed during a flood, including
pre-existing water. The comparison units are matched Sentinel-2 and label
chips grouped by event. Freeze the two locations and the chip order before
reading rasters. Carry the two optical thresholds from the shoreline study
with no fitting. Align the reference by area, score both rules on a common
footprint, and report coverage, water IoU and boundary accuracy by event.
The resulting optical score establishes a reference for future models.
Newly inundated water requires an event-only reference.
[FloodPlanet release](https://doi.org/10.5281/zenodo.15238572) ·
[Pilot results](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#optical-surface-water-in-two-held-out-flood-events).

## Evidence and stop rules

The satellite branch stops on missing provenance, unresolvable CRS/alignment,
insufficient valid coverage, leakage across spatial-temporal groups, unfrozen
thresholds, unavailable event ground truth or an operator study that finds no
decision value. It also stops if a satellite value is presented as contamination
evidence.

## Consequences

- The mission gains a measurable climate-hazard context layer without widening
  HydroShield's diagnostic authority.
- Public data allow honest engineering progress before utility data access, but
  cannot establish utility performance or field effect.
- The MVP requires a satellite-on versus satellite-hidden ablation before any
  contribution claim.
- ADR-003 remains controlling for security, RAG, availability and OT boundaries;
  only its satellite deferral is superseded.

## Sources

- NASA GES DISC catalogue, GPM IMERG V07 product records:
  https://cmr.earthdata.nasa.gov/search/site/collections/directory/GES_DISC/gov.nasa.eosdis
- Copernicus Data Space, Sentinel-1 GRD:
  https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html
- Copernicus Data Space, Sentinel-2 Level-2A surface reflectance:
  https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html
- OGC STAC 1.1: https://www.ogc.org/standards/stac/
- McFeeters (1996), NDWI: https://doi.org/10.1080/01431169608948714
- Xu (2006), MNDWI: https://doi.org/10.1080/01431160600589179
