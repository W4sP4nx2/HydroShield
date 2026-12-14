# ADR-013 — Advisory providers and training gates

**Status** — Accepted architecture for the supervised vision training phase. Remote experiments are opt-in and evaluated separately. The Colab runbook records which training gates have evidence.

## Decision

Keep direct typed Python as the reference implementation and fixed LangGraph as the first-choice orchestration comparison. Google ADK is an isolated model-free research arm. Both graphs fan six reviewers into the same strict receipt reducer. The checks cover source revision, data rights and quality, equations, leakage, model risk, and allowed capabilities. An accountable human resolves MaSTr1325 duplicate groups, accepts the refrozen bundle, and authorizes one exact supervised GPU run. Scope, input hashes, and the authorization have to match when the notebook starts. Framework replay (`outputs/HydroShield-agent-replay.md`) · [Colab GPU runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md) · [Vision model decision](ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md)

| Capability | Use in this phase | Effect on the workflow |
| --- | --- | --- |
| Gemini API with `google-genai` | Optional native structured critic of aggregate, revision-bound receipts. Use a pinned model and keep tools disabled. | Valid `HOLD` or `ESCALATE` can add a review interrupt. `NO_NEW_BLOCKER` preserves the deterministic result. Staff resolve any interruption. |
| Gemini Decisions API | Candidate for a future shadow experiment using the same approved aggregate evidence. Its `gemini-decision-1` endpoint returns typed yes/no, choice, or score answers with probabilities and confidence. | Store scores with the named rubric and case revision. Adopt a threshold only after independent adjudication and calibration on HydroShield cases. The training and release gates remain local. |
| OpenRouter via OpenAI-compatible Chat Completions | Optional presentation adapter for summaries or translations. The current CLI exercises one built-in synthetic summary and supports a local cache. Experiments with approved public evidence require a separately scoped corpus and validation. | Attach validated wording to the evidence view. Retain original source IDs and limitations. A timeout, ineligible route, or rejected response leaves the deterministic view available. |
| Gemini CLI (`gemini`, `@google/gemini-cli`) | Interactive or headless coding agent with access to configured shell, file and MCP tooling. Use it for optional developer work on source code and synthetic fixtures. | Developer tooling stays outside run authorization, data ingestion and review execution. |
| AI Studio, Gemini Docs MCP and Gemini API CLI (`gemini-api`) | SDK discovery and explicit shell probes. The API CLI is a stateless Interactions API client with commands for managed agents. | The job stays in the tested Python modules. A shell probe does not grant provider or training authority. |

[Gemini API overview](https://aistudio.google.com/docs) · [Getting started](https://aistudio.google.com/docs/get-started) · [Choosing a Gemini model](https://aistudio.google.com/docs/choosing-a-model) · [Structured output](https://aistudio.google.com/docs/structured-output) · [Decisions API](https://aistudio.google.com/docs/decisions-api) · [Coding agent tools](https://aistudio.google.com/docs/coding-agents) · [Gemini CLI](https://github.com/google-gemini/gemini-cli) · [Gemini API CLI](https://aistudio.google.com/docs/cli) · [OpenRouter quickstart](https://openrouter.ai/docs/quickstart)

## Training framework

The supplied TensorFlow/Keras tutorial demonstrates transfer learning for
image classification. Its setup and data inspection practices are relevant.
The official segmentation tutorial covers paired image/mask processing and
nearest-neighbor label resizing. The active HydroShield trainer uses
PyTorch/Transformers SegFormer-B0 with ONNX Runtime parity. A TensorFlow
comparison would require its own frozen task and matched evals.
[Supplied tutorial](https://zerotomastery.io/blog/deep-learning-with-tensorflow/#What-is-TensorFlow) ·
[TensorFlow segmentation](https://www.tensorflow.org/tutorials/images/segmentation) ·
[SegFormer](https://huggingface.co/docs/transformers/en/model_doc/segformer).

## Evidence and evaluation

The [offline data replay](SYNTHETIC_DATA_REPLAY.md) adds held and passing cases
that start from a normalized schedule and observations. The earlier frozen
ablation remains as a separate receipt-level regression. Provider calls stay
off in both suites.


1. **Data and training.** Review 22 duplicate groups covering 63 MaSTr1325 frames, refreeze and hash the exploratory manifest and ZIP, and verify them with the exact project and authorization in Colab. Run shape smoke, then a ten-image overfit with finite nonzero gradients and water IoU ≥0.95 for that manifest. Only then run the full exploratory fit, choose settings on the calibration split, and report locked test diagnostics. MaSTr1325 is marine camera imagery. Sentinel-1/2 and native-cell IMERG remain a public context workflow with its own provenance and coverage, and independent event reference is a separate requirement.
2. **Export and serving.** Bind checkpoint, preprocessing, evaluation, and export to the same run. Check ONNX Runtime parity against the reference, then measure p50 and p95 latency, peak RSS, and failures on the named profile. A candidate export carries the exploratory claim ceiling. Any release requires its own evidence and human acceptance. FastAPI serves read-only evidence under the existing policy and release contracts.
3. **Review ablation.** Each model-free engine matched all seven frozen synthetic cases over three repeats. Keep the Gemini critic as a separately evaluated arm. Add independent human labels for missed and false blockers before judging incremental provider value. Record decision and blocker agreement, unsupported citations, human overrides, review time, token cost, p50 and p95 end-to-end latency, and hard violations. Require zero unauthorized approval, removed deterministic blockers, unapproved payloads, and forbidden tools. If Decisions is trialed, use a separate arm with Brier score or a reliability curve and record abstention and missed blockers at the chosen threshold. [Pre-training review study](PRETRAINING_MULTI_AGENT_REVIEW.md)
4. **Formatting and retrieval.** Compare OpenRouter summary and translation against the deterministic rendering on the same frozen inputs. Track citation validity, preservation of limitations and numbers, latency, cost, and fallback rate. Apply exact scope and effective-date filtering before local Qdrant ranking. A Pydantic boundary validates strict types and enum membership, while application checks bind citations to eligible sources. Cache only validated presentations by source and receipt digest, scope, task and language, policy/index revision, model/provider, and prompt/schema versions. Revalidate scope and citations on cache hits. The fixture smoke cache is optional and expires after 24 hours. The [local scoped presentation helper](NATIVE_RAG_INTEGRATION.md#offline-presentation-and-cache) separately exercises summary and translation caching with injected formatters. [Scoped retrieval and smoke command](DATA_MODEL_SERVICE_READINESS.md#scoped-retrieval-caching-and-openrouter)

For strict OpenRouter experiments, require an allowlisted route and schema-capable endpoints, disable fallback, and require `data_collection: deny` and `zdr: true`. Use a ZDR-only account or guardrail when Safety Retention must be excluded. Record requested and resolved routing when available, input digest, request ID, latency, usage, and outcome. Keep the free-routing mode on its fixed synthetic fixture. Raw utility, lab, and OT records stay in the approved local environment. [Provider routing](https://openrouter.ai/docs/guides/routing/provider-selection) · [Structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs) · [Retention controls](https://openrouter.ai/docs/guides/features/zdr)

Use OpenRouter public benchmarks to shortlist optional presentation routes.
Their units are model or route runs on benchmark tasks, with task quality,
latency and cost measurements. HydroShield's units are frozen review cases
and accepted presentations. Its criteria are blocker fidelity, scope,
citations, latency and cost on approved inputs. Publish local measurements
before selecting a route. Keep dynamic auto routing outside fixed comparisons.
[OpenRouter benchmarks](https://openrouter.ai/benchmarks) ·
[Developer platform](https://openrouter.ai/developers) ·
[OpenAI compatibility](https://openrouter.ai/docs/guides/features/compatibility)

The synthetic smoke CLI also accepts `--fact-order` on a strict pinned route.
Its structured response contains the fixed source ID and one lead enum.
Pydantic rejects extra fields. Local rendering preserves both vetted facts in
either order. The mode gives a narrow comparison against a fixed missing-first
brief before any approved public-evidence trial.
[HydroShield journey](strategy/HYDROSHIELD_JOURNEY.md#model-and-intelligence-assumptions)
