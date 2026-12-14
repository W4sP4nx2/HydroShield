# Agentic AI, RAG and MCP source register

Status: thesis design register, 2026-12-01

This register supports architecture and evaluation choices. It does not prove
that HydroShield agents are safe, useful or accepted by a water utility. Each
claim still needs repository tests and, later, authorized field evidence.

| Source | Type | HydroShield use | Claim boundary |
| --- | --- | --- | --- |
| [Pydantic `BaseModel` documentation](https://pydantic.dev/docs/validation/latest/api/pydantic/base_model/) | Official library documentation | Strict validation and serialization for reviewer, graph, run-receipt and API payloads | Schema conformance does not prove that model-generated content is true |
| OpenAI, [*A practical guide to building agents*](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/) | Official engineering guide | Distinguishes dynamic agent control from ordinary workflows and motivates bounded tools, orchestration and guardrails | Product guidance is not HydroShield safety, usefulness or field evidence; the current fixed graph is a workflow, not a free-form agent |
| LangChain, [*Workflows and agents*](https://docs.langchain.com/oss/python/langgraph/workflows-agents) | Official framework documentation | Supports the deliberate choice of predetermined graph paths, fan-out/fan-in and human interrupt over dynamic tool selection | Framework capability does not establish an advantage over direct typed Python |
| Google, [Gemini structured-output documentation](https://aistudio.google.com/docs/structured-output) | Official provider documentation | JSON Schema/Pydantic-constrained aggregate advisory output | Predictable structure does not establish factual correctness or grant approval authority |
| [Model Context Protocol documentation](https://modelcontextprotocol.io/llms-full.txt) | Official specification documentation | Tool/resource concepts, local transport and security guidance | Does not certify this implementation |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | Official SDK | Python v2 server implementation and typed tools | Dependency availability is not runtime validation |
| [A Survey on Large Language Model based Autonomous Agents](https://arxiv.org/abs/2308.11432) | Research survey | Agent components and evaluation taxonomy | Broad survey, not water evidence |
| [AI Agent Index](https://arxiv.org/abs/2502.01635) | Research index | Transparency and capability-risk documentation | Does not rank HydroShield |
| [Infrastructure for AI Agents](https://arxiv.org/abs/2501.10114) | Research paper | Isolation, observability and lifecycle design | Architecture rationale only |
| [Survey on Evaluation of LLM-based Agents](https://arxiv.org/abs/2503.16416) | Research survey | Separate capability, safety, robustness and efficiency measures | Does not supply HydroShield thresholds |
| [Automated Design of Agentic Systems](https://arxiv.org/abs/2408.08435) | Research paper | Explains why agent architecture is itself an experimental variable | No autonomous search is authorized here |
| [Paper2Agent](https://www.nature.com/articles/s41586-026-11044-y) | Peer-reviewed article | Example of exposing research artifacts through agent interfaces | Scientific-tool access is not utility approval |
| [LangGraph architecture](https://arxiv.org/abs/2412.03801) | Research paper | Optional state-machine comparison | LangGraph is not the canonical runtime |
| [LangGraph-based multi-agent systems](https://arxiv.org/abs/2502.18465) | Research paper | Research comparison for coordination patterns | Multi-agent complexity is not justified for the MVP |
| [Managing multi-agent teams](https://github.com/W4sP4nx2/Managing-Multi-Agent-Teams) | Teaching repository | Deterministic fixtures and test organization | No live-LLM, production or water-domain evidence |
| [MCP security analysis](https://arxiv.org/abs/2503.23278) | Security research | Tool poisoning, confused-deputy and permission risks | Threat input, not proof of mitigation |
| [MCP security analysis](https://arxiv.org/abs/2601.17549) | Security research | Authentication and authorization risk review | Requires local verification |
| [MCP design patterns](https://arxiv.org/abs/2606.30317) | Research preprint | Interface and deployment pattern comparison | Pattern catalogue only |
| [MCP ecosystem analysis](https://arxiv.org/abs/2603.13417) | Research preprint | Ecosystem-level interoperability and risk context | No dependency-selection authority |
| [Agents in critical systems](https://arxiv.org/abs/2607.18548) | Research preprint | Supports fail-closed boundaries and human authority | Does not establish water-sector safety |
| [Safe agents](https://arxiv.org/abs/2601.06223) | Research preprint | Safety evaluation dimensions | No field guarantee |
| Labelbox, [*What is Model Distillation?*](https://labelbox.com/guides/model-distillation/) | Practitioner guide | Plain-language teacher, transferred knowledge, student and distillation-objective structure | Explanatory only; the thesis equation and method remain grounded in Hinton, Vinyals and Dean |
| [Distilling the Knowledge in a Neural Network](https://arxiv.org/abs/1503.02531) | Research paper | Defines teacher-student soft-target distillation and temperature scaling | Supports the equation and terminology only; HydroShield has not run distillation |
| [Pinned SegFormer-B0 model card](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512) and [Hugging Face Datasets documentation](https://huggingface.co/docs/datasets/index) | Distribution-platform documentation | Records the ADE20K starting point and data-loading capabilities | The model page reports `License: other` and a Hugging Face-authored card; loading convenience is not source authorization, provenance or target relevance |

## Applied literature position

The literature supports a narrow conclusion: tool-using agents require explicit
capability boundaries, authorization, traceability and multidimensional
evaluation. It does not support adding an agent merely because MCP or
LangGraph is available. HydroShield therefore keeps direct typed orchestration
as the baseline and tests any framework or model against the same frozen
fixtures. Deterministic invariants own access and safety. Human authorities own
approval and every public-health or operational decision.

## Citation rule

The thesis may cite these sources for agent definitions, patterns, reported
risks and evaluation methods. It must not cite them as evidence of HydroShield
performance, target-user demand, regulatory compliance or climate benefit.
