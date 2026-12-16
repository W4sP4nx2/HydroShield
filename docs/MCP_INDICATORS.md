# Read the Hackberry comparison over MCP

To use the review agents from another AI app, see the [agent MCP server](MCP_AGENTS.md) instead.

A reviewer can ask a local MCP client to compare the 2025 Hackberry Bay study across two forecast horizons. The public server exposes a single read-only tool. It requires the [approved v5 study](../tests/fixtures/public/HydroShield-public-study-v5.json). It reads the configured file with a size limit and verifies its digest again on every call. A changed file, another approved version or a missing file returns `UNAVAILABLE` with no previous result.

## Local setup

Use a separate Python 3.12 environment with MCP installed. The public-only transport was exercised with the official Python SDK 1.26.0. The broader server requires the separate [MCP profile](../backend/requirements-mcp.txt). Keep the two environments separate. Set the client's working directory to an empty local folder and supply absolute paths. This avoids accidentally loading project-specific SDK settings.

```sh
root="$HOME/Desktop/HydroShield"
export PYTHONPATH="$root/src"
export HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT="$root/outputs/HydroShield-public-study-v5.json"
python3.12 -m hydroshield.mcp_server --public-only
```

Configure the MCP client to run this command over standard input and output. A terminal alone will wait for a protocol handshake. Pass only the two variables above and the runtime environment needed by Python. Do not pass provider credentials. MCP does not retrieve API keys. This tool performs no network requests, launches no models, and grants no approval or write capability. OpenRouter review selection is a [separate optional workflow](PUBLIC_INDICATOR_PIPELINE.md). The study digest permits a comparison with the dashboard and A2A revision.

## Check the answer

Call `hydroshield_get_upstream_comparison` twice, with `{"horizon_min":30}` and `{"horizon_min":120}`. The result shows the candidate, frozen LoRA and current turbidity under identical monthly quotas within each horizon. Read the full analysis (`outputs/Station-replay/upstream/monthly/README.md`). A 90-minute request must fail validation.

| Horizon | Per method | Candidate | Jumps | False | Current jumps | Current false |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| 30 min | 146 | Bayou Perot level and Davis Pond flow | 11 | 107 | 9 | 104 |
| 120 min | 137 | Bayou Perot level | 11 | 69 | 12 | 64 |

Ten read-only checks for the two tool responses follow. Each question compares both horizons under their respective monthly quotas. Use the order 30 minutes, then 120 minutes for paired results.

```xml
<evaluation>
  <qa_pair><question>How many more reviews did the short horizon use per method?</question><answer>9</answer></qa_pair>
  <qa_pair><question>How many more jumps did the candidate catch than frozen LoRA per horizon?</question><answer>2,4</answer></qa_pair>
  <qa_pair><question>How many additional false reviews did the candidate produce versus current turbidity per horizon?</question><answer>3,5</answer></qa_pair>
  <qa_pair><question>How many jumps did the candidate catch at least 60 minutes ahead per horizon?</question><answer>0,4</answer></qa_pair>
  <qa_pair><question>How many months had zero quota in both horizons?</question><answer>3</answer></qa_pair>
  <qa_pair><question>How many all-rise detections did the candidate lose versus current turbidity per horizon?</question><answer>3,6</answer></qa_pair>
  <qa_pair><question>Which horizon in minutes had a repeat candidate review?</question><answer>120</answer></qa_pair>
  <qa_pair><question>How many more unknown candidate outcomes were there at two hours?</question><answer>2</answer></qa_pair>
  <qa_pair><question>How many of these two candidates improved jump detection versus both controls without increasing false or unknown reviews?</question><answer>0</answer></qa_pair>
  <qa_pair><question>What common human review decision applies at both horizons?</question><answer>REQUEST_INDEPENDENT_REVIEW</answer></qa_pair>
</evaluation>
```

These questions are a verification guide. They do not establish that an LLM answered correctly, that operators agreed with the sensor labels, or that these signals were available in real time.

Run the [stdio verifier](../tests/verify_mcp_upstream.py) with the separate SDK interpreter from the project root. It launches its own child in an empty temporary folder, compares both tool results with the study and the monthly CSV, and checks the ten answers above by arithmetic. It also tests a missing capability by requesting a 90-minute horizon and rejects altered evidence. Saved result (`outputs/Station-replay/HydroShield-v5-mcp-smoke.json`)

```sh
PYTHONDONTWRITEBYTECODE=1 python3.12 tests/verify_mcp_upstream.py
```

## Model selection and authority

| Task | Selected path | Conditions |
| --- | --- | --- |
| Estimate a threshold crossing | Two frozen supervised classifiers with rank-2 LoRA | Compare against current turbidity. A score is a trigger for research review. Only measured observations determine the benchmark. |
| Retrieve the evidence | The read-only MCP tool or the pinned A2A skill | Verify the study version, receipt digest and limits. The tool cannot retrieve keys or make decisions. |
| Choose one gap for a reviewer | Local default or the [bounded OpenRouter trial](../src/hydroshield/cli/review_public_study.py) | The approved request design uses `openai/gpt-4.1-mini` on Azure with strict JSON output, a fixed gap list, one evidence digest and an 80-token output cap. Provider fallback is disabled. Zero data retention and price ceilings are requested. Invalid responses return to a local recommendation. |
| Approve operational action | Separate human workflow | Neither a returned focus nor a completed A2A task grants approval. |

The [OpenRouter quickstart](https://openrouter.ai/docs/quickstart) explains the endpoint. HydroShield applies [provider selection](https://openrouter.ai/docs/guides/routing/provider-selection) and [structured responses](https://openrouter.ai/docs/guides/features/structured-outputs). The selected route is an existing constrained configuration. To change it, compare eligible models on the same fixed questions. Reject a route on a single wrong digest, unapproved provider or unsupported schema. Among routes meeting those checks, compare agreement with independent reviewer choices, tail latency, measured cost and failure rate. No live ranking was run for v5.

Keep `OPENROUTER_API_KEY` in the server environment only if a live review has separate approval. The local fixture and public MCP process need no key. Never put passwords, keys or payment details in a prompt, web bundle, repository, hosted demo or log. Keep a private local secrets file outside version control with owner-only permissions. Publishing source does not isolate a billed service. Require authentication, usage ceilings, monitoring and a shutdown procedure before allowing remote access. The [MCP architecture](https://modelcontextprotocol.io/docs/learn/architecture) describes how a client invokes tools. Credential management remains with the host.

## Infrastructure decision

The [NVIDIA Enterprise AI Factory reference design](https://docs.nvidia.com/ai-enterprise/ai-factory/start-here/overview) provides a way to review the data, model, runtime and operating responsibilities. HydroShield currently uses a local archive with source hashes, separately controlled training experiments, pinned research receipts, and a gated ONNX service. The next constraint is representative high-flow data and trustworthy arrival times. Hardware procurement would leave that gap open. Revisit shared GPU scheduling only with measured training contention or a missed throughput target. Require version compatibility, workload isolation, rollback and a named release owner before a hosted pilot.
