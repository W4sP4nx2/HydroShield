# HydroShield thesis data flow and stakeholder plan

Status: internal defense and execution guide, 2026-11-27  
Decision boundary: public proxy work may test the pipeline, but only authorized
target-utility evidence may support model release or product-impact claims.

## The defensible answer today

If asked, “Where did the data come from, and did you ask the owner?”, the honest
answer is:

> The calculations and scatterplots currently use a public Kaggle Water
> Potability proxy identified as `adityakadiwal/water-potability`, version 3,
> with 3,276 rows. The project records its CC0-1.0 license, local SHA-256 and
> structural audit. It is not target-utility data and lacks station, timestamp,
> unit, method and label-adjudication fields. We have not yet obtained target
> data or authorization from a utility owner. Therefore its plots and model
> scores are exploratory pipeline evidence only, not evidence that HydroShield
> works for a utility.

The repository contains a draft
[`data request and pilot protocol`](DATA_REQUEST_AND_PILOT_PROTOCOL.md), plus
English and Portuguese outreach drafts. A draft request is not stakeholder
contact, consent or authorization.

## Figure 1. Stakeholder-to-thesis data flow

**Short alternative:** Public proxy data can pass provenance, cleaning, EDA and
CPU-baseline steps, but it stops at an exploratory result. The product path
begins only after a utility owner approves a bounded request and supplies native
exports and dictionaries. Qualified target data can then support grouped
evaluation, optional model refinement, a signed release, operator review and
the two thesis outcomes.

```mermaid
flowchart TB
    accTitle: HydroShield stakeholder-to-thesis data flow
    accDescr: The current public-data branch records dataset URI, version, license and checksum, preserves raw data, profiles and canonicalizes the Water Potability table, creates missingness and pairwise-complete scatterplots, and evaluates row-stratified CPU baselines. It terminates at exploratory proxy evidence and cannot enter release. The target-product branch begins with stakeholder discovery and written data-owner authorization. Native utility exports and dictionaries are preserved with hashes, validated by source-specific contracts, quarantined when invalid, grouped by station, device and event, and split before EDA. A transparent baseline precedes any model refinement. Grouped evaluation, calibration and an 8 GB Mac benchmark feed a signed release bundle. The local service routes exact-scope evidence to an operator. Frozen acknowledgement and review records produce the thesis outcomes. Pilot findings can start a new revision only through human review.

    QUESTION["Thesis question + user decision"] --> DISCOVERY["Stakeholder discovery<br/>operator, sponsor, data owner"]
    DISCOVERY --> AUTH{"Written owner authorization<br/>+ data dictionary?"}
    AUTH -->|No| HOLD["HOLD: no target training<br/>no product claim"]

    subgraph PUBLIC["Current public proxy branch"]
        P1["Kaggle URI/version/license<br/>+ local checksum"] --> P2["Immutable raw copy<br/>+ structural audit"]
        P2 --> P3["Canonical names/numeric types<br/>missingness preserved"]
        P3 --> P4["EDA: summaries, missingness<br/>pairwise-complete scatterplots"]
        P4 --> P5["Five-fold row-stratified<br/>CPU baselines"]
        P5 --> P6["EXPLORATORY ONLY<br/>methods learned; release blocked"]
    end

    P6 -. "informs questions, not product evidence" .-> DISCOVERY

    subgraph TARGET["Authorized target-product branch"]
        AUTH -->|Yes| T1["Native utility exports<br/>+ dictionaries + ownership"]
        T1 --> T2["Hash, preserve, inventory<br/>retain raw units and clocks"]
        T2 --> T3["Source contracts<br/>accepted + quarantine tables"]
        T3 --> T4["Freeze station/device/event groups<br/>then train/calibration/test splits"]
        T4 --> T5["Target EDA + label review<br/>operator-approved outcomes"]
        T5 --> T6["Transparent baseline"]
        T6 --> T7{"Error evidence justifies<br/>model refinement?"}
        T7 -->|No| T8["Freeze baseline candidate"]
        T7 -->|Yes| T9["Bounded tuning on development groups<br/>then calibration"]
        T8 --> T10["Untouched grouped evaluation<br/>slice errors + Mac benchmark"]
        T9 --> T10
        T10 --> T11["Signed release bundle"]
        T11 --> T12["Fail-closed local service<br/>exact-scope evidence"]
        T12 --> T13["Qualified operator<br/>acknowledgement + disposition"]
        T13 --> T14["Frozen pilot tables:<br/>time, coverage, burden, misses"]
        T14 --> T15["Thesis conclusion:<br/>faster review within workload budget?"]
    end

    T14 -. "human-approved new revision only" .-> T1
```

### Long description

**Starting question and authority.** The study begins with the operator decision
HydroShield is meant to improve, not with a downloaded dataset or model. The
researcher must identify the utility sponsor, operator lead and accountable data
owner. Without a signed scope and data dictionary, target ingestion and training
remain on hold.

**Current public branch.** The repository records public dataset identifiers,
declared licenses and local checksums. For the Water Potability proxy, the raw
CSV is preserved, structurally audited and transformed into a deterministic
canonical derivative. Missingness is retained. EDA includes summary tables,
missingness bars and two pairwise-complete scatterplots. Three CPU baselines use
five row-stratified folds. Because the dataset has no site, time, units, method,
group identity or target adjudication, the branch ends at exploratory evidence.
It may improve questions and code, but it cannot produce a release candidate.

**Target branch.** After authorization, native utility exports and dictionaries
are hashed and preserved. Source-specific contracts separate accepted and
quarantined records. Station, device, sequence and event groups are frozen
before train, calibration and test assignment. Target EDA and label review then
establish what can be measured. A transparent rule or statistical baseline is
required before model refinement. Refinement is allowed only when documented
errors show that extra complexity is useful. The untouched grouped evaluation,
calibration and named 8 GB Mac benchmark precede human promotion into one signed
release bundle.

**Product and thesis outcome.** The release enables a fail-closed local service
that validates exact scope and routes evidence to a qualified operator. Frozen
acknowledgement, disposition, eligible-station-day and missed-event records
produce the thesis measures. Pilot records do not retrain a model automatically;
a human-approved new data/protocol revision starts the next cycle.

## Current data provenance ledger

| Source | What is actually present | Owner/terms status | Current use | Release decision |
| --- | --- | --- | --- | --- |
| Kaggle Water Potability | 3,276 rows, nine numeric predictors, binary `Potability`; SHA-256 `904004b…b2bf` | Catalog records Kaggle version 3 and CC0-1.0. No utility owner is involved. A machine-generated KaggleHub download receipt is not retained. | Canonical table, EDA and CPU baseline only | Blocked: no site, time, units, methods, label adjudication or defensible group split |
| Kaggle Water and Air Quality | 3,963 city-index rows and 9,450 WHO particulate rows | Catalog records version 2 and CC0-1.0 | Structural audit/context only | Excluded from drinking-water model |
| Kaggle OT-ICS CyberSecReason | 504 train and 56 test question-answer rows | Catalog records version 1 and CC0-1.0 | Separate security research only | Excluded from water and operator-formatter models |
| Brisbane monitoring | 30,894 timestamped rows in a local file | Provenance, source revision, units/quality meaning and permitted use are not yet approved | Structural audit only | Do not model until provenance and station grouping are resolved |
| Clear Lake local ZIP | Unverified 195-file archive; SHA-256 recorded | Not yet mapped to a pinned official NASA release | Archive inventory only | Do not train |
| NASA Clear Lake and Great Lakes | Official catalog identifiers are recorded; official data are not yet pinned into the active model table | Public-catalog terms still require a retained acquisition/revision receipt | Candidate environmental representation/shift work | Not a potability label; no current model input |
| NASA coastal ancillary | Catalog entry only | License and modeling value unresolved | None | Excluded pending review |
| BATADAL | Local industrial-control telemetry files | Separate provenance and purpose | Defensive telemetry track only | Never merge into water-quality target |
| MaSTr1325/FloodNet vision sources | Catalog entries only; source revisions are unresolved and files are not attached to the current run | MaSTr attribution required; FloodNet terms require review | Proposed optional vision warm-start/stress test | No current vision training claim |
| Target utility evidence | No authorized package exists | No stakeholder authorization in the repository | None | Critical blocker |

The machine-readable source decisions are in
[`configs/water_quality_datasets.yaml`](../configs/water_quality_datasets.yaml),
and the current structural audit is
`data/reports/water_quality/dataset_audit.json`. Local raw files and generated
reports are working evidence, not automatically committed thesis artifacts.

## What “cleaning and preprocessing” currently means

The tabular preparation path is implemented in
[`water_quality.py`](../src/hydroshield/water_quality.py) and
[`prepare_water_quality_mvp.py`](../src/hydroshield/pipelines/prepare_water_quality_mvp.py).

| Step | Implemented behavior | What is deliberately not done |
| --- | --- | --- |
| Raw preservation | Read the raw CSV, calculate SHA-256, and write derivatives to separate processed/report paths | No overwrite of the raw file |
| Schema check | Require the nine expected predictors and `Potability` | No silent acceptance of renamed or absent columns |
| Canonicalization | Rename source columns to stable snake-case measurement names | No claim that absent source units are known |
| Type handling | Convert predictors with `pandas.to_numeric(errors="coerce")` | No text-to-number guessing beyond coercion |
| Missingness | Preserve `NaN` in the canonical table and report missing counts/percentages | No global mean/median fill in the stored derivative |
| Target validation | Require `Potability` to contain only `0` and `1`; rename it `potable_proxy` | No relabeling or regulatory interpretation |
| Identity/lineage | Create deterministic sample IDs and record source dataset/revision | No invented station, timestamp, method or geography |
| Exploratory split | Assign deterministic five-fold row-stratified folds with seed 42 | No claim of site/event independence |
| Model-time missing values | Fit median imputation inside each cross-validation training fold; standardize only inside the logistic-regression pipeline | No pre-split imputation leakage |
| Outputs | Write canonical table, missingness, feature summary, dataset decisions, metrics, readiness and a checksum manifest | No release bundle or target-readiness claim |

No outlier is deleted, no missing observation is made to look observed, and no
source is row-joined merely because its title contains “water.” A target pipeline
must add unit/method validation, clock alignment, calibration status,
station/event grouping, duplicate/similarity checks and label adjudication.

## How the scatterplots and Matplotlib figures were made

The figures are reproducibly generated by
[`build_analysis_figures.py`](research/build_analysis_figures.py).

### Scatterplot receipt

`build_proxy_scatter()`:

1. reads `data/processed/water_quality/potability_model_table.csv`;
2. colors rows by `potable_proxy` (`0` and `1`);
3. plots pH against hardness using the 2,785 rows where both values exist;
4. plots turbidity against trihalomethanes using the 3,114 complete pairs;
5. uses `matplotlib.axes.Axes.scatter`, marker size 10, alpha 0.36 and no marker
   border; and
6. saves a 220-DPI PNG to
   `docs/research/figures/water_quality_proxy_scatter.png`.

The plot does not impute missing values. It drops rows only for the two variables
needed by each panel. The axes say “source units” because the CSV does not supply
defensible units. Color overlap is exploratory, not a classification or causal
claim.

`build_audit_dashboard()` reads the frozen missingness and baseline-metric CSVs,
draws a horizontal missingness bar chart and compares average precision, ROC AUC
and balanced accuracy across the three exploratory baselines. Run both with:

```bash
source .venv/bin/activate
python docs/research/build_analysis_figures.py
```

## Calculations and current model status

The current proxy table contains 1,278 positive labels and 1,998 negative labels
(39.01% positive). It has 1,434 missing cells: pH 491, sulfate 781 and
trihalomethanes 162.

Three CPU baselines are evaluated with out-of-fold probabilities:

| Model | Average precision | ROC AUC | Balanced accuracy | Sensitivity | Specificity | Interpretation |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Histogram gradient boosting | 0.5831 | 0.6629 | 0.6074 | 0.3435 | 0.8714 | Best exploratory proxy result, but misses many positive proxy rows |
| Logistic regression | 0.4076 | 0.4993 | 0.5024 | 0.4898 | 0.5150 | Approximately chance discrimination on this proxy |
| Prevalence dummy | 0.3897 | 0.4992 | 0.5000 | 0.0000 | 1.0000 | Sanity baseline only |

These values come from
`data/reports/water_quality/baseline_metrics.csv`. They are five-fold
row-stratified estimates, not facility-transfer, clinical, regulatory or product
performance.

### Is model refinement happening?

Not for the target product. The code compares exploratory baselines and contains
optional vision-training building blocks, but there is no authorized target
dataset, frozen target holdout, trained approved ONNX model, target calibration
or model-refinement result.

Refinement may begin only after the owner-approved data and grouping contract
exist. The controlled sequence is:

1. freeze the operator decision, error cost and workload budget;
2. fit a transparent baseline on development groups;
3. inspect false-negative, false-positive and missing-data slices with operators;
4. document the error that a more complex model is expected to reduce;
5. tune only on development groups and calibrate on a separate group split;
6. run the untouched grouped test once for the release decision;
7. measure latency, peak RSS, swap and failure behavior on the named 8 GB Mac;
8. promote only through the signed release bundle.

Adding more epochs, features, models or public datasets before those gates is
not refinement; it is uncontrolled experimentation.

## Stakeholders not yet engaged

No repository artifact proves that the following people have been interviewed
or have approved the study:

| Stakeholder | Decision needed before data/model work | Required evidence |
| --- | --- | --- |
| Utility sponsor/product owner | Which operator decision and climate-resilience outcome matter? | Signed problem statement and bounded pilot scope |
| Data owner/steward | Which sources may be used, by whom, where and for how long? | Authorization, inventory, retention/deletion and export terms |
| Duty operators | What counts as actionable, false review, acknowledgement and unsafe confusion? | Interview notes, workload budget, escalation and stop rules |
| Laboratory/quality lead | Which results, methods, qualifiers and interpretations are authoritative? | Data dictionary and label/adjudication protocol |
| OT/security and privacy | What read-only boundary, identities, logging and compute locations are allowed? | Security/privacy review and approved access design |
| Records/legal/procurement | What must be retained, deleted, attributed or contractually restricted? | Records and license decision |
| Independent evaluator/release owner | What evidence permits one revision to enter shadow use? | Frozen evaluation protocol and signed promotion record |

## Task breakdown and current status

| Phase | Concrete task | Output | Current status |
| ---: | --- | --- | --- |
| 0 | Define one user decision and two thesis outcomes | Approved problem statement | Drafted internally; stakeholder validation missing |
| 1 | Conduct sponsor, operator and data-owner discovery | Interview record, owner map, risks and constraints | Not started / no evidence in repository |
| 2 | Send bounded schema-first request | Signed scope, dictionaries and tiny native samples | Draft request exists; not sent or approved |
| 3 | Audit public proxies | Source decisions, checksums, missingness, scatterplots and CPU baselines | Implemented; exploratory only |
| 4 | Preserve and qualify target data | Immutable inventory, accepted/quarantine tables and equation receipt | Blocked by phases 1–2 |
| 5 | Freeze groups, labels and outcomes | Station/device/event split and adjudication protocol | Blocked |
| 6 | Fit baseline and decide whether refinement is justified | Baseline scorecard and error review | Proxy baseline only; target work blocked |
| 7 | Evaluate, calibrate and benchmark | Grouped holdout, parity, calibration and Mac receipt | Utilities exist; target evidence missing |
| 8 | Promote one revision | Signed release bundle | Fixture validation only |
| 9 | Run read-only shadow pilot | Operator outcomes and eligible station-days | Not started |
| 10 | Defend the thesis | Reproducible source-to-claim ledger and limitations | Architecture exists; stakeholder and field evidence missing |

## Immediate next steps

1. Name the intended utility, sponsor, accountable data owner and operator lead.
2. Run a discovery interview before requesting rows: confirm the decision,
   current workflow, false-review cost, acknowledgement meaning and stop rules.
3. Send the schema-first request in
   [`DATA_REQUEST_AND_PILOT_PROTOCOL.md`](DATA_REQUEST_AND_PILOT_PROTOCOL.md).
4. Ask first for dictionaries and a tiny native sample in the approved local
   environment; do not request a full export or upload anything to Kaggle/Colab.
5. Run contract, clock, units, missingness and grouping audits only.
6. Review the audit with the owner and operators; freeze labels, groups,
   denominators and the workload budget.
7. Only then approve a bounded target export and fit the transparent baseline.

Until steps 1–6 are evidenced, the thesis can defend the pipeline design and
public-proxy methods, but it cannot defend product effectiveness, model
refinement, deployment readiness or stakeholder value.
