# HydroShield demo release

## Walk through the product

1. Open the regional board. Switch from Blumenau to Chiang Mai and Bangkok. Change the planning base and location, copy the view, and verify the link reopens that selection. The public inspector shows historical city results and the local inspector can show station readings. Confirm the queue below uses example cases.
2. Select **Flood warning replay** or open [the replay](https://hydroshield-demo.vercel.app/?replay=1#indicators) after promotion. Select Blumenau, Chiang Mai and Bangkok. Compare the first Rust cue with the level-only rule, then expand coverage and sources. A gap stays unknown. A cue at the report time counts as late.
3. Check Flood, Water Security and Satellite. Unreported drinking-water readings must stay unreported. The saved satellite scenes are research examples. Keep all holds in place.
4. Inspect the plugin directory. Only the local site can connect, test or disconnect providers. Station readings, local cases and the live worker need the separate [replicated profile](ADR-024-LOCAL-REPLICAS.md).
5. Open the system overview. Compare both service versions, commits and readiness reports before recommending promotion.

## Where the demo runs

| Component | Public demo | Local setup |
| --- | --- | --- |
| Dashboard and agents | FastAPI and Flask functions in Vercel's Singapore region. An explicit list of edge routes goes to Railway. | SQLite by default. The replicated profile runs PostgreSQL and Redis. |
| Sign-in | Demo accounts, ten-minute signed access cookies and server-side refresh records. Production uses Redis. A missing signing secret disables hosted sign-in. | Local signing material stays outside Git. |
| Records | Redis retains each visitor's agent records for six hours, including run steps, decisions and case events. Recovery after a Redis restart is not guaranteed. The dashboard's SQLite handoff file is temporary. | Check local persistence with disposable stores and two application starts. |
| Preview | Uses temporary records and ignores shared Redis. Check both functions directly. Production settings must be verified separately. | No production secrets are required for the tests. |
| Hydro search | The bundled keyword index loads into an in-memory Qdrant collection with BM25 vectors. | The agents use the same index. Local evidence retrieval also supports a separate Qdrant store. |
| Satellite | The public [model](https://huggingface.co/0xRav/hydroshield-flood-segformer-lora) has an ONNX export. The function ships a checked copy, its license and two checked scenes. No external file store is required for the demo. | Model inputs stay outside the repository. |

See the [historical protocol](ADR-026-REGIONAL-FLOOD-REPLAY.md). The hosted replay shows aggregate historical outcomes. It cannot issue alerts, control equipment, clear holds or certify drinking water.

## Before opening a draft PR into `d`

- [ ] Start with the intended head of `d`. Review the staged paths and run `git diff --cached --check` and the repository's staged secret scan. Exclude datasets, credentials, notebooks, deployment links, databases, model binaries and logs.
- [ ] Run `uv sync --locked --extra full` with Python 3.12. Use the pinned Rust toolchain with rustfmt and Clippy. Run `python -m scripts.build_replay`, `python -m scripts.build_river` and `python -m scripts.build_regional_warning` with `PYTHONPATH=src:.`. Run the standalone regional replay tests as in [Checks](../.github/workflows/checks.yml).
- [ ] In a clean checkout run `PYTHONPATH=src:. .venv/bin/python -m hydroshield.cli.prepare_demo` and `.venv/bin/python -m pytest -q -p no:cacheprovider`. Report optional skips separately. Keep private training data and raw municipal archives off the runners.
- [ ] Run the dashboard tests, install terminal dependencies with `npm --prefix frontend/terminal ci --ignore-scripts`, type-check the terminal and run its tests.
- [ ] Build both images with their pinned Dockerfiles. Start each on loopback, run `python -m pip check` inside it, check HTTP health and stop the test containers. A clean edge image should withhold analysis without a signed release bundle.
- [ ] Confirm GitHub Actions passed the tests, dashboard and terminal, edge image and agents image for this PR. The workflow publishes no images.

## Preview, approval and rollback

- [ ] Compare the PR head with the clean local commit. Follow the [public map build instructions](DEPLOY_VERCEL_RAILWAY.md#public-regional-board). Build a fresh directory with `bash scripts/build_vercel.sh tmp/vercel-$(git rev-parse --short HEAD)`. Require an exact commit in `configs/build.json` without a dirty suffix. Check both packaged functions and hash-addressed assets. Use only the existing Vercel demo project.
- [ ] Record the current production deployment for rollback. From inside the checked bundle run `vercel deploy --regions sin1`. Inspect both function regions. Use the signed-in project dashboard to view a protected preview. The Vercel CLI curl command can provision an automation credential, which needs revocation after testing. Verify `/health`, `/agents/health`, `/ready`, `/agents/ready`, `/api/health` and `/edge/health`. Check the dashboard and replay on desktop and mobile. Check deployed sign-in availability separately.
- [ ] Obtain the owner's production approval for this exact revision. Keep the PR in draft until the owner decides to merge. Production must use production environment settings. Deploy from the same reviewed source and verify both service commits again.
- [ ] On a regression, stop the rollout. Restore the previous known-good Vercel deployment with owner authorization, then repeat the health and walkthrough checks. Never redeploy a stale local directory.
