# HydroShield local A2A contract

The local Edge API publishes an Agent Card for its read-only research
evidence service. The card advertises two default skills and an HTTP+JSON interface.
Configuring the public indicator receipt adds a third skill and changes the
service card version from 1.0.0 to 1.1.0. The optional shared comparison adds a fourth skill with card version 1.2.0. All three cards use protocol version 1.0.
The local adapter implements discovery and synchronous SendMessage from A2A
1.0. It returns a direct message. Streaming, push notifications and extended
cards are disabled. Production transport and generic task-lifecycle
interoperability remain outside this contract.
[A2A v1.0.1 specification](https://a2a-protocol.org/v1.0.1/specification/)

The integrated dashboard's **Technical settings → Agent contracts** page
shows this discovery card alongside the synthetic routing review card.
The routing card uses the demo browser session for its case review. Open
the page or select **Check agent cards** to verify both endpoints. Each
card shows its UTC check time, media types, access requirement and
advertised skill IDs. If a check fails, the affected card clears its
previously displayed details. Skill execution follows its own readiness
and review requirements. [Routing review rehearsal](INTAKE_REHEARSAL.md)

| Skill ID | Result | Prerequisite |
| --- | --- | --- |
| `vision-readiness` | Release ID, vision serving status and current blockers | Enabled vision checks the approved ONNX graph with a generated tensor at startup. If the process has loaded the verified graph and its file goes missing, the skill still reports that session as ready and adds `restart_blockers`. |
| `public-satellite-context` | Historical public satellite evidence receipt, observation window, source identifiers, claim limits and recorded research review decision | The configured receipt path and SHA-256 must match. Missing or changed evidence returns HTTP 503. |
| `public-indicators` | Historical research indicators, formatter audit, evidence digest and local review focus. Version 5 includes USGS comparisons, simulated delays and upstream findings | Configure the pinned offline packet. Missing, modified and unrecognized packets return HTTP 503. |

Discovery is available at `/.well-known/agent-card.json` on the standalone
Edge API and the integrated demo when `--edge-api` is enabled. The integrated
card points to `/edge/a2a/v1`. The mounted API also serves the card under
`/edge/.well-known/agent-card.json`. Discovery and requests are bound to local
loopback. The card carries no credentials. When the Edge runtime has a credential
registry or legacy token configured, invocation requires the existing
`system:read` permission and the card advertises bearer authentication.
Responses use `Cache-Control: no-store` so clients see the current contract
and release status.

The vision skill and `GET /v1/vision/readiness` share the same readiness
result. `model_configured` is true if the model file is present or the
process already has a model session. It does not by itself imply readiness.
`/health` also reports `model_artifact_present`. If the file disappears
after a signed model has loaded, `ARTIFACT_MISSING:vision_model` in
`restart_blockers` means the active graph is still serving and a new
process cannot load that release until the exact approved file is restored.

Use the interface URL from discovery and append `/message:send`. The request
accepts one `ROLE_USER` message with a single text skill ID. A successful
response returns `message.parts[0].data` with media type `application/json`.

```bash
curl --fail-with-body http://127.0.0.1:8765/.well-known/agent-card.json

curl --fail-with-body http://127.0.0.1:8765/edge/a2a/v1/message:send \
  -H 'A2A-Version: 1.0' \
  -H 'Content-Type: application/a2a+json' \
  --data '{"message":{"messageId":"check-vision-1","role":"ROLE_USER","parts":[{"text":"vision-readiness"}]}}'
```

To exercise the satellite skill, start the existing demo command with
`HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT=configs/public_satellite_context.json`
and `HYDROSHIELD_PUBLIC_SATELLITE_SHA256=2cd08885620f5c8c844e143b0bcb36683c1b6466018666bc43180899aca7ac46`.
Send `public-satellite-context` as the skill ID. The adapter uses the same
hash validation and schema as `GET /v1/research/satellite-context`. It accepts
no caller-provided filesystem path, remote file, task or write instruction.

## Public indicators

Set `HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json`
when starting the integrated demo with `--edge-api`. In **Technical settings →
Agent contracts**, check for `public-indicators` on the research card. Send
`public-indicators` as the single text part at the advertised message endpoint.
When the setting is absent, discovery omits the skill and direct requests for it
return HTTP 503. A configured path advertises the skill. Each authorized request
rechecks the file against the approved revision selected at startup.

To enable the shared limit, start the [integrated server](INTAKE_REHEARSAL.md#build-and-inspect-the-product) with the v5 receipt and set `HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json` on that process. Send `shared-review` over the same authenticated interface. The skill returns 240 aggregate metric rows and the study identifiers. The dashboard separately embeds the exploratory upstream comparison. The server rechecks the parent, summary and metrics on invocation. Changed evidence fails closed. Agent Card tags describe startup identity. Restart after a deliberate revision. Add `--shared-summary outputs/Station-replay/shared/summary.json` alongside the indicator receipt in the SDK check below. Wire result (`outputs/Station-replay/shared/a2a-smoke.json`) · Three-minute profile (`outputs/Station-replay/shared/profile.json`)

The [version 5 packet](../tests/fixtures/public/HydroShield-public-study-v5.json) adds `review_timing` for two stations, four workload rules and seven simulated delays, plus a separate summary of the Hackberry Bay upstream study. These results are historical. Read the timing analysis (`outputs/Station-replay/delay/README.md`) · SDK check (`outputs/Station-replay/HydroShield-v5-a2a-smoke.json`) · Local concurrency check (`outputs/Station-replay/HydroShield-v5-a2a-load.json`)

The public indicator skill advertises `schema_version`, `evidence_sha256` and `receipt_sha256` in its tags. **Matches dashboard v5** means the three startup values match the embedded study. A later file change, even to a different approved version, returns HTTP 503 on invocation. Discovery keeps the startup values. Restore the original bytes for recovery, or restart with a newly approved study and its corresponding dashboard. An invalid file at startup advertises `receipt_unavailable` and requires a restart after repair.

The [version 4 packet](../tests/fixtures/public/HydroShield-public-study-v4.json) adds a second frozen-model evaluation at Hackberry Bay and a SHA-256 digest of the two historical timelines. The browser embeds the checked timelines locally. A2A returns the summary without the raw series or the latest publisher observation. The skill ID and request are unchanged. SDK check (`outputs/Station-replay/HydroShield-v4-a2a-smoke.json`) · Local concurrency check (`outputs/Station-replay/HydroShield-v4-a2a-load.json`)

The [version 3 packet](../tests/fixtures/public/HydroShield-public-study-v3.json) adds the historical USGS first-crossing forecasts, review counts, study digest and release limits. The service still reads one exact offline snapshot. The A2A protocol, message and skill ID are unchanged. The SDK check (`outputs/HydroShield-rise-a2a-smoke.json`) compares the entire decoded packet. Comparison and replay (`outputs/HydroShield-rise-study.md`)

The [version 2 packet](../tests/fixtures/public/HydroShield-public-study.json) adds native archive replay, a field-only Lake Erie classifier and two Queensland buoy forecast evaluations. The official SDK matched the full packet over loopback. SDK receipt (`outputs/HydroShield-study-a2a-smoke.json`)

The [version 1 packet](../tests/fixtures/public/HydroShield-public-indicators.json) combines
three separate studies for review. Its `dataset_alignment` is `INDEPENDENT_SCOPES`,
the observation formatter is `RESEARCH_ONLY`, and the decision is
`REQUEST_INDEPENDENT_REVIEW`. The `LOCAL_DEFAULT` focus records
`network_called=false`. The request reads the historical receipt locally.
The [research replay](PUBLIC_INDICATOR_PIPELINE.md) exercises inference and
the OpenRouter response fixture separately. Replacing the configured file
with that fixture result triggers the integrity check.

## Synthetic routing review

The routing Agent Card at
`/demo/routing-review/a2a/.well-known/agent-card.json` advertises
`reconcile-missed-route`. Start a demo session with `GET /` and send the
session cookie and same-origin header with `POST /message:send` at the
advertised interface. Send one JSON part with the registered synthetic case
ID, cohort digest and evidence digest. The case must have an independently
adjudicated missed route in the fixture.

Send exactly one `A2A-Version: 1.0` header on both the routing task creation and lookup requests. Both operations return `Cache-Control: no-store` and typed errors for rejected requests.

The request may include the A2A client configuration. The reviewer accepts
`application/json` and completes the finding at task creation. Either
`returnImmediately` value therefore returns a completed task. The result
has one JSON finding and no message history. Unsupported media and push
notification settings receive typed A2A errors.

`GET /tasks/{id}` returns that task for the browser session that created it.
The completed state refers to the agent's finding. The proposal waits for
separate human approval before the demo can record it.

## Independent client test

The smoke script compares the decoded A2A vision result with
`GET /edge/v1/vision/readiness`. Its default expectation is the missing-release
hold. Use `--expected-readiness` with a fixture expectation JSON when exercising
a different signed release. This checks the exact blocker and evidence basis
alongside protocol decoding.

The official Python A2A SDK 1.1.3 resolved the integrated card over TCP loopback
and decoded both skills as direct agent messages. The response contained the
expected vision hold and matched the pinned satellite receipt. The SDK raised
`VersionNotSupportedError` for a 0.3 request. Raw wire checks covered all
seven disabled-capability routes. Streaming, subscription and the extended
card return `UNSUPPORTED_OPERATION`. The four push configuration operations
return `PUSH_NOTIFICATION_NOT_SUPPORTED`. Invocation uses the same loopback,
authorization and version checks. Verification receipt (`outputs/A2A_CLIENT_QA_2026-12-10.json`)

A follow-up SDK 1.1.3 run checked exact REST parity for a signed generated
READY release and a signed incompatible ONNX release. The READY result bound
the same signed manifest digest. The incompatible release returned
`VISION_RUNTIME_NOT_READY`. The service tests also cover an approved-device
mismatch as an A2A hold before inference starts.
Signed release retest (`outputs/A2A_SIGNED_VISION_QA_2026-12-11.json`)

The SDK previously received HTTP 422 from the routing reviewer because
its default output negotiation added a `configuration` object. Over
TCP loopback, the updated test discovers both cards, sends an SDK request
that creates a routing task, and retrieves the same task. A second
session receives `TaskNotFoundError`. The initial session's review stays
at `AWAITING_HUMAN_APPROVAL` with zero recorded audits.
Routing interoperability receipt (`outputs/A2A_ROUTING_SDK_QA_2026-12-11.json`)

The indicator check used the official Python A2A SDK 1.1.3 over TCP loopback.
An anonymous request first returned HTTP 401. With a disposable bearer, the
SDK decoded the complete v5 packet (`outputs/Station-replay/HydroShield-v5-a2a-smoke.json`) and matched its startup tags and returned fields against the local JSON. The check also reproduced vision and satellite parity, version
rejection, all seven disabled operations and routing task isolation.

Run the server and client in one shell from the project directory. The test
token is generated for this run and the temporary environment keeps the SDK
separate from the Edge runtime.

```sh
(
set -eu
a2a_state=$(mktemp -d)
uv venv --python 3.12 "$a2a_state/client"
uv pip install --python "$a2a_state/client/bin/python" 'a2a-sdk==1.1.3'
a2a_test_token=$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(24))')
env -u HYDROSHIELD_TOKEN_REGISTRY_PATH HYDROSHIELD_API_TOKEN="$a2a_test_token" \
  PYTHONPATH=src:. HYDROSHIELD_QDRANT_PATH="$a2a_state/qdrant" \
  HYDROSHIELD_RELEASE_BUNDLE_PATH="$a2a_state/missing-release" \
  HYDROSHIELD_PUBLIC_SATELLITE_RECEIPT=configs/public_satellite_context.json \
  HYDROSHIELD_PUBLIC_SATELLITE_SHA256=2cd08885620f5c8c844e143b0bcb36683c1b6466018666bc43180899aca7ac46 \
  HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=outputs/HydroShield-public-study-v5.json \
  HYDROSHIELD_SHARED_REVIEW_SUMMARY=outputs/Station-replay/shared/summary.json \
  .venv/bin/python -m backend.intake_demo --port 18765 --state "$a2a_state/intake.sqlite3" --edge-api &
a2a_server_pid=$!
trap 'kill "$a2a_server_pid" 2>/dev/null || true' EXIT
curl --fail --silent --show-error --retry 8 --retry-delay 1 --retry-connrefused \
  --output /dev/null http://127.0.0.1:18765/.well-known/agent-card.json
kill -0 "$a2a_server_pid"
HYDROSHIELD_A2A_TEST_TOKEN="$a2a_test_token" \
  "$a2a_state/client/bin/python" tests/run_a2a_client_smoke.py \
  http://127.0.0.1:18765 configs/public_satellite_context.json \
  --indicator-receipt outputs/HydroShield-public-study-v5.json \
  --shared-summary outputs/Station-replay/shared/summary.json --demo-bearer
)
```

## Inference scope

Both `/v1/vision/analyze` and `/analyze` require a capture entry in the
active signed release. The vision-readiness skill reports a hold if required
capture or target-site evidence is missing. A ready result includes its evidence
basis, `target_site` or `synthetic_fixture`. Generated rehearsal requires local
opt-in. [Vision release contract](DATA_MODEL_SERVICE_READINESS.md#release-contents)

An authorized analysis can return HTTP 503 with `VISION_INFERENCE_BUSY` and
`Retry-After: 1` when all inference slots are occupied. The caller can keep
the capture pending and retry it with bounded backoff. The readiness skill
reports startup and release compatibility. [Vision inference capacity](DATA_MODEL_SERVICE_READINESS.md#vision-inference-capacity)

## Review agents

The review agents under `/agents/{agent}` are a separate service. Their cards, messages, tasks and artifacts carry the fields of A2A 1.0.
[test_a2a_format.py](../tests/test_a2a_format.py) checks them against [a schema](../configs/a2a/v1-objects.schema.json) written from the
specification's required fields. The project's own JSON Schema is marked non-normative and lists no required fields.
The official client has not been run against this service.

| A2A 1.0 | Review agents | Status |
| --- | --- | --- |
| Agent card fields | Every required field, no unknown field | Matches |
| Well-known path | One card under each agent's own address, such as `/agents/triage/.well-known/agent-card.json` | Differs. The specification describes one path at the root of a domain, so a client needs the direct address |
| Message and parts | `messageId`, `role`, text and data parts with `mediaType`, no `kind` | Matches |
| Context and task | The case is the `contextId`. The run is the task `id` | Matches |
| Task states | `TASK_STATE_INPUT_REQUIRED` until a person decides, then `TASK_STATE_COMPLETED` | Matches |
| Artifacts | `ReviewResult` and `HandoffRecord` | Matches |
| Operations | Send a message, get a task, and a refusal to cancel | Partly. There is no task list |
| Streaming, push, extended card | Off, and the card says so | Optional |
| Binding | HTTP+JSON only, no JSON-RPC or gRPC | One binding is enough |
| Errors | `google.rpc.Status` with a reason, as in section 11.6 | Matches. Other examples in the specification use `application/problem+json` |

The data format is A2A 1.0 compatible. The service is A2A-shaped, because it has no task list.

Run the A2A and inference scope regression checks with
`PYTHONPATH=src:. python -m pytest -q tests/test_a2a.py tests/test_routing_demo.py tests/test_edge_api.py`.
