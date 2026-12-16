# HydroShield sources and measured results

[Current MVP](../docs/MVP_ARCHITECTURE.md) · [Evidence register](../docs/research/RESEARCH_SOURCES.md) · [Climate methodology](#climate-adaptation-ai-citation-set)

## Evidence for the current phase

Use the experiment records for HydroShield scores and the publications for methods and dataset definitions. A paper does not validate this implementation.

| Question | Source | What the source supports |
| --- | --- | --- |
| What did the US optical comparison find? | [Locked comparison](../docs/SATELLITE_EVALUATION.md), [scores](../tests/fixtures/optical/scores.json) and [chip counts](../tests/fixtures/optical/chips.csv) | Six methods, one independent event and 67 eligible chips. The LoRA candidate failed the promotion comparison. |
| Where did the reference labels come from? | Bonafilia et al. (2020), [Sen1Floods11](https://github.com/cloudtostreet/Sen1Floods11) | Dataset structure and source terminology. HydroShield defined its [own event split](../docs/ADR-019-SEGFORMER-OPTICAL-TRAINING.md). |
| Which architecture and weights? | Xie et al. (2021), [SegFormer](https://arxiv.org/abs/2105.15203) and the [NVIDIA model card](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512) | The architecture and upstream checkpoint. The [run lock](../tests/fixtures/optical/lock.json) records the revision and weights used here. |
| What is being adapted? | Hu et al., [LoRA](https://arxiv.org/abs/2106.09685) and [the local adapter implementation](../src/hydroshield/pipelines/segformer_lora.py) | The low-rank update method and its application to vision attention. The optical experiment determines whether it helped. |
| Why compare spectral indices? | McFeeters (1996), [NDWI](https://doi.org/10.1080/01431169608948714) and Xu (2006), [MNDWI](https://doi.org/10.1080/01431160600589179) | Green with near infrared or shortwave infrared. The study used a fixed zero cutoff. |
| What do the camera results cover? | [Photi-LakeIce](https://github.com/prs-eth/photi-lakeice-dataset), [camera evaluation](../docs/BASELINE.md) and [ViCoS MaSTr1325](https://www.vicos.si/resources/mastr1325/) | The frozen reference uses the St. Moritz subset. Marine imagery belongs to a separate supervised protocol awaiting human review. |
| Can a lake inventory label a dated scene? | Messager et al. (2016), [HydroLAKES](https://www.hydrosheds.org/products/hydrolakes) | Static lake polygons help select candidate locations. Each acquisition needs its own reference. |

## Software references

- [Qdrant filtering](https://qdrant.tech/documentation/search/filtering/) and [Ollama chat](https://docs.ollama.com/api/chat) describe the underlying interfaces. [HydroShield retrieval](../backend/app/rag/retrieval.py) and [grounding checks](../backend/app/rag/grounding_gate.py) define eligibility and fallback.
- [LangChain RunnableLambda](https://reference.langchain.com/python/langchain-core/runnables/base/RunnableLambda), [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) and [Google ADK workflows](https://google.github.io/adk-docs/agents/workflow-agents/) inform the [optional review tools](../src/hydroshield/agents). The reference workflow uses typed Python.
- [OpenRouter Decisions](https://openrouter.ai/docs/guides/features/decisions) informs the [single demo worker](../frontend/site/worker.js). The [create-agent-tui skill](https://github.com/OpenRouterTeam/skills/tree/main/skills/create-agent-tui) informs the separate terminal interface. Neither provides evidence of operator benefit.
- [W3C guidance on complex images](https://www.w3.org/WAI/tutorials/images/complex/) informs the [accessible diagrams](../DIAGRAMS.md).

The ten-paper climate register below remains frozen for the original methodology review. The implementation references above are maintained separately.

## Climate-adaptation AI citation set

Status: verified against arXiv abstract records on 2026-12-03  
Use: thesis methodology and design boundaries  
Not evidence of: HydroShield performance, utility value or climate impact

The machine-readable register is
[`climate_adaptation_ai.yaml`](climate_adaptation_ai.yaml), validated by
`hydroshield.citation_register`. The BibTeX file is
[`climate_adaptation_ai.bib`](climate_adaptation_ai.bib).

## Primary methodology anchor

[Costa et al., *Artificial Intelligence for Climate Adaptation: Reinforcement
Learning for Climate Change-Resilient Transport*, arXiv:2603.06278](https://arxiv.org/abs/2603.06278)
is the climate-adaptation methodology anchor. It frames adaptation as a staged,
long-horizon decision problem under climate uncertainty, connects hazard models
to infrastructure and mobility consequences, compares investment and avoided
impact, and evaluates decisions across alternative climate scenarios.

HydroShield transfers the **decision structure**, not the transport model or RL
algorithm:

`climate evidence → bounded risk question → staged option → measured evidence → continue / narrow / pivot / stop`

This supports three thesis choices:

1. climate context and operational evidence remain distinct;
2. decisions are evaluated under explicit scenarios and uncertainty rather
   than one assumed future; and
3. adaptation value requires a measured avoided disruption or improved response
   counterfactual, not merely a model score.

HydroShield does **not** implement an RL agent from this paper. The current MVP
is read-only, does not control treatment equipment, has no validated utility
simulator and cannot optimize long-term infrastructure investment.

## Three key resources

| Paper | Thesis use | Boundary |
| --- | --- | --- |
| [Costa et al. 2026, arXiv:2603.06278](https://arxiv.org/abs/2603.06278) | Scenario-based staged adaptation decisions under uncertainty | No transport model or RL control is transferred |
| [Prabu et al. 2026, *HydroSphere*, arXiv:2610.08819](https://arxiv.org/abs/2610.08819) | Tiered governance, safety bounds and human oversight; unconstrained-reward excessive dosing is a negative design case | Wastewater PPO dosing and self-healing control remain outside the read-only MVP |
| [Khaled et al. 2026, arXiv:2601.18897](https://arxiv.org/abs/2601.18897) | Explain uncertainty at feature, rule and instance levels | HydroShield uses source-quality evidence, slices and conformal abstention, not IT2-ANFIS results |

## Supporting-method map

| Paper | What HydroShield uses | What it does not prove |
| --- | --- | --- |
| [Akinade et al. 2026, arXiv:2606.21760](https://arxiv.org/abs/2606.21760) | Responsible-compute and water-infrastructure context | HydroShield water footprint or avoided-water estimate |
| [Li and Yang 2025, arXiv:2506.22461](https://arxiv.org/abs/2506.22461) | Temporally distinct testing and explicit degradation under shift | Brazilian utility generalization |
| [Bøhn et al. 2025, arXiv:2412.14030v2](https://arxiv.org/abs/2412.14030) | Seasonal coverage, distribution shift and simple-baseline comparison | Drinking-water or camera performance |
| [Colwell and Abolghasemi 2024, arXiv:2404.14635](https://arxiv.org/abs/2404.14635) | Separating forecast evidence from decision optimization | A current HydroShield digital twin |
| [Mohammadi et al. 2024, arXiv:2403.15091](https://arxiv.org/abs/2403.15091) | Simulator compounding-error risk before RL | Permission to train a control policy without a validated simulator |
| [Beneyto-Rodriguez et al. 2025, arXiv:2506.05958](https://arxiv.org/abs/2506.05958) | Human-readable operating-regime summaries and slice explanations | Contamination truth or operating authority |
| [Li et al. 2025, arXiv:2304.03271v5](https://arxiv.org/abs/2304.03271) | Record compute environment and avoid unjustified model scale | Measured HydroShield water use or climate benefit |

## Methodology contribution to HydroShield

```mermaid
flowchart LR
    accTitle: Literature to HydroShield methodology
    accDescr: The climate-adaptation transport paper supplies scenario-based staged decision design. HydroSphere supplies governance and a negative case for unconstrained reward optimization. The uncertainty paper supplies explainable uncertainty concepts. Temporal, wastewater, simulator, explainability and responsible-compute papers supply supporting risks and evaluation practices. These sources feed deterministic evidence gates, grouped temporal evaluation, conformal abstention, a compact runtime and human approval. They do not feed autonomous control, contamination verdicts or claimed climate impact.

    C["Climate adaptation planning<br/>scenarios + staged decisions"] --> G["HydroShield evidence gates"]
    H["HydroSphere<br/>bounds + human oversight"] --> G
    U["Explainable uncertainty<br/>feature / rule / instance"] --> G
    T["Temporal shift + data coverage"] --> E["Grouped evaluation + PSI"]
    S["Simulator compounding error"] --> N["No RL without validated simulator"]
    W["Responsible compute"] --> R["Small local runtime + measured resources"]
    G --> A["Conformal abstention + human approval"]
    E --> A
    N --> A
    R --> A
    A --> O["Read-only research or shadow-study evidence"]
```

**Long description:** Three key papers shape the thesis without defining the
runtime. Climate-adaptation planning motivates explicit scenarios, staged
decisions and outcome-linked adaptation claims. HydroSphere motivates hard
safety bounds and shows why reward maximization cannot replace safeguards.
Explainable uncertainty motivates exposing why evidence is ambiguous and
routing it to review. Supporting papers motivate chronological holdouts,
seasonal coverage, simple baselines, simulator validation, interpretable slices
and measured compute. HydroShield combines these lessons in deterministic
gates, not a free-form agent or control policy.

## Thesis claim language

Permitted: “These papers motivate the methodology and safety boundaries.”

Not permitted: “These papers validate HydroShield,” “HydroShield is
self-healing,” “HydroShield optimizes treatment,” or “HydroShield has
demonstrated climate impact.”

## Water governance and policy context

Status: Domain context for thesis framing  
Use: Governance models, financing mechanisms, transboundary cooperation, peace/stability linkages, ecosystem considerations  
Not evidence of: HydroShield operational deployment, organizational adoption, or measured utility impact

These reports establish the broader water governance, financing, and policy landscape within which water infrastructure decision-making occurs. They do not validate HydroShield's technical approach or demonstrate utility value.

### Governance Frameworks

- OECD (2018). [*Implementing the OECD Principles on Water Governance: Indicator Framework and Evolving Practices*](https://read.oecd-ilibrary.org/environment/implementing-the-oecd-principles-on-water-governance_9789264292659-en#page1). Establishes governance principles for effective, efficient and inclusive water policy design and implementation.

- Melsen et al. (2017). [*What is the role of the model in socio-hydrology? Discussion of "Prediction in a socio-hydrological world"*](https://www.sciencedirect.com/science/article/pii/S0305750X16305460). Discusses model roles in coupled human-water systems. (Note: Verify this URL matches the governance theme.)

- SIWI (2018). [*Water Management: Key to Tackling Climate Change*](http://www.siwi.org/publications/water-management-key-to-tackling-climate-change/). Positions water management as central to climate adaptation strategies.

### Transboundary Cooperation

- SIWI (2018). [*A Nexus Approach to Transboundary Cooperation*](http://www.siwi.org/publications/transboundary-waters-cooperation-from-source-to-sea/). Presents water-energy-food nexus frameworks for cross-border water resource governance.

### Financing

- UN-Water (2018). [*Water Facts: Financing*](http://www.unwater.org/water-facts/financing/). Overview of global water infrastructure financing gaps and mechanisms.

- Marumoagae (2015). [*Financing Water and Sanitation Infrastructure in Developing Countries*](https://file.scirp.org/pdf/JBCPR_2015031714385743.pdf). Journal of Building Construction and Planning Research. Examines funding models for water infrastructure in low-resource settings.

### Peace and Political Stability

- Pacific Institute (2018). [*Water Security and Conflict*](http://pacinst.org/publication/water-security-and-conflict/). Links water access to social stability and conflict risk.

- IOM (2017). [*Water and Migration: How Far Would You Go for Water?*](https://environmentalmigration.iom.int/water-and-migration-how-far-would-you-go-water). Documents displacement patterns linked to water scarcity.

### Safe Water and Climate Health

- WHO. [*Climate Change and Its Impact on Health on Small Island Developing States*](https://www.who.int/news-room/feature-stories/detail/climate-change-and-its-impact-on-health-on-small-island-developing-states). Health impacts of climate-driven water changes in SIDS.

- WHO WPRO (2015). [*Climate Change and Health in Small Island Developing States*](http://iris.wpro.who.int/bitstream/handle/10665.1/13130/9789290617471_eng.pdf). Regional assessment of climate-water-health linkages.

### Ecosystems

- UNESCO (2015). [*The United Nations World Water Development Report 2015: Water for a Sustainable World*](http://unesdoc.unesco.org/images/0024/002447/244743e.pdf). Global water development report covering ecosystems and sustainability.

- CBD (2015). [*Global Biodiversity Outlook 4: Water and Biodiversity*](https://www.cbd.int/gbo/gbo4/gbo4-water-en.pdf). Convention on Biological Diversity assessment of water ecosystems.

### Resilience

- OECD (2013). [*Water and Climate Change Adaptation: Policies to Navigate Uncharted Waters*](https://read.oecd-ilibrary.org/environment/water-and-climate-change-adaptation_9789264200449-en#page1). Policy frameworks for water system resilience under climate uncertainty.

- ADB (2015). [*Water-Related Disasters and Disaster Risk Management in the People's Republic of China*](https://www.adb.org/sites/default/files/publication/177695/water-related-disasters-prc.pdf). Regional case study on flood management and disaster preparedness.

- UNISDR (2014). [*Water and Disaster Risk*](https://www.preventionweb.net/files/38763_water.pdf). Links water hazards to disaster risk reduction frameworks.

### Economics of Water

- Canadian Centre for Policy Alternatives (2016). [*The Challenge of Sustainable Tourism in Small Island Developing States (SIDS)*](http://canadiancor.com/challenge-sustainable-tourism-small-island-developing-states-sids/). Tourism-water nexus in resource-constrained island contexts.

- UN-Habitat (2015). [*Small Island Developing States: Urbanization*](https://sustainabledevelopment.un.org/content/documents/2169(UN-Habitat,%202015)%20SIDS_Urbanization.pdf). Urban water infrastructure challenges in SIDS.

### Thesis Use

These sources inform:
- Governance boundaries (who decides, who reviews, what approvals are needed)
- Financing constraints (why adoption requires measured benefit, not model scores alone)
- Transboundary and multi-stakeholder context (complexity beyond single-site optimization)
- Climate-water-health linkages (why safe drinking water cannot be inferred from imagery alone)
- Resilience as staged, long-term decisions under uncertainty (aligns with Costa et al. adaptation framing)

HydroShield does **not** claim:
- To have been deployed under these governance frameworks
- To have secured financing or multi-stakeholder approval
- To have demonstrated transboundary cooperation value
- To have measured health, peace, or ecosystem outcomes
- To satisfy OECD, WHO, UN-Water, or other international standards without independent evaluation

