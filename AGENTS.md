# HydroShield Project Rules

## Language
- Read [spec.md](spec.md) first. It says what HydroShield is building and what it must never do.
- Python 3.12+ with TypeScript support for full-stack development
- Dependencies managed via `uv` and `pip`

## Test Command
```bash
uv run --no-sync python -m hydroshield.cli.prepare_demo
uv run --no-sync pytest -q
npm --prefix frontend test
npm --prefix frontend/terminal run check
npm --prefix frontend/terminal test
```

## Scope
- Keep implementation edits inside `src/`, `backend/`, `frontend/`, `scripts/`,
  `deploy/`, `tests/`, `docs/`, and `configs/`. Root documentation edits are
  limited to `README.md`, `DIAGRAMS.md`, `spec.md` and `AGENTS.md` when the task requires navigation, diagrams, or rules.
- The [review terminal](frontend/terminal/README.md) may send a fixed synthetic case only with explicit `--advise`. Keep the product demo on one API route. Install terminal dependencies with `npm --prefix frontend/terminal ci --ignore-scripts` before testing.
- Store local credentials in the ignored source-workspace `.env` with mode
  `0600`. Keep credentials out of HydroShield-data and Colab archives. Never
  inspect or print dotenv contents. Load this file into the calling process
  and read the optional review keys from `GEMINI_API_KEY` and `OPENROUTER_API_KEY`.
  `backend/agents/settings.py` does this and shows names only.
  When tracing is approved, use `LANGSMITH_CODEX_API_KEY`.
  Keep tracing settings and routing metadata in `~/.codex/langsmith.json`.
- Never hardcode secrets, tokens, or credentials in source code
- Read service credentials from the environment of the server process. Keep credentials out of browser bundles.

## Safety limits
- Never add a way for an agent or a role to release a hold.
- Never state that water is safe, contaminated or compliant. Results are risk signals that people and a laboratory must confirm.
- Keep AI provider calls in `backend/agents/`, never in `backend/app/` or training.
- Ask before deleting any file. Move it to a dated folder under `tmp/` if unsure.
- Don't commit, edit or delete files that another tool left in the folder.

## Security Requirements (AuraKit)
1. **No hardcoded secrets** - All credentials must be environmental
2. **No localStorage JWT storage** - Use httpOnly cookies instead
3. **No SQL string injection** - Only use parameterized queries or ORM methods
4. **No eval/exec with user input** - Sanitize all inputs before execution
5. **Keep dotenv files out of Git** - Preserve the existing `.env` ignore rule.

## Code Quality Standards
- Components/functions exceeding 250 lines must be refactored into separate files
- Replace `any` type (TypeScript) with `unknown` + type narrowing
- All promises must have explicit catch handlers or return void
- Remove console.log from production-ready code
- Run `npm audit` to fix high-severity dependency vulnerabilities

## Project Structure
```
HydroShield/
├── README.md            # Start page and canonical navigation
├── AGENTS.md            # Agent rules (this file)
├── spec.md              # What is being built, with links
├── .env.example         # Names of keys and settings, without values
├── DIAGRAMS.md          # Accessible architecture and lifecycle figures
├── backend/app/api/     # Route modules and shared scope checks
├── backend/app/rag/     # Local Qdrant, citation checks and optional Ollama
├── configs/             # Contracts and controlled experiment decisions
├── src/hydroshield/     # Domain, models, agents, evaluation and pipelines
├── tests/               # Deterministic contract and failure-path tests
├── docs/
│   ├── ADR-*.md         # Accepted architectural decisions
│   ├── DATA_*.md        # Data request and execution guidance
│   ├── content/          # Thesis claim and chapter map
│   ├── notebooks/       # Thin notebook orchestration only
│   ├── research/        # Thesis sources and generated papers
│   ├── strategy/        # North Star, agent strategy and design review
│   └── thesis_ops/      # Future study protocols and evidence operations
├── tests/fixtures/      # Allowlisted public and synthetic test inputs
├── logs/, runs/         # Local logs and test reports, never committed
└── artifacts/           # Generated outputs; promotion remains controlled
```

## Navigation and documentation rules

- Link every new canonical document from `README.md` or an existing local index.
- Put accepted decisions in `docs/ADR-*.md`; do not bury architecture choices
  in a notebook.
- Put source authority and evidence-use decisions in
  `docs/research/RESEARCH_SOURCES.md`.
- Put chapter/claim mapping in `docs/content/`, future study protocols in
  `docs/thesis_ops/`, and decision strategy in `docs/strategy/`. Do not copy a
  full source register or protocol into all three folders.
- Give every complex diagram a short alternative, Mermaid `accTitle` and
  `accDescr`, plus a nearby structured long description following W3C guidance.
- Keep real utility data, real manifests, authorization receipts and source
  dictionaries outside Git in an approved controlled location.
- Before adding an external benchmark, compare its target, unit of analysis,
  inputs, outputs and metrics with the HydroShield research question and record
  the decision in an ADR. ClimateBench v2 is a method reference, not the active
  HydroShield product benchmark.
- Follow `docs/DATA_ENGINEERING_NEXT_STEPS.md` and stop on failed authority,
  provenance, semantic, denominator or safety gates instead of expanding model
  complexity.

## Working Guidelines
- Do not initialize, attach, commit or publish a Git repository unless the
  project owner selects the approved remote and asks for that action. Until
  then, source-control-dependent release gates must remain blocked.
- Never commit generated or sensitive files
- Write logs to `logs/` and test reports to `runs/`. Git ignores both. Anything you copy out of them to commit must pass `scripts/check_secrets.sh`.
- Turn on the commit check once with `git config core.hooksPath .githooks`.
- Always verify .env is in `.gitignore` before committing
- Apply AuraKit 6-layer security when running /aura command
- Use worktree isolation after an approved Git repository exists. Before that,
  make small reviewed edits and preserve generated data outside the source tree.

## Engineering and thesis team structure

One person may hold several roles during the dissertation, but an individual
must not independently create evidence, approve it and release its claim.

| Role | Owns | Cannot approve alone |
| --- | --- | --- |
| Product and thesis owner | Research question, scope, customer interviews and final dissertation wording | Utility authorization, safety authority or measured field effect |
| Climate-evidence lead | NASA/Copernicus source meaning, event specification and evidence coverage | Operational warning or drinking-water conclusion |
| Data steward | Rights, provenance, schemas, retention and controlled external data workspace | Model performance or customer value |
| Data/ML engineer | Deterministic calculations, grouped evaluation, model code and reproducible receipts | Promotion of their own candidate |
| Agentic-review engineer | Optional Gemini critic and OpenRouter presentation evaluation, tool policy and trajectory evaluation | Training, publication or operational action |
| Security and governance reviewer | Access, data separation, threat review and stop rules | Scientific accuracy outside the reviewed evidence |
| Independent evidence reviewer | Reproduces source, calculation and claim-boundary checks | Changes the evidence after seeing the desired result |
| Human release owner | Accepts or rejects one exact revision and evidence manifest | A different revision, missing authorization or unsupported public claim |
| Future utility study owner | Participant protection, baseline, workload budget and study stop decision | Public-dashboard expansion or unapproved data reuse |

Handoffs must name the artifact revision, evidence manifest hash, allowed next
action, unresolved blockers and receiving owner. A role label inside one Python
process is not organizational independence.

## HydroShield model and system work

Build an auditable, read-only evidence workflow first. The current product is a
public-satellite executive research view using NASA GPM and Copernicus
Sentinel-1/2 context under ADR-005. It reports evidence coverage, missing layers,
assumptions and claim limits for a governance or investment decision. It is not
an operator product, warning service or contamination detector. Any future
utility workflow is a separate authorised system. Duty operators would retain
case and operational authority, and a designated release owner would authorize
publication against one recorded revision.

- **Public research milestone.** Complete a traceable public event-layer
  package and test whether a named executive role has a current research
  funding, review or stop decision. The Itajaí/Blumenau package contains
  processed Sentinel-1/2 pixels and one verified IMERG native cell with
  48 half-hour observations. Preserve source dates, coverage and grid resolution.
  Review event labels and the executive workflow before extending claims. Use the
  [current readiness walkthrough](docs/DATA_MODEL_SERVICE_READINESS.md).
- **Active supervised training phase (2026-12-05).** The data workspace, `~/Desktop/HydroShield-data`,
  stores the 1,325 audited MaSTr1325 pairs, review evidence and run inputs. The
  next gate is accountable human review of 22 duplicate groups covering
  63 frames. Refreeze the accepted manifest and data ZIP, then verify the
  exact project, data and authorization hashes together on Colab CUDA. The
  direct MaSTr trainer also verifies the refreeze. Run smoke, then ten-image
  overfit (finite nonzero gradients and water IoU ≥0.95), calibration-based
  checkpoint selection, ONNX parity and artifact lock, then locked test
  diagnostics and named-device benchmarking. Preserve the exploratory claim
  ceiling and noncommercial terms. The T4 check proves availability. The
  controlled gradient run awaits signed duplicate review and refreeze.
  The external partial CPU checkpoint and its ONNX export are on HOLD.
  [Duplicate review](docs/MASTR1325_DUPLICATE_REVIEW_GATE.md) ·
  [Colab runbook](docs/COLAB_GPU_SEGMENTATION_RUNBOOK.md) ·
  [Vision decision](docs/ADR-012-VISION-MODEL-AND-MULTISTAGE-PIPELINE.md).
- **Research evidence boundaries.** Train the first SegFormer-B0 baseline on
  reviewed MaSTr1325 RGB and masks with `0/2 → 0`, `1 → 1` and
  `4/255 → 255` (ignore). Keep satellite, water/wastewater measurements,
  laboratory evidence, defensive OT telemetry and policy in separate
  contracts. BATADAL and OT text artifacts are present. Keep any defensive
  detection claim tied to an authorized, evaluated run. Report fixture,
  exploratory and target results with their own metrics and claim limits.
- **Future utility track.** Customer discovery may document a recent decision
  and workaround. Utility intake, field testing and shadow review require
  separate authorization. Contamination evidence comes from qualified
  sampling and laboratory interpretation. Public warnings, operational
  alerts and plant commands are outside the research scope.
- **Deployment boundary.** Keep the FastAPI package under `backend/app/` free of PyTorch, Transformers and agent orchestration. Use the deployment profiles in ADR-011 instead of treating an 8 GB Mac as a universal product requirement. Every accepted profile names device/service class, workload, latency, memory, security, recovery and measured results. The frontend consumes the API and displays reviews when an operator workflow is needed.
- **Evidence.** Keep utility policy, model/dataset lineage, telemetry labels and segmentation ground truth distinct. Require grouped holdouts, finite gradient checks, target-site evaluation and ONNX parity before promoting a model. Keep quality targets and measured results visibly distinct.
- **Agent roles and gate effects.** Direct typed Python owns source-control,
  data, equation, leakage, model-risk and capability checks. Keep the fixed
  LangGraph review as the first-choice orchestration comparison, with strict,
  revision-bound Pydantic receipts and a fail-closed reducer. Google ADK is
  an isolated, model-free research arm. Run its six-node fan-out and shared
  reducer on the frozen fixtures with `hydroshield.cli.compare_review_frameworks`.
  Use the [replay pins](docs/notebooks/requirements-agents.txt) for that worker
  and a separate environment for the native Gemini advisory SDK.
  A separate optional lifecycle
  graph may run the supervised CLI after exact human approval and must stop
  before export and evaluation on training failure. Gemini's native no-tools
  critic receives approved aggregates only. It may add `HOLD` or `ESCALATE`.
  `NO_NEW_BLOCKER` preserves the deterministic gate. Use Gemini Decisions only
  as a separately evaluated shadow arm. Compare blocker recall and false
  blockers, citation validity, unauthorized actions, latency and cost on
  independently adjudicated evidence. Keep cloud and developer tools out of
  training and FastAPI. The local MCP worker may read, propose one bounded
  record and commit an exact separately approved digest. A person owns approval
  and release. [Provider and gate decision](docs/ADR-013-ADVISORY-PROVIDERS-AND-TRAINING-GATES.md).
- **Synthetic data handoff.** Run the
  [synthetic data replay](docs/SYNTHETIC_DATA_REPLAY.md) before changing
  a reviewer, source schema or orchestration dependency. Freeze the expected
  schedule, validate normalized fixture data with Pydantic, and derive
  source, split and equation receipts before the six reviewers execute.
  Both engines must agree and return only `FIXTURE_PASS` or `HOLD`.
  Keep the synthetic IoT packet out of the camera manifest and real service.
  Use Gemini CLI (`gemini`) as optional developer tooling and `gemini-api`
  for explicit shell API smoke tests. Both stay outside pipeline execution.
- **Demo surfaces.** Keep three primary destinations. Indicators shows
  water, passive OT, public satellite and pilot evidence. Human controls
  owns case review, simulated handoff and the NIST profile. Technical settings
  holds the AI key and roles, system overview, agentic actions, duplicate review
  and the API playground, which also holds demo credentials and usage. Give each
  feature one place, and put developer detail under a closed "For developers" line. Keep provider keys and raw records server-side. See the
  [product requirements](docs/HYDROSHIELD_PRODUCT_REQUIREMENTS.md).
- **RAG and optional formatting.** Use the existing local Qdrant path and
  release-bound policy authority. Apply exact scope and effective-date gates
  before vector ranking. The explicit [OpenRouter smoke command](docs/DATA_MODEL_SERVICE_READINESS.md#scoped-retrieval-caching-and-openrouter)
  sends only a fixed synthetic packet. Keep provider calls outside FastAPI
  and training. Cloud formatting for real data requires separate review. Store successful,
  citation-validated translations and summaries only under keys binding the
  source, scope, language, policy/index revision, model/provider and prompt
  version. The local research presentation cache rechecks Qdrant scope and
  citations on hits. Keep raw utility and OT records in the approved local
  environment. [RAG integration](docs/NATIVE_RAG_INTEGRATION.md).
- **Executive-agent research boundary.** The executive comparison sandbox is
  also disabled by default and dry-run only. It may observe one frozen aggregate
  public-evidence receipt and propose `STOP`, `CONTINUE_RESEARCH`,
  `FUND_FURTHER_VALIDATION` or `REQUEST_INDEPENDENT_REVIEW`. Deterministic
  checks set the minimum safety level; Gemini or loopback Ollama may preserve or
  strengthen it but never weaken it. Do not request or store private
  chain-of-thought. Store only the structured proposal, citations, concise
  rationale, validation trace and `external_state_changed=false` receipt.

Use the [system construction guide](docs/SYSTEM_CONSTRUCTION.md), [accessible diagrams](DIAGRAMS.md) and [maths reference](docs/MATHS.md) together. The existing Python CLI and FastAPI contracts are the source of truth for current behavior. Planned capabilities are described in the implementation plan.
