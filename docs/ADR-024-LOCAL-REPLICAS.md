# ADR-024 · Local replicas and background jobs

Accepted for an isolated local trial on 20 December 2026. The [design brief](plans/HydroShield-replica-routing.md) describes the longer-term Vercel and Railway architecture. This trial changes no hosted service or existing demo records.

## Walk through the trial

1. Open [System overview](http://localhost:8870/#system) and wait for two replicas and three workers. The service count comes from readiness checks. Traffic numbers cover the last minute. A worker is reported offline after its heartbeat expires.
2. Sign in as **Water-quality analyst**. In [Plugins](http://localhost:8870/#plugins), choose **Connect** and **Test** on Earthdata, Open-Meteo Flood or Water Quality Portal. Reload the page, then choose **Disconnect**. Only the three fixed public sample queries are supported.
3. In **System overview**, try **Run replay**, **Analyze SAT-01** and **Upload 8 MiB sample**. The last button generates an approved anonymous batch in the browser. It does not open personal files. A trace identifies each job. SAT-01 stays on hold.
4. In [the intake rehearsal](http://localhost:8870/intake-rehearsal), sign in as **Operator**, review INTAKE-01 and acknowledge it with a demo alias. Close the tab. Return with the same browser and check the receipt. The alert follows the database commit. A **Supervisor** can approve a simulated referral. INTAKE-02 stays held.
5. In **Technical settings**, compare LangGraph and Google ADK on INTAKE-02 using the fixed rules. Each completed review waits for a human decision. A supervisor can inspect **Recent requests** and the event log. A repeated, identical decision returns the original receipt. A conflicting decision fails.
6. Return to [the original single-process demo](http://localhost:8765/) at any time. The trial uses separate browser cookies.

[View the plugin checks](plans/HydroShield-MCP-verification.png) · [See the system under load](plans/HydroShield-services-verification.png) · [See the mobile layout](plans/HydroShield-mobile-verification.png)

## Run or verify from a checkout

Use Python 3.12 with the existing demo and test dependencies, the pinned Rust toolchain, Docker Compose and the checked satellite model folder under `~/Desktop/HydroShield-data/models`. The trial needs psycopg, redis and cryptography in the Python environment. It uses the existing synthetic edge release. If absent, the launcher creates it from the repository fixtures.

```sh
uv run --no-sync python -m hydroshield.cli.prepare_demo
uv run --no-sync python scripts/build_replay.py
docker pull postgres:18-alpine
docker pull redis:7.4-alpine
uv run --no-sync python -m backend.cluster.local
```

Both images were already present for the recorded trial. The launcher only uses local images. The dashboard builder preserves changed files. Move older generated HTML into a dated backup under `tmp/` before rebuilding it.

### Restart the whole local setup

Press Ctrl+C in the launcher terminal and wait for both stores to stop. After restarting Docker Desktop or the Mac, run the same command from the checkout.

```sh
uv run --no-sync python -m backend.cluster.local
```

Open [HydroShield](http://localhost:8870/#plugins) in the same browser profile at the same hostname. Choose **Connect** once per plugin. A restart preserves a live connection and its last sample. After five minutes without a successful connection or test, including time offline, the plugin goes idle. Returning to the dashboard, switching back to its tab or opening Plugins reconnects idle choices automatically. A return checks tool availability. Choose **Test** to run the public example again.

**Disconnect** also forgets the choice, even when the provider is idle or unreachable. Signing out or switching roles closes live sessions. HydroShield can resume after the same demo account signs back in. The browser login lasts up to one idle hour and ends after eight hours. A separate HttpOnly cookie and a matching Redis preference remember each successful selection for up to a year. Outside cluster mode the preference is kept in a small file beside the local records (`tmp/intake-demo.plugins.sqlite3`), so it survives a restart too. The cluster also starts our own MCP server on 127.0.0.1:8791 for the Flood and Water Quality plugins. Clearing the site's cookies removes those selections from the browser.

The launcher uses the Docker Compose project `hydroshield-local`. PostgreSQL uses the named volume `hydroshield-local_records` and Redis uses `hydroshield-local_sessions` with its append-only log. The ignored `data/hydroshield-local/` directory in this checkout holds the private generated `.env` (mode 0600), initialization fingerprint, objects, logs and process IDs. Only one launcher can own it. The original dashboard on port 8765 stays separate.

Keep the profile and both Docker volumes together. Avoid volume pruning or deleting the profile. If credentials change or a volume disappears, startup stops. Restore the matching profile and volumes from a private backup before retrying. Earlier random trials are separate projects and are never selected automatically.

### Run the isolated tests and load checks

```sh
uv run --no-sync python -m backend.cluster.local --test-only
uv run --no-sync python scripts/load_cluster.py --seconds 30
uv run --no-sync python scripts/load_cluster.py --clients 50 --seconds 300
```

The first command uses fresh test stores on ports 18884 and 18885. The [restart test](../tests/test_cluster_restart.py) restarts both stores across four dashboard launches. It checks the original job and all three encrypted connections, simulates idle expiry, resumes the selected plugins across replicas and verifies that disconnect and sign-out survive. Provider responses are deterministic fixtures. The load driver targets only port 8870. It signs synthetic operators in, reads roles and cases, submits native replay jobs and retries a fixed acknowledgement. It checks each accepted job under its original browser session. Default stages use 1, 10 and 50 clients for five minutes each at one request per client per second.

## How requests travel

| Component | Local behavior |
| --- | --- |
| [Gateway](../backend/cluster/gateway.py) on 8870 | Round-robin scheduling over ready pairs. Only fixed loopback destinations are permitted. Cookies are scoped to this trial. Retry safe reads at most twice. No write is automatically replayed. |
| Dashboards on 8871 and 8872 | Verify the gateway, signed role, live session and origin. The existing agent router keeps its route allowlist. |
| Agents on 8881 and 8882 | Check hosted visitor scope and role again. Read the paired camera readiness endpoint directly. Fetch verified satellite results from PostgreSQL. Provider keys stay outside the logs and database. |
| PostgreSQL on 18874 | Store checkpoints, append-only agent records, intake and audit receipts, pending alerts, job leases, approved scene results and request timing. A failed shared database cannot trigger a local SQLite fallback. |
| Redis on 18875 | Share session renewal, rate limits, encrypted MCP state, leases and recent sanitized events. Lease tokens reject late writes after a disconnect. |
| [Object service](../backend/cluster/objects.py) on 8873 | Accept one registered 8 MiB sample through a five-minute upload capability. Verify the bytes, bind completion to the owner and check the digest again in the worker. Retire abandoned objects into a private expired folder. |
| [Workers](../backend/cluster/worker.py) | The native worker validates HSR1 frames. The ML worker verifies model and scene checksums. The alert worker delivers committed intake changes. Expiring job leases allow recovery after a crash. |

The [calculation schema](../src/hydroshield/evaluation/replay_contract.py) generates Rust protocol constants and an operation enum during the offline build. Python retains business rules and human authority. Neither engine may clear a hold. LangGraph can resume at a saved step. ADK parks a completed run at the same human checkpoint. An interruption before that point requires a new run.

## Verification

### Five-minute plugin timeout on 20 December 2026

The live check connected all three providers and closed Chromium for 304 seconds. Before reopening, the status endpoint showed all three connections idle with their choices saved. Opening System overview sent one reconnect request per provider. All three returned HTTP 200. The [three public sample tests](plans/HydroShield-reconnect-verification.png) then passed. After disconnecting Open-Meteo Flood and reloading, that plugin stayed disconnected and the other two stayed connected. The test browser disconnected the remaining plugins and signed out.

### Full local restart on 20 December 2026

The live check connected and tested all three public plugins and completed a replay. It closed Chromium, stopped the launcher and confirmed both containers had exited and all eight listening ports had closed. After starting the same profile and a fresh Chromium process with only the unexpired persistent cookies, the analyst could retrieve the 65,477-window replay and [see all three saved samples](plans/HydroShield-restart-verification.png). Each **Test** returned HTTP 200 without another **Connect**. The check then disconnected the three plugins and signed out.

### Integration tests and load checks

The [integration tests](../tests/test_cluster.py) exercise separate stores, concurrent decisions, sign-out, staging admission, stale job leases, direct upload checks and review recovery. The [migration rehearsal](../backend/cluster/migrate.py) reads synthetic SQLite snapshots, verifies hash chains and copies into empty tables. It rejects a nonempty target. It does not recover missing historical data or establish that legacy signing keys are available.

The 30-second stages below used the same local machine, synthetic fixtures and request mix. Other development tests ran concurrently. The 95th percentile columns show milliseconds. These timings are illustrative and do not establish a cloud capacity limit.

| Replicas | Clients | Requests | Read p95 | Enqueue p95 | Completed jobs |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 30 | 25.9 | 22.8 | 3 |
| 1 | 10 | 300 | 27.2 | 24.3 | 36 |
| 1 | 50 | 1,500 | 25.8 | 38.6 | 216 |
| 2 | 1 | 30 | 43.9 | 155.3 | 3 |
| 2 | 10 | 300 | 27.2 | 41.2 | 36 |
| 2 | 50 | 1,500 | 17.4 | 26.3 | 216 |

All 510 accepted jobs completed across the six short stages. Both configurations served 1,830 requests each with no unexpected errors. The browser also verified the three live public MCP providers and disconnected each one. No AI provider was required.

### Five-minute run with 50 clients and two replicas

The driver recorded 14,948 requests at 49.8 requests per second. Replica A served 7,376 and B served 7,572. All 2,242 accepted jobs finished and were retrieved by their original session. There were zero unexpected errors or rate refusals. The oldest sampled queue wait was one second. Extra status reads used for reconciliation are outside the traffic totals.

| Request | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: |
| Read | 16.9 | 108.3 | 524.8 |
| Submit a job | 27.3 | 146.0 | 860.3 |
| Acknowledge | 24.1 | 134.8 | 718.0 |

The five-minute run covered the 50-client, two-replica case. The other configurations used the short comparisons above. Across the single-replica comparison and the five-minute run on the second trial database, 111 distinct intake receipts matched 111 delivered alert steps. The database showed zero pending alerts and two unique held review decisions. See the [recorded measurements](plans/HydroShield-local-load.json).

During the five-minute run, LangGraph and Google ADK both started a held review on replica A. After a restart of A, replica B completed both decisions and returned identical receipts on retry. The hold stayed in effect. A Rust worker was interrupted with one running job. Its replacement finished the job on attempt two.

## Boundaries and rollback

This trial uses a single Mac, one gateway, one PostgreSQL instance, one Redis instance and a private local filesystem. Those dependencies remain single points of failure. A lost host or database is a separate recovery exercise. The dashboard's local services counters aggregate requests across replicas. Some existing provider and cache counters are still process-local.

No hosted route was changed. The [staging configuration](../deploy/cluster/settings.example) requires an exact HTTPS origin, an independent invitation check at ingress and a separate gateway credential. The local launcher never enables that path. The public demo keeps its plugin connection controls disabled. Protect the origin, review shared-store access, validate Linux builds and choose private storage with the required data controls before any hosted rollout.

For local rollback, stop only the trial launcher and use the original dashboard. Do not redirect an active shared deployment to independent SQLite files.
