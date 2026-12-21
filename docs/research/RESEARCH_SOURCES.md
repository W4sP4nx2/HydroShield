# HydroShield research-source and evidence register

Updated 21 December 2026 for public water, satellite and flood research. Any future utility study requires separate authorization.

## Regional flood replay

The [regional protocol](../ADR-026-REGIONAL-FLOOD-REPLAY.md) compares historical river signals with selected reports. Use [the archive loader](../../scripts/regional_archive.py) for full monthly request URLs, observed bulletins, expected station metadata and SHA-256 digests. Inputs checked 21 December 2026. Keep raw files local and release only the scoped results. No model training or rainfall substitution.

- **Blumenau.** The [municipal flood register](https://defesacivil.blumenau.sc.gov.br/p/enchentes) identifies the October 2023 peaks. Its 9 October peak belongs to the episode that crossed 8 m on 7 October. Use [7 October readings](https://ocp.news/seguranca/nivel-do-rio-itajai-acu-sobe-34-centimetros-em-uma-hora-e-chega-aos-6-metros-em-blumenau), the [15:00 observation in a local bulletin archive](https://angelinawittmann.blogspot.com/2023/10/informacoes-e-acompanhando-meteorologia.html) and the [12 October morning observation](https://portalmenina.com.br/nivel-do-rio-itajai-acu-volta-a-subir-em-blumenau-e-cidade-pode-ter-nova-enchente/) for inputs. Use the [7 October](https://www.cruzeirodovale.com.br/geral/rio-passa-dos-8-metros-e-blumenau-confirma-enchente/) and [12 October](https://www.jornaldepomerode.com.br/rio-itajai-acu-atinge-8m-em-blumenau-e-cidade-entra-em-estado-de-enchente/) reported 8 m flood conditions as targets. Use [the late 11 September 2026 observation](https://oblumenauense.com.br/?p=395922) and [the next morning's municipal finding](https://www.nsctotal.com.br/cotidiano/nivel-do-rio-em-blumenau-chega-perto-da-cota-de-alerta-maximo-mas-cidade-deve-escapar-de-enchente) as a single negative example. Reading times can precede publication. No continuous historical AlertaBlu series is claimed.
- **Chiang Mai.** [P.1 for September](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_graph?station_type=tele_waterlevel&station_id=3226&start_date=2024-09-01&end_date=2024-09-30) and [October 2024](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_graph?station_type=tele_waterlevel&station_id=3226&start_date=2024-10-01&end_date=2024-10-31) provide hourly observations. [ThaiWater's annual review](https://web-v4.thaiwater.net/uploads/contents/current/YearlyReport2024/flood_event.html) confirms the flood context. [Naewna](https://www.naewna.com/local/831284) describes overflow around 21:00 on 24 September. [Chiang Mai News](https://www.chiangmainews.co.th/news/chiangmai/3458481/) describes flooding with a 20:00 gauge update on 3 October. That update is an observation reference. Onset time remains uncertain.
- **Bangkok.** [CPY015, November 2021](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_graph?station_type=tele_waterlevel&station_id=4&start_date=2021-11-01&end_date=2021-11-30) and [October 2022](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_graph?station_type=tele_waterlevel&station_id=4&start_date=2022-10-01&end_date=2022-10-31) are matched with Rama III Road impacts reported by [PPTV](https://www.pptvhd36.com/news/%E0%B8%AA%E0%B8%B1%E0%B8%87%E0%B8%84%E0%B8%A1/160059) and [Matichon](https://www.matichon.co.th/local/news_3615852). The station bridge and flood sites differ. The October and November 2025 observations support gauge checks. The [walkway report](https://www.bangkokbiznews.com/news/news-update/1204396) lacks a specific site and onset. The [Bangkok Noi district account](https://webportal.bangkok.go.th/bangkoknoi/page/main/4797/%E0%B8%84%E0%B8%B9%E0%B9%88%E0%B8%A1%E0%B8%B7%E0%B8%AD%E0%B8%9C%E0%B8%B9%E0%B9%89%E0%B9%83%E0%B8%8A%E0%B9%89%E0%B8%87%E0%B8%B2%E0%B8%99%E0%B8%A3%E0%B8%B0%E0%B8%9A%E0%B8%9A%E0%B8%AB%E0%B8%A5%E0%B8%B1%E0%B8%87%E0%B8%9A%E0%B9%89%E0%B8%B2%E0%B8%99_Bangkok-PORTAL.pdf/50/info/506141) supplies a day without onset. Both stay outside timing and impact-negative counts.
- **Rain.** Date-filtered queries for the ThaiWater hourly graph at the two rain station IDs returned observations for 20–21 December 2026. Exclude the responses. The historical daily totals, forecasts and modeled rainfall cannot reconstruct the hourly inputs.

## Supervised optical study and local retrieval

[ADR-019](../ADR-019-SEGFORMER-OPTICAL-TRAINING.md) covers the [Sen1Floods11](https://github.com/cloudtostreet/Sen1Floods11) image and hand-mask study. The archived public [NVIDIA SegFormer-B0 model](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/489d5cd81a0b59fab9b7ea758d3548ebe99677da) initialized the RGB fit. The local research report in `outputs/Training/README.md` records the event holdout and failed spectral comparison. The separate MaSTr1325 camera review remains pending. Keep the original archives, derived masks and checkpoint outside the software release.

[HydroLAKES](https://www.hydrosheds.org/products/hydrolakes) outlines are a geographic sampling reference. We intersected their archived edges with [Dynamic World training footprints](https://doi.pangaea.de/10.1594/PANGAEA.933475?format=html). A water tag in the training metadata is insufficient to confirm the target shoreline. The original image and mask pixels still need verification. [Cornell’s pond inventory study](https://xiangtaoxu.eeb.cornell.edu/news/2024-12-22-pond-mapping-paper-published.html) motivates separate object-size and temporal tests.

The [USGS camera catalogue](https://api.waterdata.usgs.gov/docs/nims/), approved gauge observations and Sentinel-2 scene classes support a retrospective same-station retrieval exercise only. The Old River replay uses a demonstration procedure and keeps the source time and FNU unit. The signed LangChain lookup and the municipal intake queue use separate synthetic records. The saved dashboard walkthrough is read-only. See `outputs/Pipeline-walkthrough.md` for the run links.

See the [satellite evaluation](../SATELLITE_EVALUATION.md) for local scores and the [citation guide](../../cites/README.md) for upstream sources.

The [OpenRouter terminal skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/create-agent-tui) informed the [review terminal](../../frontend/terminal/README.md). It supplies an interface pattern. Synthetic advice has no measured utility outcome.

## Published water network and local handoff

The Sentinel-2 model and benchmark notes (`outputs/Sentinel-test/SOURCES.md`) distinguish the OmniWaterMask v2 network from the combined v1 method and document which labels are available. The measured comparison (`outputs/Sentinel-test/README.md`) uses the joint valid area and preserves two coverage exclusions. The signed fixture (`outputs/Local-review/README.md`) uses Blumenau as separate context, a synthetic camera and synthetic NTU inputs. Its procedure is test material. The receipt captures a proposed review only.

## Additional approved Hackberry records and the shared limit

[ADR-018](../ADR-018-SHARED-REVIEW-CAP.md) limits the new turbidity check to the [USGS approved continuous archive](https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous?f=html) for January–September 2026 UTC. Preserve three count queries, nine quarterly responses and their source hashes in `HydroShield-data/data/raw/hackberry-2026-q1-q3`. Use 63680 for Hackberry Bay turbidity, 00065 for Bayou Perot height and 00060 for Davis Pond signed flow, all with statistic 00011. No approved Bayou Perot levels were returned. The results (`outputs/Station-replay/shared/README.md`) show why no later level and flow comparison was possible. Exclude provisional values and keep the historical publication clock unresolved.

## Hackberry Bay upstream observations

The historical input study (`outputs/Station-replay/upstream/methods.md`) extends the existing sensor-crossing analysis. Keep the original [external replay](../ADR-016-EXTERNAL-RISE-REPLAY.md) unchanged. Use 2024 data at Hackberry Bay only for local score corrections and calibration. The inspected 2025 replay supports exploratory comparisons. [Bayou Perot](https://waterdata.usgs.gov/monitoring-location/USGS-07380330/) and [Mud Lake](https://waterdata.usgs.gov/monitoring-location/USGS-073802511/) supply separate gage heights. [Davis Pond](https://waterdata.usgs.gov/monitoring-location/USGS-295501090190400/) supplies regulated signed flow. The [2025 operations plan](https://coastal.la.gov/wp-content/uploads/2025/01/Davis-Pond-Operations-Plan-2025-FINAL.pdf) identifies a salinity link. [Iowa State IEM](https://mesonet.agron.iastate.edu/request/download.phtml?network=LA_ASOS) supplies regional airport precipitation at KGAO and KNBG. Preserve original observations, clocks and hashes under `HydroShield-data/data/raw/hackberry-upstream-v1`. These are basin and weather proxies. They support no claim about first arrival, downstream transport, verified incidents or operator response.

## Hackberry Bay external station and current observations

[USGS 073802512](https://waterdata.usgs.gov/monitoring-location/USGS-073802512/) provides the second 2025 historical FNU series. [ADR-016](../ADR-016-EXTERNAL-RISE-REPLAY.md) records selection before viewing values. Preserve the publisher counts, timestamp inventory, station metadata, original quarters and hashes in `HydroShield-data/data/raw/usgs-073802512-2025`. The [USGS latest observation service](https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous?f=html) can return provisional readings with publication delays. Keep them outside training and evaluation. Dated check (`outputs/Station-replay/HydroShield-Hackberry-check.json`)

The [Queensland hydrology archive guide, page 7](https://water-monitoring.information.qld.gov.au/state_hydrology_archive/WRM_WM_Hydrology_Archive_Data_Information_Sheet.pdf#page=7) specifies AEST for WMIP. Apply UTC+10 to Savages Crossing (`outputs/HydroShield-Savages-clock.json`). This clock does not resolve the two open-data buoy listings or identify an intake. Keep river height, turbidity and operator outcomes separate.

## Empire Waterway turbidity archive

[USGS Water Data for the Nation, station 07380260](https://waterdata.usgs.gov/monitoring-location/USGS-07380260/) supplies approved FNU observations for parameter 63680, statistic 00011. Preserve annual inventories and quarter files in `HydroShield-data/data/raw/usgs-07380260-YYYY`. The [continuous values service](https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous?f=html) distinguishes observation time and transmission availability. The 2023 series changes clock phase after a gap. The 2025 approved observations end on 30 April and both final quarters have no approved rows. The model reuses 2024 development data already examined in the Queensland comparison. This experiment estimates within-station historical sensor crossings only. [Decision and frozen evaluation plan](../ADR-015-USGS-RISE-STUDY.md) · Annual counts and caveats (`outputs/HydroShield-rise-study.md`)

## Compact evidence path for our thesis

- We retain the [Water Potability source](https://www.kaggle.com/datasets/adityakadiwal/water-potability)
  only as a historical exploratory pipeline exercise. It is excluded from the
  current executive dashboard. Its pinned file, hash and gaps are
  recorded in [`water_quality_datasets.yaml`](../../configs/water_quality_datasets.yaml);
  the readiness report and baseline metrics under
  `~/Desktop/HydroShield-data/data/reports/water_quality/` record the evaluation.
  Set `HYDROSHIELD_EVIDENCE_ROOT` to the external workspace root when it is stored
  somewhere else. Source-page details were not independently
  readable during this review; the local audit supports the stated file gaps.
- We use [EPA surveillance and response](https://www.epa.gov/waterresilience/water-quality-surveillance-and-response)
  and [online monitoring guidance](https://www.epa.gov/waterresilience/online-water-quality-monitoring-resources)
  for method context, not evidence that our system works or Brazilian operating authority.
- We require permissioned target-utility records, independently defined
  station-days and human outcomes before testing workflow benefit. See our
  [data request and pilot protocol](../DATA_REQUEST_AND_PILOT_PROTOCOL.md).
- We use Cai (2025), [*The Role of Technology in Combating Climate Change*](https://doi.org/10.54254/2754-1169/2025.LH24180),
  only as a published secondary literature-review source for the narrative that
  technology can support adaptation but remains constrained by policy, cost,
  equity and adoption. Its cases and conclusions are not HydroShield evidence.

This register prevents a citation, public dataset, institutional webpage, or
software demonstration from being mistaken for field validation. Each item has
two independent labels:

1. **Source authority:** official government; public university; peer-reviewed;
   practitioner; secondary; or excluded.
2. **Evidence use:** climate context; method; institutional example; public
   dataset; design rationale; target validation; or exclusion rationale.

Only official government, public-university, and peer-reviewed sources support
core factual claims. Practitioner sources can explain terminology but cannot
establish safety, regulation, performance, or product-market evidence.

Agent, RAG and MCP architecture sources are separated into the
[agentic AI and MCP register](AGENTIC_AI_AND_MCP_SOURCES.md). They support
definitions, design risks and evaluation methods only; they do not validate an
agent, a customer outcome or a climate benefit.

## Sources for innovation and customer discovery

| Source | Authority and use | HydroShield application |
| --- | --- | --- |
| [UNEP Global Waste Management Outlook 2024](https://wedocs.unep.org/server/api/core/bitstreams/daa56f4d-2479-4e10-88c6-4d65da463299/content#page=13) | UN report, municipal solid-waste context | Table 3 informs a future municipal partnership question about prevention and evidence ownership. Field impact, wastewater compliance and water-quality evidence use separate sources. |
| [Ellen MacArthur Foundation Business Model Canvas](https://content.ellenmacarthurfoundation.org/m/785928ba1d18ca17/original/Business-model-canvas-worksheet.pdf#page=2) | Practitioner design worksheet | Prompts demand, value, partnership and cost hypotheses. Interview evidence is needed to establish buyer demand. |
| [MIT D-Lab Lean Research Field Guide](https://d-lab.mit.edu/sites/default/files/inline-files/Lean%20Research%20Field%20Guide%20w%20links%20July%2022%202019%20pages.pdf#page=9) | Public-university research method | Guides a small, consent-aware workflow study with clear trade-offs, participant correction and the smallest defensible evidence request. |

The [journey and team discussion](../strategy/HYDROSHIELD_JOURNEY.md) applies these sources to the current phase.

## Verified climate-adaptation AI methodology set

The frozen, machine-readable register is
[`cites/climate_adaptation_ai.yaml`](../../cites/climate_adaptation_ai.yaml),
with the readable method map and BibTeX in the
[`cites` index](../../cites/README.md). Metadata for all ten records was checked
against the linked arXiv abstract pages on 2026-12-01. These preprints support
methodology and design boundaries only; none is HydroShield performance,
customer, utility-site or climate-impact evidence.

| Source | Evidence use | HydroShield transfer | Claim boundary |
| --- | --- | --- | --- |
| Costa et al. (2026), [*Artificial Intelligence for Climate Adaptation: Reinforcement Learning for Climate Change-Resilient Transport*](https://arxiv.org/abs/2603.06278) | **Primary climate-adaptation method anchor** | Scenario-based, staged adaptation decisions under climate uncertainty | No transport model, RL controller or climate-benefit result is transferred |
| Prabu et al. (2026), [*HydroSphere*](https://arxiv.org/abs/2610.08819) | Governance and autonomy boundary | Hard safety bounds, tiered governance and human oversight; reported excessive dosing under unconstrained reward is a negative design case | Wastewater PPO dosing and self-healing control are outside the read-only MVP |
| Khaled et al. (2026), [explainable uncertainty quantification](https://arxiv.org/abs/2601.18897) | Uncertainty and explainability method | Explain ambiguity at feature, rule and instance levels; HydroShield implements source flags, slices and conformal abstention | IT2-ANFIS architecture and results are not transferred |
| Akinade et al. (2026), [AI data centers and water use](https://arxiv.org/abs/2606.21760); Li et al. (2025), [*Making AI Less Thirsty*](https://arxiv.org/abs/2304.03271) | Responsible-compute context | Record training environment, duration and resource use; prefer a bounded small model | No HydroShield water-footprint or avoided-water estimate |
| Li and Yang (2025), [groundwater management](https://arxiv.org/abs/2506.22461); Bøhn et al. (2025), [wastewater modelling](https://arxiv.org/abs/2412.14030) | Temporal generalisation and data-shift method | Chronological/site-grouped holdouts, seasonal coverage, shift reporting and simple-baseline comparison | No target-site or drinking-water validation |
| Colwell and Abolghasemi (2024), [digital twins](https://arxiv.org/abs/2404.14635); Mohammadi et al. (2024), [LSTM simulators for DRL](https://arxiv.org/abs/2403.15091) | Future decision-optimisation context and simulator-error boundary | Separate forecasts from decisions; treat compounding simulator error as a gate | HydroShield is not a digital twin and has no validated simulator for control-policy training |
| Beneyto-Rodriguez et al. (2025), [XAI operation modes](https://arxiv.org/abs/2506.05958) | Interpretable operating-regime context | Human-readable slice and regime summaries | Descriptive clusters cannot establish contamination truth or operating authority |

## Public tabular rehearsal sources

| Source | Authority | Evidence use | HydroShield use and boundary |
| --- | --- | --- | --- |
| [Brisbane River Colmslie monitoring buoy](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy) | Queensland Government catalogue and locally hash-bound official extract | Existing tabular observation and formatter rehearsal | The formatter source receipt reconciled 223 records and selected 18 training and 12 held-out examples. The time split uses different days at one buoy. Queensland also lists the same file under Pumicestone. Site identity remains unresolved. [Colmslie listing](https://www.data.qld.gov.au/dataset/brisbane-river-colmslie-site-water-quality-monitoring-buoy/resource/0ec4dacc-8e78-4c2a-aa70-d7865ec098e2) · [Pumicestone listing](https://www.data.qld.gov.au/dataset/wq-monitoring-pumicestone-passage/resource/37376629-2eb0-40bf-9509-069edcfb866c) |
| [Brisbane City Council recreational enterococci](https://data.brisbane.qld.gov.au/explore/dataset/waterway-health-recreational-enterococci-monitoring-results/) | Council monitoring programme, CC BY 4.0, exact local JSON export pinned | Historical lab-result coverage and qualifier rehearsal | Each row carries a Council site identifier, sample date and original count or status in CFU/100 mL. Use the [offline audit](../DATA_MODEL_SERVICE_READINESS.md#recreational-laboratory-evidence-rehearsal) for missingness and sample-date provenance. Utility-site labels and paired sensor evidence require separate records. |
| Sela et al. (2023), [*Dataset of Multiple Water Quality Parameters Measured in a Drinking Water Distribution System*](https://data.mendeley.com/datasets/wwy39n8p7z/1), V1, DOI `10.17632/wwy39n8p7z.1` | University of Texas research data, CC BY 4.0, verified against the publisher's file SHA-256 | Public distribution-system telemetry and maintenance-log rehearsal | The five CSV series and two workbooks support [historical source-clock coverage checks](../PUBLIC_BENCHMARK_REHEARSAL.md#mendeley-archive-and-maintenance-log-replay). The audit preserves FNU and NTU and verifies cadence, duplicate timestamps, blank results and both prior windows. A utility join needs a confirmed clock, target deployment registry and qualified outcomes. |
| Laos et al. (2026), [Cyprus Leakage Repairs Dataset](https://github.com/KIOS-Research/Leakage-Repairs-Dataset/tree/43b601ae7286fa4e450d4fe31201a1ce37f64ff6) | Public CC BY 4.0 release with source files verified against the pinned Git blobs | Retrospective field replay of the frozen LeakDB threshold against district-day repair records | Six districts and 2,577 log rows. The [field scorecard](../thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#field-replay-on-six-cyprus-districts) uses recorded network or hidden leak repair dates, separate from flow-derived period labels. Onset and true negative days remain unverified. |
| [ANA Open Data Portal](https://dadosabertos.ana.gov.br/) | Official Brazilian government data catalogue | Candidate surface-water quality and hydrological station rehearsal | The portal confirms relevant monitoring categories, but no exact station-level export, revision, terms, dictionary or checksum has yet been selected. The catalogue URL alone is not an executable dataset. Any future ANA result requires a pinned export and remains surface-water monitoring evidence, not drinking-water potability or operator-benefit evidence. |
| [ThaiWater river stations](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_load) and [rain stations](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/rain_24h) | Public ThaiWater feeds checked 21 December 2026 | Local operator review for Chiang Mai P.1 and Bangkok CPY015 | Keep separate observation times and height datums. The lower bank is a reference only. Use the explicit hourly rain field. Do not infer an official warning, a regional model score or redistribution rights. |
| [Itajaí Civil Defense river gauge](https://monitoramento.defesacivil.itajai.sc.gov.br/api/v1/rios/20001) and [rain gauge](https://monitoramento.defesacivil.itajai.sc.gov.br/api/v1/chuvas/20002) | Public AlertaBlu readings checked 21 December 2026 | Local stage, attention level and hourly rain in Blumenau | [Santa Catarina Civil Defense](https://www.defesacivil.sc.gov.br/wp-content/uploads/2024/10/Operacao-de-Barragens.pdf#page=11) identifies the bridge location. Treat the pin as approximate. Leave gaps open and retain local evidence only. See [regional cases](../RIVER_MONITOR.md#live-river-cases). |
| [Blumenau municipal river monitoring](https://servicos.blumenau.sc.gov.br/monitoramento-hidrico/) | Municipal Secretariat of Environment and Sustainability, exact public API snapshot pinned locally | Historical point observations and satellite scope check | The [October 2026 campaign audit](../DATA_MODEL_SERVICE_READINESS.md#blumenau-river-campaign-and-satellite-coverage) preserves native and derived coordinate systems and counts spatial and time overlap separately. It records a single campaign. Reuse permission requires confirmation before publishing derived records. |

The typed source and claim contract is
[`public_benchmark_rehearsal.yaml`](../../configs/public_benchmark_rehearsal.yaml),
and the accessible execution boundary is documented in
[`PUBLIC_BENCHMARK_REHEARSAL.md`](../PUBLIC_BENCHMARK_REHEARSAL.md).

### LeakDB simulated hydraulic anomaly transfer

[KIOS LeakDB](https://huggingface.co/datasets/KIOSCoE/LeakDB), DOI
[10.57967/hf/11171](https://doi.org/10.57967/hf/11171), supplies synthetic
pressure-driven flows and simulator leak labels for Net1 and Hanoi. The
pinned Parquet release supports one cross-network night-flow test under
EUPL-1.2. Its simulator labels support hydraulic screening research.
[Evidence-use decision](../ADR-014-LEAKDB-NETWORK-TRANSFER.md).

### BATADAL simulated defensive telemetry

The [publisher's BATADAL development page](https://www.batadal.net/data.html)
documents hourly observations from a simulated water distribution network.
The two CSV downloads match the controlled copies by SHA-256. CSV 03 is a
normal-only development record. CSV 04 carries approximate, incomplete
positive labels. Its unknown rows are unsuitable for estimating precision
or labelling negatives. Use these files only for an offline defensive
comparison at the simulated-network level. See the
[separate benchmark protocol](../ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md#offline-defensive-telemetry-benchmark)
and [aggregate replay](../DATA_MODEL_SERVICE_READINESS.md#defensive-telemetry-replay).
Credit the [primary competition paper](https://doi.org/10.1061/%28ASCE%29WR.1943-5452.0000969)
when using the data.

## Machine-learning lifecycle and engineering method

| Source | Authority | HydroShield use and boundary |
| --- | --- | --- |
| Zinkevich, [*Rules of Machine Learning*](https://developers.google.com/machine-learning/guides/rules-of-ml) | Google engineering guidance | Simple first pipeline, infrastructure tests, train/serve consistency, freshness and silent-failure monitoring. It does not define water-domain thresholds. |
| Sculley et al., [*Machine Learning: The High-Interest Credit Card of Technical Debt*](https://research.google.com/pubs/archive/43146.pdf) | Peer-reviewed workshop paper | Supports explicit data/config dependencies, narrow boundaries and lineage. It does not establish HydroShield performance. |
| Varshney, [*Trustworthy Machine Learning, Chapter 2*](https://www.trustworthymachinelearning.com/trustworthymachinelearning-02.pdf) | Research monograph | End-to-end problem, data, modeling, evaluation, deployment and monitoring frame with governance from the beginning. |
| [MLflow lifecycle guide](https://mlflow.org/articles/ml-lifecycle-management-explained-for-engineers/) and [registry documentation](https://www.mlflow.org/docs/latest/registry/) | Practitioner/project documentation | Lifecycle, lineage, registry, shadow/canary/champion terminology and rollback design. MLflow is not yet a HydroShield dependency. |
| [Machine Learning Complete Handbook](https://engr-rabbi.github.io/ml-handbook/) | Supplementary handbook | Learning map for preprocessing, supervised/unsupervised methods, evaluation and tuning; not thesis validation. |

The project-specific operationalization and fail-closed table are in
[ML lifecycle and error handling](../ML_LIFECYCLE_AND_ERROR_HANDLING.md).

## Brazil and Santa Catarina research context

| Source | Authority | Evidence use | HydroShield use and boundary |
| --- | --- | --- | --- |
| [LAPOÁ/UFSC LALP facility](https://lapoa.ufsc.br/instalacoes/lalp/) | Public university | Institutional example | Documents a UFSC support unit at CASAN's Lagoa do Peri treatment plant, with water-quality analysis and pilot systems. It establishes local relevance only; LAPOÁ is a prospective research/validation collaborator and no partnership is claimed. |
| [LAUTEC/UFSC projects](https://lautec.ufsc.br/projetos/) | Public university | Institutional example and climate context | Relevant to urban drainage, stormwater, flooding and climate adaptation. It informs optional flood context and municipal resilience, not the drinking-water incident detector or first MVP customer workflow. |
| [LABTRAT/UDESC](https://www.udesc.br/cav/labtrat) | Public university | Institutional example | Relevant to water/waste treatment, specific substances, rural systems, rainwater, sludge and work with government/municipal organizations. It is a prospective methods/validation contact, not evidence that HydroShield works. |
| [Fundaj rainwater-to-potable-water award page](https://www.gov.br/fundaj/pt-br/destaques/observa-fundaj-itens/observa-fundaj/tecnologias-de-convivencias-com-as-secas/brasileira-recebe-premio-da-onu-por-invencao-que-transforma-agua-da-chuva-em-potavel) | Official government page | Institutional/design example | Useful only as an example of drought-adaptation innovation. The page currently presents an automated-access challenge, so its details require manual verification before quotation. It is not a dataset, treatment authorization or validation source. |
| Water Resilience Tracker, [Síntese do Relatório Nacional Brasil](https://static1.squarespace.com/static/685c9977ddd8f91ecc2313da/t/68dad68966632312640650b8/1759172233361/Brazil%2BReport%2B-%2BSynthesis%2Btranslated.pdf), January 2025 | Multi-stakeholder synthesis | Climate-water governance context | Its review of ten national documents supports the need for scientific data, continuous monitoring, early warning and integrated, region-specific resilience planning while noting fragmented capacity. It is not target data, product validation, legal authority, or a cybersecurity standard. The originally supplied English-version URL returned 404 during the 2026-11-27 audit; this accessible Portuguese synthesis is the reviewed successor. Numerical claims must be traced to their original cited source before reuse. |
| [W3C complex-image tutorial](https://www.w3.org/WAI/tutorials/images/complex/) | Standards/authoritative guidance | Communication method | Governs diagram alternatives: concise short alternative, nearby structured long description, relationships and conclusion in text. It does not support water-domain claims. |

## Sustainable Development Goals: thesis relevance

- [UN SDG 6](https://sdgs.un.org/goals/goal6), targets 6.1, 6.3 and 6.5: official
  goal context for drinking-water access, water quality and integrated water-resource management.
- [UN SDG 13](https://sdgs.un.org/goals/goal13), target 13.1: official goal
  context for resilience and adaptive capacity to climate-related hazards.

We use these targets to explain relevance, not to claim that HydroShield treats
water, delivers SDG indicators, or has already achieved an adaptation outcome.
Target-utility evidence and an impact design are needed before making such claims.

## Climate-finance and philanthropy context

We use these sources to explain the financing environment for validation and
adaptation. They do not establish HydroShield customer demand, revenue,
investment readiness, partnership or impact. We do not compare numbers with
different years, geographies or finance definitions as if they shared one
denominator.

| Source | Authority | Evidence use | HydroShield use and boundary |
| --- | --- | --- | --- |
| Climate Policy Initiative, [*Global Landscape of Climate Finance 2026: Executive Summary*](https://glcf.climatepolicyinitiative.org/executive-summary) | Specialist research organization with disclosed finance-tracking method | Global climate-finance context | Reports that tracked global climate finance exceeded USD 2 trillion in 2024. This is a global 2024 total, not a HydroShield market size, available grant pool or denominator for the 2023 international-flow figure below. |
| Climate Policy Initiative, [*Global Landscape of Climate Finance 2025*](https://www.climatepolicyinitiative.org/wp-content/uploads/2000/06/compressed_Global-Landscape-of-Climate-Finance-2025.pdf) | Specialist research organization with disclosed finance-tracking method | Emerging-market finance context | Reports USD 196 billion in international climate-finance flows to emerging markets and developing economies in 2023, with about 78% from public sources. The geography, international-flow boundary and year must remain attached; this is not HydroShield funding or evidence that debt or blended finance is appropriate for us. |
| Fundo Vale, [Financial Instrument for Climate Justice launch](https://www.fundovale.org/en/noticia/climate-ventures-and-sitawi-financas-do-bem-launch-financial-instrument-for-climate-justice/) and the [UNFCCC action-plan entry](https://climateaction.unfccc.int/assets/documents/27_.pdf) | Implementing/supporting institution announcement and official climate-action record | Brazil example | Document a community revolving fund announced during COP30 in Belém, directing concessional capital and technical assistance toward community enterprises, including traditional, Indigenous and Quilombola groups. This is an external example, not HydroShield's financing model, partner network or eligibility evidence. |
| OECD, [*Philanthropy, Blended Finance and Catalytic Capital for Development*](https://www.oecd.org/content/dam/oecd/en/publications/reports/2026/11/philanthropy-blended-finance-and-catalytic-capital-for-development_588b6ec4/29307c52-en.pdf) | Intergovernmental policy research | Philanthropy-method context | Supports starting from the development problem, using practical mission-aligned entry points and treating pooled or blended vehicles as governed instruments. We use this only to frame patient support for later validation, technical assistance or participation; it does not prescribe an instrument for HydroShield. |

The slide-supplied claims about North American impact-VC share, sub-one-percent
Latin American share, African climate-tech funding mix, Global South adaptation
VC, APAC agrifood rebound and two-thirds of grants for policy or regulation are
excluded until a primary or method-transparent source supports the exact value,
period, geography and denominator.

## Researcher-supplied reference papers: structure only

Both papers describe the **Lecture Companion** education project in Myanmar,
not a water utility. We inspected the linked PDFs on 2026-11-27 and use them as
examples of organization, not as validation or sources of numerical results
for HydroShield. Their cited scientific sources must be checked independently
before use in our thesis.

- [Literature, Data, and Technology Review](https://github.com/W4sP4nx2/FTL_Myanmar_Gr3/blob/main/FTL_MMR_LiteratureReview_DataAndTechnologyReview_Group3.pdf), 13 pages; Git blob `59c7e57bb7d98bb106ac00525ee580d92ae4d1b5`, SHA-256 `d7eaf160f6c2bc2876636df10d78ff2ea7dd117addbfce5a45e70dc1ada0fac1`: organizes a problem and SDG context, thematic literature synthesis, data description and technology comparison (pp. 1–7, 11–13). We adapt that organization to water-specific primary sources, our actual data and explicit limitations.
- [Model Refinement and Test Submission](https://github.com/W4sP4nx2/FTL_Myanmar_Gr3/blob/main/FTL_MMR_Model%20Refinement_Template_Group3.pdf), 9 pages; Git blob `c79ea3c4a456cd5c12061c3a07f19a1312e6b1f2`, SHA-256 `2a3fadb185aa69e44b5c9a63eaf88e50b103650f4daca54e87f4f3fc0cc02d3c`: separates component evaluation, tuning, cross-validation, class-level results and test submission (pp. 1–6). We adapt the structure to frozen, group-aware water-data splits and decision-relevant operator outcomes.

The second paper describes one unseen lecture (p. 5); that example alone does
not establish broad generalization or safety. Low classifier accuracy also does
not by itself prove which feature choice caused it. We do not transfer its
language-model stack, metrics, scores or deployment-readiness claims to our
project.

## CISA resilience planning: use in the Brazilian thesis

We use CISA guidance as an adaptable **planning method**, not as Brazilian law,
proof of product performance, an endorsement, or a completed CISA assessment.
Our project proposes human-led stakeholder, dependency, hazard and response
planning; it has not implemented or validated a complete planning service.

- [Infrastructure Resilience Planning Framework, March 2025](https://www.cisa.gov/sites/default/files/2025-03/IRPF_3.17.2025.pdf): official primary framework for coordination, infrastructure identification, risk assessment, action and evaluation.
- [MASA fact sheet](https://www.cisa.gov/sites/default/files/2023-01/masa_fact_sheet.pdf): official primary explanation of CISA's voluntary owner-partnered assessment and asset criticality; HydroShield is not that service.
- [Water and wastewater planning case study](https://www.cisa.gov/sites/default/files/2023-11/IRPF%20Case%20Study-App%20to%20Region%20W-WW%20Planning_Nov2023_final%20revised%20link.pdf): official US case example of stakeholder interviews and dependencies, not evidence about Brazil or HydroShield.

The researcher supplied the following CISA pages as further resources:
[resilience planning](https://www.cisa.gov/resources-tools/programs/resilience-planning),
[MASA](https://www.cisa.gov/resources-tools/services/multi-asset-and-system-assessment-masa),
[water dependencies](https://www.cisa.gov/topics/critical-infrastructure-security-and-resilience/resilience-services/infrastructure-dependency-primer/learn/water),
and [resilience services](https://www.cisa.gov/topics/critical-infrastructure-security-and-resilience/resilience-services).
The water-dependency page returned HTTP 403 to the automated review on
2026-11-27, so it is retained as the requested official entry point rather than
quoted. The accessible [Infrastructure Dependency Primer fact sheet](https://www.cisa.gov/sites/default/files/2023-05/infrastructure_dependency_primer_fact_sheet_508c.pdf)
and 2025 IRPF are the reviewed authorities for claims about infrastructure
dependencies, planning stakeholders and dependency-risk reduction.

## Public vision dataset and checkpoint review

[ADR-006](../ADR-006-PUBLIC-VISION-DATA-AUDIT.md) records our metadata-level
review of the [RIWA dataset card](https://www.kaggle.com/datasets/franzwagner/river-water-segmentation-dataset),
[MaSTr1325 publisher](https://vicos.si/resources/mastr1325/), and
[SegFormer checkpoint](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512).
These are candidate public training sources and a model input, not evidence of
Brazilian utility performance. RIWA's card displays CC BY-NC 4.0 and its test
folder includes ADE20K-named files; the checkpoint was fine-tuned on ADE20K.
File-level overlap, source terms and grouping remain unverified. The linked
[NVIDIA source-code license](https://github.com/NVlabs/SegFormer/blob/master/LICENSE)
also has a noncommercial restriction; exact weight terms need confirmation.

The active checkpoint remains
[NVIDIA SegFormer-B0 fine-tuned on ADE20K](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/489d5cd81a0b59fab9b7ea758d3548ebe99677da).
The next research run uses rank-8 LoRA and a binary decoder after MaSTr1325
review. The [MaSTr1325 publisher](https://www.vicos.si/resources/mastr1325/)
lists CC BY 4.0 and its original label mapping. The existing owner receipt
limits the current dataset and checkpoint combination to the recorded
noncommercial exploratory use.

| Candidate | Decision | Evidence required for a new use |
| --- | --- | --- |
| [siavava/segformer-waterline-detection](https://huggingface.co/siavava/segformer-waterline-detection) | Hold for source review. The card reports SceneParse150 mean IoU 0.0130 at step 20. The [training config](https://huggingface.co/siavava/segformer-waterline-detection/commit/18b5a5c12be948058670591d278ab40c3da9136c) contains the 150 ADE classes, including separate water and lake labels. The [license revision](https://huggingface.co/siavava/segformer-waterline-detection/commit/d47842c8c266b52b49b5a8b0c9a7891bde807e67) replaced MIT with `other`. | Confirm the exact weight terms and preprocessing, then freeze a natural-water mapping and evaluate it on a documented independent camera cohort. |
| [LaRS](https://lojzezust.github.io/lars-dataset/) | Candidate maritime and inland condition benchmark. Semantic water masks and scene attributes can cover reflections, illumination and environment slices. | Review download terms and upstream rights. Audit acquisition groups and cross-dataset duplicates, including reused imagery. Preserve its existing split and document independent groups and mask mapping before comparison. |
| Authorized fixed intake camera collection | Required for station-specific validation. Collect water boundaries and genuinely dry frames across independent events. | Secure scope and data authority, record site/camera/event IDs, label blind to model outputs, adjudicate disagreements, and lock a target holdout by capture group. |

### MODD2 rectified camera inventory

The [linked evaluation repository](https://github.com/bborja/modd) contains
the MaSTr1325 documentation and MODD2 evaluation routines. ViCoS publishes 28
stereo sequences from the Gulf of Koper with expert-reviewed water-edge
polygons and obstacle boxes. The rectified archive indexes match 11,675 left
frames to 11,675 left annotations. Twenty-eight additional annotations each
refer to the initial frame of a sequence and have no matching image in the
rectified archive. Five recording prefixes are visible in the member paths.
GPS filenames match 5,830 of the image and annotation pairs.

The repository identifies GPL-3.0 for its code. The MODD2 publisher section and
the three ZIP directories did not identify explicit asset terms. The manifest
pins the repository commit and archive directory digests. Asset hashes, reuse
terms and capture overlap with MaSTr1325 remain pending. The local publisher
archive for MaSTr1325 contains 1,325 numbered JPEGs with JFIF metadata only.
Its ZIP timestamps span three days, while the paper describes 24 months of
capture, so the timestamps cannot establish capture groups or disjointness.
The authors evaluated on MODD2 and used seven MODD2 images for training-time
color transfer in their published experiment. [MaSTr1325 paper, §V-B](https://data.vicos.si/publications/bovcon2019the.pdf#page=4).
[Publisher release](https://data.vicos.si/borja/viamaro/index.html#modd2) ·
Catalogue manifest (`../HydroShield-data/data/evidence/modd2-camera-inventory-v1/MODD2_SOURCE_MANIFEST.v1.json`).

The [Water View Imagery dataset](https://github.com/ualsg/Water-View-Imagery-dataset)
is a possible noncommercial external water-view comparison: the authors describe
500 Mapillary-sourced, 15-class images and CC BY-NC-SA 4.0 terms. It is not an
accepted independent holdout. Upstream rights, mask mapping, scene grouping and
overlap with training and checkpoint pretraining need review; it does not prove
fixed-camera or utility performance. See the candidate gate in ADR-006.

The current model and dataset expansion decision additionally uses these
primary sources:

| Source | Evidence use | HydroShield boundary |
| --- | --- | --- |
| Xie et al., [SegFormer](https://arxiv.org/abs/2105.15203) | Architecture rationale for a hierarchical encoder and lightweight MLP semantic-segmentation decoder | Supports SegFormer-B0 as a compact baseline; it supplies no HydroShield label, threshold or result |
| Meta, [SAM 3 project](https://ai.meta.com/sam3/) and [official repository](https://github.com/facebookresearch/sam3) | Current promptable open-vocabulary image/video segmentation and reference runtime | A possible later annotation/teacher comparison, not a justified edge replacement or current dependency |
| Rahnemoonfar et al., [FloodNet](https://arxiv.org/abs/2012.02951) and [dataset repository](https://github.com/BinaLab/FloodNet-Supervised_v1.0) | High-resolution UAV post-flood scene-understanding benchmark | A separate aerial-domain comparison, not a fixed-camera waterline, contamination label or target-utility holdout |

These sources do not justify merging maritime camera images, UAV scenes,
satellite rasters and environmental tables into one supervised segmentation
dataset. [ADR-012](../ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md) records
the source-specific admission decision.

### ROSEBUD freshwater camera comparison

Purdue's ROSEBUD v1.0 standard-definition archive was audited on 2026-12-10
for noncommercial freshwater segmentation research. The archive contains
549 decoded RGB and class-ID mask pairs from two moving-camera traversals.
The publisher's README assigns frames 001–300 to Sugar Creek and 301–549 to
the Wabash River. Use the dates in the paper and the README's grouping. The
short repository description reverses the order of the capture months.
[Purdue release and data license](https://purr.purdue.edu/publications/4072/1) ·
[Capture study](https://www.mdpi.com/1424-8220/22/13/4681)

Use `SD/intclass_binary_water_masks` for a prospective water-mask comparison.
Every class-ID mask decoded with water `1` and background `0`. The display
masks had intermediate pixel values in all 549 frames. Thresholding the
display masks at 128 still differed from the class-ID masks at 499,545 of
107,937,792 pixels. The receipt binds the archive and selected pairs by SHA-256.
Audit receipt (`outputs/ROSEBUD_FRESHWATER_CAMERA_AUDIT_2026-12-10.json`)

| Check | Result or gap |
| --- | --- |
| Capture grouping | Keep each complete traversal together. The screen found 374 within-traversal image pairs within four dHash bits and zero between the two traversals. Frame numbers alone do not provide finer capture groups or timestamps. |
| MaSTr comparison | Across 727,425 pairings with the 1,325 byte-verified local MaSTr images, the audit found zero exact RGB matches. It flagged 37 by dHash and visual review found different scenes in all 37. Checkpoint pretraining overlap remains unaudited. |
| Candidate benchmark | Reserve both ROSEBUD groups for external evaluation after locking the MaSTr model, preprocessing, threshold and metrics. Report IoU and 3-pixel Boundary F1 for each traversal. Both traversals contain zero dry-mask frames. |
| Fixed-intake and workflow validation | Fixed-camera coverage, truly dry target scenes and target-site records are still needed. The Mt Crosby matched workflow measures verified cases, first human acknowledgements and adjudicated reviews on eligible days. Matched replay benchmark (`outputs/Mt-Crosby-matched-workflow-benchmark.md`) |

Run the archive check from the HydroShield project directory. The command
verifies the published ZIP digest, the ordered image and mask pair digest and
the two traversal counts.

```sh
rosebud_archive="$HOME/Desktop/HydroShield-data/data/raw/rosebud/ROSEBUD-SD.zip"
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.rosebud check \
  --archive "$rosebud_archive"
```

After the refrozen MaSTr manifest and locked FP32 ONNX test are available,
pass their directories as `mastr_reviewed_bundle` and `mastr_run_dir`.
The scorer uses the candidate's frozen preprocessing and threshold on the
original grid. It records per-traversal metrics and four fixed mask rules in
`rosebud_external_test.json` in the run directory. An interrupted attempt
preserves its `STARTED` record for review. With zero dry frames, the dry-scene
false-positive rate is unavailable.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.rosebud evaluate \
  --archive "$rosebud_archive" \
  --run-dir "$mastr_run_dir" \
  --reviewed-bundle "$mastr_reviewed_bundle"
```

#### Published model and ONNX reference

The frozen NVIDIA SegFormer-B0 reached 94.56% water IoU on Sugar Creek and
94.65% on the Wabash River. Boundary F1 was 53.4% and 73.1%, respectively,
with the same three-pixel tolerance. The nearly equal area scores conceal a
19.7 percentage-point difference in boundary accuracy. Exact results (`outputs/ROSEBUD_PUBLISHED_SEGFORMER_REFERENCE_2026-12-12.json`) ·
Comparison chart (`outputs/HydroShield-chart-options/07-rosebud-reference.png`)

| Traversal | Frames | Published water IoU | Published Boundary F1 | Lower-half water IoU |
| --- | ---: | ---: | ---: | ---: |
| Sugar Creek | 300 | 94.56% | 53.41% | 91.98% |
| Wabash River | 249 | 94.65% | 73.15% | 74.28% |

The FP32 graph differed from PyTorch by eight binary pixels across
107,937,792 scored pixels. The 7.67 MB FP16-weight graph's worst frame differed
on 0.0804% of pixels. Both graphs stayed within the fixed 0.10% per-frame
mask disagreement limit. This comparison measures mask agreement across
the two traversals. It leaves dry-frame false positives undefined because
both traversals contain water in every frame. The weights remained frozen.
Fixed-camera and target-intake evaluation use separate cohorts.

From the HydroShield project directory, choose a fresh receipt path.

```sh
data="$HOME/Desktop/HydroShield-data"
PYTHONPATH=src:. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python \
  -m hydroshield.evaluation.rosebud_reference \
  --archive "$data/data/raw/rosebud/ROSEBUD-SD.zip" \
  --model-dir "$data/models/segformer-b0-pretrained" \
  --graph-dir "$data/models/segformer-b0-published-onnx-reference" \
  --output /tmp/rosebud-published-reference.json
```

### Fixed freshwater camera dataset leads

Eltner et al. report hand annotating 20,309 Raspberry Pi camera frames at one
Wesenitz River reach between March 2017 and April 2018. Their data statement
identifies a separate archive for the original frames and labels. The
retrievable pair count, original-file terms and annotation packaging still
need verification. The associated OPARA release contains model predictions
and water-stage geometry. Use it as a method reference for stage estimation.
[Study](https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2020WR027608) ·
[Original image and label accession](https://doi.org/10.7910/DVN/ONOZRW) ·
[Processed release](https://doi.org/10.25532/OPARA-72)

The paper's random within-day split leaves neighboring frames across roles.
Before using the original labels in an external test, recover camera
replacements and capture sequences, keep each burst inside one role, and
check overlap with RIWA and the model's pretraining. The single river reach
can test behavior on a fixed freshwater camera. The authorized intake still
needs its own dry scenes, camera geometry and independent groups.

#### Four UK river cameras

Zenodo and DataCite record CC BY 4.0 for the Hu et al. release. The upstream
Mendeley release also lists CC BY 4.0 and credits Farson Digital Ltd for the
camera imagery. The ZIP directory lists 559 matching image and water-mask
filenames across four fixed sites from one flood period. Its masks and
the paper's 348 valid stage observations have separate denominators.
[Zenodo record](https://zenodo.org/api/records/18758987) ·
[DataCite metadata](https://api.datacite.org/dois/10.5281/zenodo.18758987) ·
[Upstream release](https://data.mendeley.com/datasets/769cyvdznp/1) ·
[Study](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2025WR042686)

| Camera site | Matched filenames | Masks decoded | Water fraction across mask pixels |
| --- | ---: | ---: | ---: |
| Diglis Lock | 141 | 141 | 41.8% |
| Evesham | 136 | 136 | 50.1% |
| Strensham | 144 | 144 | 55.5% |
| Tewkesbury | 138 | 138 | 53.0% |

Each mask is a 2,048 × 1,536 indexed PNG. Background is index 0.
Water is index 1, displayed as RGB [128, 0, 0]. Decode indices directly.
All masks contain water. Two masks are byte repeats within their own site
groups. Use the water annotation files for ground truth and keep the separate
background-prompt masks for their original purpose. Label audit and manifest (`outputs/UK_RIVER_CAMERA_LABEL_AUDIT_2026-12-12.json`) ·
[Archive layout](https://github.com/hupi11/flood-water-segmentation#dataset)

The full 316,304,870-byte ZIP now matches the publisher’s checksum. The
full audit verified all 559 JPEG and mask pairs, with zero exact RGB
duplicate groups crossing sites. The JPEGs have no EXIF capture times.
The fixed-camera comparison uses 48 preset frames and preserves all four
site groups and the shared event. Dry-scene and authorized intake
validation need separate cohorts.
Full audit (`../HydroShield-data/data/evidence/uk-river-camera-transfer-v1/UK_CAMERA_FULL_ARCHIVE_AUDIT.v1.json`) ·
[Transfer comparison](../thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#fixed-camera-transfer-on-four-uk-sites).

```sh
source_dir="$HOME/Desktop/HydroShield-data/data/raw/uk-river-cameras/zenodo-18758987-mask-ranges"
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.uk_river_camera_audit \
  --mask-ranges "$source_dir" --output /tmp/uk-river-camera-mask-audit.json
```

For the complete download, use the archive option with the verified ZIP
and choose a new output path. Verified local ZIP (`../HydroShield-data/data/raw/uk-river-cameras/zenodo-18758987/dataset.zip`) ·
[Publisher download](https://zenodo.org/api/records/18758987/files/dataset.zip/content).

### Photi-LakeIce fixed-camera stress test

ETH's archive contains publicly offered webcam data for noncommercial
research. The archive's README specifies that use and credits the images'
respective copyright owners. The study documents two fixed St. Moritz
cameras and one rotating Sihl camera. The audit assessed the St. Moritz
pairs at their native 1209 × 324 resolution.
[Dataset and download](https://github.com/prs-eth/photi-lakeice-dataset) ·
[Manual labels and palette](https://isprs-annals.copernicus.org/articles/V-2-2020/549/2020/) ·
[Camera acquisition study](https://www.mdpi.com/2072-4292/12/21/3555)

| St. Moritz capture group | Verified pairs | Liquid water | Ice or snow with zero liquid-water labels | Masks held for encoding |
| --- | ---: | ---: | ---: | ---: |
| Cam0, winter 2016–17 | 820 | Unscored | Unscored | 820 grayscale masks |
| Cam0, winter 2017–18 | 474 | 120 | 354 | 0 |
| Cam1, winter 2016–17 | 1,180 | 596 | 583 | 1 non-palette RGBA mask |
| Cam1, winter 2017–18 | 443 | 92 | 351 | 0 |
| Total | 2,917 | 808 | 1,288 | 821 |

The 1,288 negatives span 194 distinct capture dates at one lake. Their
annotated regions contain ice or snow and zero visible liquid-water labels.
The audit uses exact RGBA values from the published color legend and treats
clutter and out-of-lake background as unscored. The older Cam0 grayscale
codes need a verified class mapping before scoring. Keep the camera and winter
groups intact. An evaluation should report each group's dry-scene denominator
and false-positive rate separately.
Fixed-camera audit receipt (`outputs/PHOTI_LAKEICE_FIXED_CAMERA_AUDIT_2026-12-10.json`) ·
[Dry-scene metric definition](../evaluation_contract.md#required-mask-reports)

Use this source as an ice-and-snow robustness candidate once the evaluated
model and thresholds are frozen and checkpoint overlap is reviewed. Field
validation still needs authorized dry and difficult intake-camera scenes.
The Tewkesbury release supports a separate landmark and water-level study.
The UWS-City paper describes 15 water-free evaluation frames and restricts
the full camera archive. A public verification subset link was unavailable
in the source inspected.
[Tewkesbury data](https://data.mendeley.com/datasets/769cyvdznp/1) ·
[Landmark evaluation](https://hess.copernicus.org/articles/25/4435/2021/hess-25-4435-2021.html#section3) ·
[UWS-City data availability](https://www.mdpi.com/1424-8220/26/20/6403)

Run the inventory from the HydroShield project directory.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.photi_lakeice_audit \
  --archive "$HOME/Desktop/HydroShield-data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --output /tmp/photi-lakeice-audit.json
```

The existing four mask rules have now been measured on all 2,096 scoreable
frames. The rate for dry frames counts any predicted water in scored regions.
The dry pixel rate pools the erroneous area over all evaluated dry pixels.
Water intersection over union (IoU) uses both liquid-water and dry frames.

| Fixed rule | Dry frames marked as water | Dry pixels marked as water | Water IoU |
| --- | ---: | ---: | ---: |
| All background | 0/1,288 | 0.0% | 0.0% |
| All water | 1,288/1,288 | 100.0% | 35.4% |
| Lower half | 1,288/1,288 | 43.2% | 27.4% |
| Blue dominance | 1,133/1,288 | 33.6% | 23.7% |

Blue dominance falsely marked water in 283/354 dry frames from Cam0
in winter 2017–18, 558/583 from Cam1 in winter 2016–17, and 292/351 from
Cam1 in winter 2017–18. Cam0 winter 2016–17 has zero scoreable frames
pending interpretation of its grayscale masks. These frames are repeated
captures at one alpine lake. Use this noncommercial research benchmark to
compare a frozen candidate on the same cohort after checking dataset overlap.
The authorized intake-camera test still needs its own dry-scene data.
Camera and winter counts (`outputs/PHOTI_LAKEICE_FIXED_BASELINES_2026-12-10.json`) ·
Presentation figure (`outputs/HydroShield-chart-options/04-photi-lakeice-baselines.png`)

From the HydroShield project directory, choose a new output filename.
The command verifies both the ETH archive digest and the ordered pair digest.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.photi_lakeice_baselines \
  --archive "$HOME/Desktop/HydroShield-data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --output /tmp/photi-lakeice-baselines.json
```

#### Published NVIDIA checkpoint reference

On the same 2,096 scoreable Photi-LakeIce frames, the published
SegFormer-B0 ADE20K checkpoint achieved **30.3% water IoU**
and **41.0% water recall**. It marked some water in
**611/1,288 dry frames (47.4%)** and marked
15.9% of scored dry pixels as water. The four fixed rule
counts reproduce exactly on the same validated image and mask support.

The reference uses the pinned published weights, the published image
processor and the fixed ADE20K mapping for water, sea, river and lake.
The comparison covers repeated frames at one alpine lake. Training-image
overlap with the published checkpoint remains unresolved. The utility
camera evaluation needs its own reviewed frames and masks.
[Measured model and fixed-rule counts](../../tests/fixtures/public/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json) ·
Comparison chart (`outputs/HydroShield-chart-options/06-photi-ade20k-reference.png`) ·
[Frozen protocol](../ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md#published-camera-reference--11-december-2026)

Reproduce with the verified checkpoint and a fresh output path.

```sh
PYTHONPATH=src:. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python \
  -m hydroshield.evaluation.photi_lakeice_ade20k \
  --archive "$HOME/Desktop/HydroShield-data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --model-dir "$HOME/Desktop/HydroShield-data/models/segformer-b0-pretrained" \
  --output /tmp/photi-ade20k-reference.json
```

#### Published ONNX runtime reference

The separate local research export uses the same frozen NVIDIA checkpoint
and preserves the published 150-class head. Its receipt records paired native
water-mask diagnostics on six fixed-camera probes and a compact-graph replay
against the complete scored dataset. The export is stored in HydroShield-data
under `models/segformer-b0-published-onnx-reference`. Keep the NVIDIA license
beside the exported files. [Export protocol](../ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md#published-onnx-reference) ·
[NVIDIA checkpoint](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/489d5cd81a0b59fab9b7ea758d3548ebe99677da) ·
[NVIDIA license](https://github.com/NVlabs/SegFormer/blob/master/LICENSE)

Both graphs passed the six native-mask parity probes. The FP32 probe
masks matched every pixel. The largest FP16-weight disagreement on one
frame was 0.046% of native pixels. On 2,096 scored frames the compact
graph achieved 30.2766% water IoU and 40.9529% recall. It marked some water
in 612 of 1,288 dry frames. The PyTorch run recorded 611. All four
fixed-rule counts matched the original reference.

| Export | Model size | Graph p95 | Peak process RSS |
| --- | ---: | ---: | ---: |
| FP32 | 16.41 MB | 93.4 ms | 483.5 MB |
| FP16-weight storage | 7.67 MB | 127.8 ms | 451.8 MB |

Measured on an Apple M3 MacBook Air with 8 GB RAM, macOS 26.3 and four CPU
threads. Each process ran five warmups and 40 measured inferences. MB uses
decimal bytes. The compact arm met the 8 MB storage budget. Both arms
exceeded the 450 MB process budget, and the compact arm exceeded the 100 ms
graph p95 budget. Use these numbers to distinguish storage savings from
measured inference cost. The MaSTr1325 binary artifact needs its own benchmark.

From the Desktop HydroShield checkout, choose an unused output location.

```sh
data="$HOME/Desktop/HydroShield-data"
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run --no-sync --offline python \
  -m hydroshield.evaluation.photi_lakeice_onnx_reference \
  --archive "$data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --model-dir "$data/models/segformer-b0-pretrained" \
  --pytorch-reference outputs/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json \
  --license "$data/models/segformer-b0-published-onnx-reference/LICENSE" \
  --output-dir /tmp/hydroshield-ade20k-onnx-rerun --threads 4
```

The runtime check uses a seeded float32 tensor and measures the ONNX graph
in a separate CPU process for each export. It records latency and peak RSS
for the graph and its process. The Photi replay above includes the published
image processor and native-resolution semantic mapping.

```sh
uv run --no-sync --offline python - <<'PY'
import numpy as np
values = np.random.default_rng(20261211).uniform(-1.0, 1.0, (1, 3, 512, 512))
np.save("/tmp/ade20k-reference-input.npy", values.astype(np.float32), allow_pickle=False)
PY
for variant in fp32 fp16_weights; do
  uv run --no-sync --offline python -m hydroshield.evaluation.benchmark_onnx \
    --model "$data/models/segformer-b0-published-onnx-reference/ade20k_reference_$variant.onnx" \
    --input-npy /tmp/ade20k-reference-input.npy --num-classes 150 \
    --threads 4 --warmups 5 --runs 40 --output "/tmp/ade20k-$variant-benchmark.json"
done
```

#### Photi native interface comparison

Both pinned ONNX exports score the same native-grid frames and the same
four fixed masks as the earlier published reference. The boundary is the
annotated interface between liquid water and ice or snow. The masks
exclude clutter and pixels outside the lake. At a tolerance of three
native pixels, Boundary F1 uses only frames with a reference interface.
A missed reference interface scores zero. Dry-frame false positives and
water IoU use the full eligible cohort and their own denominators.
Native-grid receipt (`outputs/HYDROSHIELD_PHOTI_ONNX_NATIVE_BOUNDARY_2026-12-12.json`) ·
Boundary and dry-error figure (`outputs/HydroShield-chart-options/08-photi-boundary-and-dry.png`)

Of 2,096 scored frames, 808 contain liquid water and 217 have a scorable
interface. The other 591 wet frames remain in the overlap metrics. The
ONNX variants each produced zero Boundary F1 on 75/217 reference frames.
FP32 dry-frame errors ranged from 52/354 (14.7%) to 362/583 (62.1%) by
camera and winter. One camera/winter had no scoreable masks.

| Method | Pooled water IoU | Mean Boundary F1 on 217 frames | False water on scored ice/snow frames |
| --- | ---: | ---: | ---: |
| SegFormer-B0 FP32 | 30.27% | 8.27% | 611/1,288 (47.4%) |
| SegFormer-B0 FP16 weights | 30.28% | 8.27% | 612/1,288 (47.5%) |
| Blue dominance | 23.73% | 10.60% | 1,133/1,288 (88.0%) |
| Lower half | 27.40% | 1.46% | 1,288/1,288 (100%) |
| All water | 35.41% | 0.00% | 1,288/1,288 (100%) |
| All background | 0.00% | 0.00% | 0/1,288 (0%) |

Both graphs reproduced the published processor's masks on all six frozen
probes. The earlier compact replay had two more true-positive pixels and
four fewer false-positive pixels. Both compact runs flagged 612 dry
frames. In the new paired run, the two graphs differed on 182,808 of
710,305,313 scored pixels (0.02574%). The largest frame disagreement on
this scored-pixel denominator was 0.734%.
[Earlier compact replay](#published-onnx-runtime-reference) ·
Paired counts (`outputs/HYDROSHIELD_PHOTI_ONNX_NATIVE_BOUNDARY_2026-12-12.json`)

Run from the Desktop checkout and choose a fresh output path.

```sh
data="$HOME/Desktop/HydroShield-data"
PYTHONPATH=src:. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python \
  -m hydroshield.evaluation.photi_lakeice_boundary_reference \
  --archive "$data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --model-dir "$data/models/segformer-b0-pretrained" \
  --graph-dir "$data/models/segformer-b0-published-onnx-reference" \
  --pytorch-reference outputs/PHOTI_LAKEICE_ADE20K_REFERENCE_2026-12-11.json \
  --output /tmp/photi-native-boundary-reference.json --threads 4
```

The receipt checks the earlier fixed-rule counts for every camera and
winter before accepting the replay. The native decoder uses the same
bilinear coordinates and class mapping as the published processor, and
checks both graphs against that processor on the six frozen probes. It also records both graphs' binary
mask disagreements on the same valid pixels. The labelled interface and
ice/snow negatives make this a fixed-camera stress test. The proposed
intake study still needs reviewed banks, genuinely dry views, and
independent site events. Checkpoint training overlap remains unresolved.

#### Photi–MaSTr image overlap

The screen verified each of the 1,325 MaSTr images against the pre-review
manifest and checked all 2,917 paired St. Moritz images, including the frames
whose masks are held from scoring. The file-hash and decoded RGB checks
each found zero exact matches across 3,865,025 comparisons. The native
grids differ across sources, with MaSTr at 512 × 384 and St. Moritz at
1,209 × 324. The exact-RGB result therefore addresses same-size copies.

The four-bit difference-hash screen flagged 8,046 pairs involving 75
MaSTr images and 344 St. Moritz images. All flagged St. Moritz images came
from Cam1. Even equal 64-bit hashes flagged 1,631 pairs. The receipt ranks
pairs by RGB difference on 96 × 72 thumbnails to support visual review.
The visual review covered all 419 unique flagged images in contact sheets
and 31 individual pairs. The sample covered both Cam1 winters, every
MaSTr split and all five hash distances. Visually reviewed pairs showed
different scenes. Close lake-surface views and reflections in Photi share
coarse brightness changes with MaSTr's sky and marine horizon. The
remaining pairs retain their screening status. Capture provenance,
substantial crops and base-model pretraining overlap remain open.
Ranked similarity receipt (`outputs/PHOTI_MASTR_VISUAL_OVERLAP_2026-12-10.json`) ·
Exact-byte receipt (`outputs/PHOTI_MASTR_EXACT_OVERLAP_2026-12-10.json`)

From the HydroShield project directory, choose a new output filename.
For a later screen, pass the final reviewed manifest to bind the comparison
to the retained training and test inputs.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.photi_lakeice_overlap \
  --archive "$HOME/Desktop/HydroShield-data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --mastr-manifest "$HOME/Desktop/HydroShield-data/mastr1325/exploratory-bundle/manifest.csv" \
  --output /tmp/photi-mastr-visual-overlap.json
```

#### Frozen ONNX comparison

The candidate runner repeats the exact-byte overlap check against the
final reviewed MaSTr manifest before inference. The image similarity
receipt above records the pre-review comparison and the visual review
coverage.

From the project directory, pass the run directory and the refrozen MaSTr
bundle used for its locked test.

```sh
PYTHONPATH=src:. .venv/bin/python -m hydroshield.evaluation.photi_lakeice_candidate \
  --archive "$HOME/Desktop/HydroShield-data/data/raw/photi-lakeice/Dataset.tar.xz" \
  --run-dir "$mastr_run_dir" \
  --reviewed-bundle "$mastr_reviewed_bundle"
```

The command checks the archive and pair digests, the reviewed manifest, and
the completed locked FP32 ONNX test. It uses the frozen threshold and the
original image grid. The candidate and four fixed masks receive the same
scoreable pixels. The report includes pooled and camera-and-winter results
and candidate-minus-rule differences for water IoU, recall, and both dry
error rates. A positive difference means more errors for a false-positive
rate, and better performance for IoU or recall.

The run directory receives `photi_lakeice_external_test.json`. A failed
attempt after inference is reserved retains its `STARTED` record for
investigation. A completed report is bound to the reviewed manifest,
candidate, and locked test digests. The synthetic ONNX tests exercise these
controls. A real comparison awaits the first reviewed training run and
completed locked FP32 ONNX test.

## Security and AI-literacy explanations

| Source | Authority | Evidence use | HydroShield use and boundary |
| --- | --- | --- | --- |
| [NIST Cybersecurity Framework 2.0](https://doi.org/10.6028/NIST.CSWP.29) | Official government framework | Cyber-risk governance taxonomy | Supplies GOVERN, IDENTIFY, PROTECT, DETECT, RESPOND and RECOVER plus current/target profile structure. It is non-prescriptive and does not certify, authorize or prove HydroShield secure. |
| [NIST SP 800-82 Rev. 3](https://doi.org/10.6028/NIST.SP.800-82r3) | Official government guidance | OT/SCADA security and safety boundary | Supports distinct OT performance, reliability and safety considerations. HydroShield remains read-only and outside the command path. The document is not Brazilian legal authority. |
| [NIST SP 800-53 Rev. 5](https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final) | Official government control catalog | Security/privacy control selection and assurance structure | Provides flexible control families for mission- and risk-based tailoring. HydroShield maps confidentiality, integrity and availability evidence to relevant families, but does not claim NIST certification, authorization or full implementation. |
| Abdul et al., [Confidentiality, Integrity and Availability in Network Systems: A Review of Related Literature](https://doi.org/10.5281/zenodo.10464076) | Secondary conceptual literature review | CIA terminology and background | Supports a literature discussion of the three design properties. It is not a control standard, systematic assurance review, implementation result, certification or regulatory source. |
| [EPA cybersecurity assessments for water and wastewater systems](https://www.epa.gov/cyberwater/cybersecurity-assessments) | Official government sector guidance | Water-sector cybersecurity context | Supports asset inventory, risk assessment and mitigation planning for water utilities. It is US context only; Brazilian legal, regulatory and utility requirements require separate qualified review. |
| [Stanford AI Literacy for Educators](https://online.stanford.edu/courses/gse-xplex0001-ai-literacy-educators) | Public university professional-learning course | Responsible-use explanation | The User, Developer and Critic perspectives are adapted to operator, builder and independent reviewer roles. The course supports discussion of responsible use, bias, fairness, misinformation and environmental considerations; it does not validate HydroShield's model, safety or utility workflow. |
| [Fortinet CIA triad overview](https://www.fortinet.com/resources/cyberglossary/cia-triad) | Practitioner explanation | Terminology only | Provides an accessible explanation of confidentiality, integrity and availability. NIST and implemented project evidence, not this vendor page, govern control selection and assurance claims. |
| [Bitsight cybersecurity-framework overview](https://www.bitsight.com/blog/top-cybersecurity-frameworks-to-reduce-cyber-risk) | Practitioner explanation | Framework-selection background only | Helps distinguish voluntary frameworks, certifiable standards, attestations, contractual requirements and laws, and emphasizes scope plus continuing evidence. It is not an audit, legal determination, certification or HydroShield security result. |

## Climate-impact cases and flood-mapping literature

| Source | Authority | Evidence use | HydroShield use and boundary |
| --- | --- | --- | --- |
| NASA Earth Observatory, [*Floodwaters Overwhelm Thailand*](https://science.nasa.gov/earth/earth-observatory/floodwaters-overwhelm-thailand/) (2026) | Official government science communication | Thailand climate-impact case | Documents sustained flooding, affected provinces and people, and agricultural damage. It is event context, not a drinking-water-access finding, HydroShield validation site or product-effect estimate. |
| The Guardian, [Thailand flooding](https://www.theguardian.com/environment/2026/sep/28/thai-rain-shift-north-westwards-bangkok-declared-disaster-zone) (2026) | Secondary journalism | Thailand event context | Supports a concise narrative about the Bangkok event. Technical claims use NASA and official product sources; this article does not define thresholds or prove HydroShield value. |
| The Guardian, [Rio Grande do Sul floods](https://www.theguardian.com/global-development/article/2024/may/10/brazil-is-reeling-from-catastrophic-floods-what-went-wrong-and-what-does-the-future-hold) (2024) | Secondary journalism | Brazil climate-impact case | Describes severe rainfall, river overflow, displacement and infrastructure disruption, including affected water-treatment plants. It is not target data, Brazilian authority or proof that HydroShield would have changed the outcome. |
| Bentivoglio et al. (2022), [*Deep learning methods for flood mapping*](https://doi.org/10.5194/hess-26-4345-2022) | Peer-reviewed review | Anchor literature review | Synthesises 58 studies and identifies generalisation and uncertainty as open problems. It supports deferring custom model training; it does not validate a HydroShield method or threshold. |
| Mason et al. (2013), [urban SAR change detection](https://doi.org/10.1109/TGRS.2012.2210901) | Peer-reviewed method paper | Representative SAR method | Supports change detection and documents urban shadow and surface limitations. The case result is not transferable without target-event review. |
| Amitrano et al. (2018), [rapid Sentinel-1 GRD mapping](https://doi.org/10.1109/TGRS.2018.2797536) | Peer-reviewed method paper | Representative rapid SAR method | Shows that rapid unsupervised GRD processing is feasible. It supplies no universal threshold, event truth or current HydroShield result. |
| Rambour et al. (2020), [SEN12-FLOOD](https://doi.org/10.21227/w6xz-s898) | Research dataset | Representative paired-data source | Demonstrates paired radar and multispectral research data. It is not the ground truth for the current event package. |
| Bountos et al. (2024), [Kuro Siwo](https://arxiv.org/abs/2311.12056) | NeurIPS dataset paper; arXiv record | Future research direction | Motivates geographically independent, multi-event benchmarking. It is not part of the current MVP and does not support a present model-performance claim. |

## International method and safety sources

| Source | Authority | Evidence use | Use |
| --- | --- | --- | --- |
| [EPA Water Quality Surveillance and Response](https://www.epa.gov/waterresilience/water-quality-surveillance-and-response) | Official government | System design rationale | Supports multi-component surveillance and response rather than a single-model contamination claim. |
| [EPA Online Water Quality Monitoring](https://www.epa.gov/waterresilience/online-water-quality-monitoring-resources) | Official government | Method/safety rationale | Supports early-warning use of online monitoring, with confirmatory and response procedures outside the detector. |
| [EPA drinking-water analytical methods](https://www.epa.gov/dwanalyticalmethods/learn-about-drinking-water-analytical-methods) | Official government | Laboratory boundary | Supports method-specific laboratory evidence and the prohibition on treating camera/sensor scores as confirmation. Brazilian pilot policy must still use applicable Brazilian and utility authority. |
| U.S. EPA (2022), [*A Critical Connection: The Water and Healthcare/Public Health Sectors*](https://www.epa.gov/system/files/documents/2022-10/221024_WaterHealth_508c.pdf) | Official US government guidance | International governance and dependency reference | Supports human-led preparedness, communication and dependency mapping. It does not define Brazilian or Thai law, authority, thresholds or emergency procedures. |
| U.S. EPA, [*Connecting Water Utilities and Emergency Management Agencies*](https://www.epa.gov/sites/production/files/2018-05/documents/water_emaconnection.pdf) | Official US government guidance | International emergency-coordination method reference | Supports contact exchange, exercises, emergency-operations coordination and resource planning. It does not establish a Santa Catarina partner, command structure or advisory authority. |
| U.S. EPA, [water utility resilience exercises](https://www.epa.gov/waterresilience/resilience-exercises-drinking-water-and-wastewater-utilities) and [tabletop exercise tool](https://www.epa.gov/waterresilience/develop-and-conduct-water-resilience-tabletop-exercise-water-utilities) | Official US government tools | Exercise-design reference | Supports a future bounded tabletop exercise and after-action record. Any HydroShield exercise still requires approval, local procedures and clear exercise marking. |
| FEMA, [NIMS toolkit](https://preptoolkit.fema.gov/web/nims-toolkit) | Official US government guidance | Incident-management comparison point | Supports common terminology, coordination and role separation. It is not Brazilian authority; a future site must use the incident structure designated by responsible Brazilian organizations. |
| Water Research Foundation, [Project 4572 flushing guidance](https://www.waterrf.org/research/projects/flushing-guidance-premise-plumbing-and-service-lines-avoid-or-address-drinking) | Research foundation report | Advisory and recovery reference | Describes when premise-plumbing or service-line flushing may be appropriate and the need for effective communication. It does not authorize a HydroShield recommendation or universal flushing instruction. |
| CDC, [WASH-related emergencies and outbreaks](https://www.cdc.gov/water-emergency/index.html) | Official US public-health guidance | International public-information reference | Supports the separation of emergency water supply, drinking-water advisories, hygiene and outbreak investigation. It does not define Brazilian advisory content or authority. |
| Brazil Ministry of Health, [Vigiagua](https://www.gov.br/saude/pt-br/composicao/svsa/saude-ambiental/vigiagua/vigiagua/) | Official Brazilian public-health programme | Brazilian drinking-water surveillance authority context | Defines national drinking-water surveillance responsibilities and actions. A future utility study must still identify the competent state/municipal owners and approved local procedures. |
| Santa Catarina DIVS, [Vigiagua/SC](https://vigilanciasanitaria.saude.sc.gov.br/index.php/servicos/profissionais-ses/saude-ambiental/vigiagua.html) | Official state public-health source | Santa Catarina surveillance context | Identifies continuous state and municipal drinking-water surveillance activity. It does not imply partnership or data authorization for HydroShield. |
| Brazil Ministry of Health, [CIATox directory](https://www.gov.br/saude/pt-br/assuntos/saude-de-a-a-z/a/animais-peconhentos/ciatox/), and [CIATox/SC](https://www1.ssp.sc.gov.br/index.php/institucional.html) | Official national and state sources | Toxicology partner-role reference | Supports identifying a specialist toxicology information service in preparedness mapping. HydroShield cannot diagnose exposure, recommend treatment or store patient data under the current scope. |
| Ibama, [Sistema de Comando de Incidentes](https://www.gov.br/ibama/pt-br/assuntos/fiscalizacao-e-protecao-ambiental/emergencias-ambientais/sci) | Official Brazilian government guidance | Brazilian incident-structure reference | Supports common multi-agency structure, documentation and resource coordination. The responsible local authority, not HydroShield, selects and activates the applicable SCI/SCO structure. |
| Cai (2025), [*The Role of Technology in Combating Climate Change*](https://doi.org/10.54254/2754-1169/2025.LH24180) | Published secondary literature review | Climate-technology narrative context | Supports the high-level account of technology as an enabler of climate mitigation and adaptation and identifies cost, policy, equity and adoption constraints. The article acknowledges limited quantitative analysis; it supplies no HydroShield architecture, target data, security control, threshold, customer validation or field result. |
| CISA [Infrastructure Dependency Primer: Water](https://www.cisa.gov/topics/critical-infrastructure-security-and-resilience/resilience-services/infrastructure-dependency-primer/learn/water), [IDP fact sheet](https://www.cisa.gov/sites/default/files/2023-05/infrastructure_dependency_primer_fact_sheet_508c.pdf), and [2025 IRPF](https://www.cisa.gov/sites/default/files/2025-03/IRPF_3.17.2025.pdf) | Official US government planning resources | Infrastructure dependency and resilience-planning method | Support identifying energy, communications, transportation, cyber/IT, critical-product and stakeholder dependencies and incorporating them into resilience planning. They are not Brazilian authority, a utility vulnerability assessment, HydroShield security evidence or proof of product value. |
| [NASA GPM IMERG](https://gpm.nasa.gov/data/imerg) and [V07 collection catalogue](https://cmr.earthdata.nasa.gov/search/site/collections/directory/GES_DISC/gov.nasa.eosdis) | Official government product documentation and catalogue | Core public precipitation-context source | Defines half-hourly IMERG products, runs and revisions. The bounded receipt pins 48 real catalogue records but has no pixel retrieval or accumulation. NASA does not define HydroShield AOIs, gap rules, anomaly thresholds, contamination labels or outcomes. |
| [OGC SpatioTemporal Asset Catalog (STAC)](https://www.ogc.org/standards/stac/) | International geospatial standard | Core satellite provenance method | Supports machine-readable collection/item/asset, geometry and time metadata. It does not make imagery analysis-ready or prove a context benefit. |
| [Copernicus Sentinel-1 GRD documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html) | Official programme documentation | Core radar surface-water context | Defines GRD and offered processing forms. The bounded run uses a public RTC derivative for VV/VH pipeline proof; independent calibration, terrain, speckle, grid, threshold and quality review remain. |
| [Copernicus Sentinel-2 Level-2A documentation](https://documentation.dataspace.copernicus.eu/Data/Sentinel2.html) | Official programme documentation | Core optical surface-water context | Defines atmospherically corrected surface reflectance. The bounded run clips real L2A assets and applies the published STAC scale/offset and SCL exclusions. Threshold and event validity remain unproved; it is not contamination evidence. |
| [Copernicus Global Flood Monitoring](https://global-flood.emergency.copernicus.eu/general-information/about-glofas) | Official operational programme | Operational comparison point | Describes Sentinel-1-based global flood monitoring using an ensemble of three algorithms. HydroShield is not equivalent to this service and cannot use it as a substitute for independent event validation. |
| [Element 84 Earth Search](https://earth-search.aws.element84.com/v1) | Public STAC delivery catalogue | Sentinel-2 item/asset discovery | Supplies the pinned L2A STAC item and public COG asset references for the bounded run. It is a delivery catalogue, not the scientific authority for thresholds or HydroShield outcomes. |
| [Microsoft Planetary Computer STAC](https://planetarycomputer.microsoft.com/api/stac/v1) | Public data platform | Sentinel-1 RTC item/asset discovery | Supplies a terrain-corrected Sentinel-1 derivative for the bounded VV/VH pipeline run. Temporary signed access references are never written to repository receipts; the platform does not validate HydroShield interpretation. |
| McFeeters (1996), [NDWI](https://doi.org/10.1080/01431169608948714), and Xu (2006), [MNDWI](https://doi.org/10.1080/01431160600589179) | Peer-reviewed method papers | Optical water-index equations | Support green/NIR and green/SWIR normalized differences. They do not supply a universal threshold or HydroShield scene/result. |
| Mitchell et al. (2019), [Model Cards](https://doi.org/10.1145/3287560.3287596), and Sagawa et al. (2020), [group-shift robustness](https://openreview.net/forum?id=ryxGuJrFvS) | Peer-reviewed method papers | Disaggregated and worst-group reporting rationale | Support reporting performance across relevant groups. They do not define a universal fairness gap or establish current HydroShield bias results. |
| Kaplan & Meier (1958), [incomplete time-to-event estimation](https://doi.org/10.1080/01621459.1958.10501452); El-Yaniv & Wiener (2010), [selective classification](https://jmlr.org/papers/v11/el-yaniv10a.html); Burkhardt et al. (2022), [CANARY water-event detection](https://doi.org/10.1039/D2VA00014H) | Peer-reviewed method papers | Business/technical indicator design | Support retaining incomplete acknowledgement outcomes, reporting risk with coverage, and balancing event sensitivity against false alarms. They do not define HydroShield's equations, authorize its data, or validate the proposed 25%, 0.90, or 0.10 gates. |
| Roberts et al. (2017), [structured cross-validation](https://doi.org/10.1111/ecog.02881), and Bernal et al. (2017), [interrupted time-series tutorial](https://doi.org/10.1093/ije/dyw098) | Peer-reviewed method papers | Group-safe evaluation and baseline/shadow sensitivity design | Support task-matched blocking for dependent environmental data and segmented pre/post analysis when the design permits. They do not remove confounding, supply HydroShield sample size, or establish a field effect. |
| Watson-Parris et al., [ClimateBench v2.0](https://arxiv.org/html/2610.04558v1) | Research preprint (arXiv v1, 2026-10-03) | Benchmark-design rationale | Evaluates ensemble climate models for regional temperature and precipitation change toward 2050. HydroShield adopts its tiered admissibility, held-out evidence, leakage declaration, out-of-distribution and multidimensional-reporting principles. It is not a HydroShield performance benchmark, target dataset, water-quality label source or field-validation source. ClimateBench variables, CRPS, simulation suite, dates and thresholds are not imported into the MVP. |
| [SegFormer](https://arxiv.org/abs/2105.15203) | Peer-reviewed method paper | Optional vision method | Supports the compact segmentation architecture. Target-site data and evaluation remain required. |
| [DINOv2](https://arxiv.org/abs/2304.07193) | Peer-reviewed method paper | Proposed frozen vision teacher | Supports general-purpose self-supervised visual features. DINOv2 extraction is not implemented in the current repository and the paper provides no river-camera validation. |
| [SigLIP](https://openaccess.thecvf.com/content/ICCV2023/html/Zhai_Sigmoid_Loss_for_Language_Image_Pre-Training_ICCV_2023_paper.html) | Peer-reviewed method paper | Proposed frozen vision-language teacher | Supports sigmoid language–image pretraining. It does not supply HydroShield labels, calibration or target-site performance. |
| [ConvNeXt](https://openaccess.thecvf.com/content/CVPR2022/html/Liu_A_ConvNet_for_the_2020s_CVPR_2022_paper.html) | Peer-reviewed method paper | Implemented pretrained comparator | Supports the ConvNeXt architecture. The repository can extract frozen ConvNeXt-Tiny features, but no real HydroShield evaluation has run. |
| [SAM 2](https://arxiv.org/abs/2408.00714) | Research preprint/method paper | Proposed mask-drafting tool | Supports promptable segmentation in images and video. Any HydroShield output is a draft requiring recorded human verification; SAM-2 integration and audit are not implemented. |
| [Prototypical Networks](https://proceedings.neurips.cc/paper_files/paper/2017/hash/cb8da6767461f2812ae4290eac7cbc42-Abstract.html) | Peer-reviewed method paper | Implemented baseline rationale | Supports class prototypes in an embedding space. HydroShield's normalized single-mean/cosine variant is an adaptation, not a reproduced paper result. |
| [Knowledge distillation](https://arxiv.org/abs/1503.02531) | Method paper | Deferred ablation | Supports teacher-to-student soft-target training. HydroShield's fixture-tested code defines CE plus Dice for future reviewed masks, but no private target data or target training result exists; the project must not claim classical logit distillation. |
| [Conformal prediction review](https://arxiv.org/abs/2107.07511) | Peer-reviewed review | Uncertainty method | Supports split-conformal method design and its assumptions. It does not guarantee coverage under untested site/sequence dependence. |

## Mathematical and statistical source map

The authoritative equation-level attribution is maintained in
[`MATH_EQUATION_SOURCES.md`](MATH_EQUATION_SOURCES.md). It distinguishes
standard methods, HydroShield adaptations, and project-defined operational
metrics. It also records the assumption or limitation carried with each
citation. A related paper supports a method or design choice; it does not
establish a current HydroShield result, target-site transfer, or climate impact.
The narrative synthesis is
[`LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md`](LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md).

## Technology-source disposition

IBM Think pages are practitioner explanations, not primary research or product
evidence. They are recorded because they were reviewed, not because the MVP
depends on them.

| Source | Evidence use | HydroShield boundary |
| --- | --- | --- |
| Qdrant, [official Python client](https://github.com/qdrant/qdrant-client) | Documents in-memory and persistent local vector storage | Supports the optional exact-scope local retrieval implementation; it does not supply policy authority, labels or action approval |
| OpenRouter, [official provider-routing controls](https://github.com/OpenRouterTeam/docs/blob/main/guides/routing/provider-selection.mdx) and [privacy policy](https://openrouter.ai/privacy/) | Documents provider selection, fallback and data-retention controls | OpenRouter is an optional provider gateway, not a safety layer; no raw utility data may be sent without separate authorization and a frozen provider/data policy |

### Agentic review sources

These sources support the optional **review worker**, not the public dashboard,
operator workflow or climate-impact claim.

| Source | Authority | HydroShield use and boundary |
| --- | --- | --- |
| Google, [Gen AI SDK libraries](https://aistudio.google.com/docs/libraries) | Official product documentation | Supports the isolated `google-genai` client boundary. The provider SDK is optional and excluded from the edge runtime. |
| Google, [Agent Development Kit](https://adk.dev/), [evaluation](https://adk.dev/evaluate/) and [safety](https://adk.dev/safety/) | Official framework documentation | Supports graph-oriented workflow composition, human input, trajectory evaluation and safety controls. HydroShield records a disabled-by-default graph manifest; ADK does not own training or publication authority. |
| Google Cloud, [Gemini Enterprise Agent Platform SDKs](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/sdks/overview) and [MCP integration](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/use-agent-platform-mcp) | Official product documentation | Comparative deployment and remote-tool documentation only. HydroShield does not use the managed Agent Platform; its warning that logged MCP payloads can expose sensitive content reinforces the aggregate-only, no-raw-record boundary. |
| [Model Context Protocol specification](https://modelcontextprotocol.io/specification/2025-11-25) | Open protocol specification | Supports typed tool discovery and invocation boundaries. It does not provide factual validation, operating-system isolation or permission to expose utility data. |
| [*The Landscape of Emerging AI Agent Architectures*](https://arxiv.org/abs/2404.11584) and [*Agentic AI Frameworks: Architectures, Protocols, and Design Challenges*](https://arxiv.org/abs/2508.10146) | Research surveys | Support the separation of model, planning, memory, tools and environment as design components. Survey taxonomies are not evidence that a multi-agent design improves HydroShield. |
| [LLM-agent evaluation survey](https://arxiv.org/abs/2503.16416) and [AutoGen](https://arxiv.org/abs/2308.08155) | Research/evaluation papers | Motivate measuring task outcome, cost and execution trajectory rather than reporting a demonstration alone. HydroShield therefore records tool conformance, citations, latency, cost and human overrides in a future replay. |
| IBM, [AI agents](https://www.ibm.com/think/topics/ai-agents) | Practitioner explanation | Useful for plain-language distinction between goals, planning and tools. It does not support safety, performance or adoption claims. |
| AWS, [AgentCore runtime comparison](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-vs-runtime.html) and [observability](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability.html) | Official vendor documentation | Comparative support for separating agent logic from runtime infrastructure and for recording execution traces. AgentCore is not a HydroShield dependency or deployment target. |

The code-level decision is narrow: deterministic checks remain authoritative;
Gemini receives only aggregate receipts and no tools; an optional ADK adapter
may coordinate revision-bound review steps later; and a named human retains
release authority. Provider or survey documentation cannot close missing data,
customer, legal, safety or outcome evidence.

| Topic/source | Disposition | Reason |
| --- | --- | --- |
| [Artificial intelligence](https://www.ibm.com/think/artificial-intelligence), [machine learning](https://www.ibm.com/think/machine-learning), and [prompt engineering](https://www.ibm.com/think/prompt-engineering) | Background only | General terminology adds no target-utility evidence. Prompting may format a cited summary but cannot establish a threshold, incident or action. |
| [AI agents](https://www.ibm.com/think/ai-agents) and [government](https://www.ibm.com/think/government) | Practitioner background | The optional review worker is bounded by fixed, inspectable functions and human authority. IBM terminology does not validate the design. |
| [Agentic RAG](https://www.ibm.com/think/topics/agentic-rag) | Deferred; not deployed | The MVP uses deterministic exact-scope filtering, simple retrieval and an optional bounded formatter. Agent selection/planning adds latency, nondeterminism and a larger audit surface before a simpler design has failed. |
| [Multi-agent systems](https://www.ibm.com/think/topics/multiagent-system) | Design background; no autonomous deployment | Named reviewer roles and an optional coordinator do not close authorization, data-semantic, outcome or denominator gaps and are not independent evidence by themselves. |
| [Reinforcement learning](https://www.ibm.com/think/topics/reinforcement-learning) | Excluded from MVP | HydroShield is read-only and does not learn plant actions by trial and error. No safe reward, action space or online experimentation authority exists. |
| IBM podcast supplied during discovery | Excluded | No direct support for the product question, method or evidence chain. |
| [Multi-Token Prediction Done Right, arXiv:2610.38331](https://arxiv.org/abs/2610.38331) | Excluded | The preprint concerns language-model pretraining and speculative decoding. HydroShield is not pretraining an LLM; the work does not close the data, safety, metric or edge-runtime gap. |

## External satellite flood reference

The [GEOID-Flood v1.1 dataset card](https://huggingface.co/datasets/links-ads/geoid-flood)
is the source for band units, label encoding, the held-out catalogue and CC BY
4.0 attribution. The dataset includes modified Copernicus Sentinel observations
and CEMS Rapid Mapping products. The [original benchmark paper](https://arxiv.org/abs/2608.02315)
describes v1.0. The local comparison pins v1.1 and uses the official per-member
checksums, pre/post Sentinel-1 RTC and independent activation summaries for
both total surface water and flooded water. Its fixture-free pixel scores
inform the satellite method comparison. The deployment and local validation
questions require their own cohorts and clocks.
[Local scored comparison](../DATA_MODEL_SERVICE_READINESS.md#satellite-radar-reference)

The [FloodPlanet release](https://doi.org/10.5281/zenodo.15238572)
and [methods paper](https://spj.science.org/doi/10.34133/remotesensing.0575)
supply same-day hand labels reviewed using PlanetScope and matched Sentinel-2
chips for optical transfer. The [pinned author loader](https://github.com/Flamexzzj/FloodPlanet_Code/blob/7ab8b921475219b4c1b509d2fa3d6f940f953fdf/st_water_seg/datasets/floodplanet.py#L581-L595)
resolves the released mask codes. The record lists CC BY 4.0 and the paired
STAC items list CC BY-SA 4.0. The derived masks retain the item attribution
and share-alike terms.
[Optical scorecard](../thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#optical-surface-water-in-two-held-out-flood-events).

## Dataset maturity register

Every dataset or output uses one of these labels:

| Maturity | Meaning | Current HydroShield examples |
| --- | --- | --- |
| Synthetic fixture | Tests schemas and failure paths only | Unit-test and staged-notebook records. Never a performance result. |
| Public raw | Retrieved public file with source revision and hash | Water Potability, Brisbane, BATADAL and the unverified Clear Lake archive. Their missions differ and they must not be merged into one target model. |
| Audited exploratory derivative | Cleaning/audit output whose limits remain visible | Potability model table, missingness, feature summary and exploratory baseline reports. |
| Permissioned target-utility data | Written scope plus traceable station/time/unit/method/group/outcome data | Missing. Required before target replay or validation. |
| Field-validation evidence | Frozen protocol, baseline/shadow comparison, full denominators and operator adjudication | Missing. Required before effectiveness or service-resilience claims. |

## Where each evidence class enters the work

- **Thesis:** official sources frame the climate/government problem and authority
  boundary; peer-reviewed sources support methods; the maturity register limits
  every result claim.
- **Project documentation:** the PRD and diagrams convert those boundaries into
  users, triggers, stop rules and two headline outcomes.
- **Codebase:** contracts enforce scope, source fields, abnormal laboratory
  interpretation, manifest SHA-256 and group splits; the API computes cases and
  pilot metrics without plant control.
- **MVP:** permissioned target records, a frozen baseline, authenticated
  acknowledgements, adjudicated reviews, explicit eligible station-days and
  missed events are the only route to product-effect evidence.
- **Benchmark strategy:** ClimateBench v2 supplies transferable evaluation
  design principles only. The HydroShield benchmark remains the frozen
  target-utility baseline/shadow protocol defined in ADR-002.

No source in this register establishes a current HydroShield accuracy, climate
impact, contamination-detection capability, partnership or production deployment.

### Local multimodal replay and geographical transfer

[ADR-017](../ADR-017-LOCAL-MULTISOURCE-REPLAY.md) fixes the comparison.
[Xie et al.](https://arxiv.org/abs/2105.15203) describe the semantic
segmentation architecture. The [pinned NVIDIA weights](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/489d5cd81a0b59fab9b7ea758d3548ebe99677da)
supply a general scene reference for noncommercial research. Their training
labels do not establish shoreline accuracy. [Zhang et al.](https://doi.org/10.34133/remotesensing.0575)
provide the FloodPlanet evaluation context. Use the existing frozen masks,
the published binary loader and the stricter per-item attribution rules.

[Farajpoor and Narimani](https://arxiv.org/abs/2610.34904) motivate comparing
pretraining against spectral indices by event. Their Sen1Floods11 scores
have a different denominator. [Cornell's pond study](https://xiangtaoxu.eeb.cornell.edu/news/2024-12-22-pond-mapping-paper-published.html)
and the [published article](https://www.sciencedirect.com/science/article/abs/pii/S0034425724005108)
motivate size-dependent evaluation and repeated radar and optical observations.
A single RGB composite cannot reproduce their time-series method.
[DelAnyFlow](https://arxiv.org/abs/2511.13417) uses YOLOv11 for agricultural
parcel instances. Its millions of field outlines supply no shoreline labels.
