# River and climate monitoring

Read the [municipal walkthrough](MUNICIPAL_WALKTHROUGH.md) for the Blumenau report, source checks, early warning replay, electricity benchmarks, training history and the operator and agent workflows.

Open [Flood review](http://localhost:8870/#flood) in the local cluster. Select **Savages Crossing · QLD** for public observations. The solid line shows up to nine hours of measurements. Dashes mark projections from the last observation at one, two and three hours. **Forecast details** compares the recent one-hour errors and the historical test. Smaller errors are better. The estimates never trigger a case, issue a warning or control equipment.

- **El Niño / La Niña** expands to six three-month values from [NOAA's Relative Oceanic Niño Index](https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/roni/). The [source series](https://www.cpc.ncep.noaa.gov/data/indices/RONI.ascii.txt) is checked every six hours while viewed. Warm and cool describe the index at or beyond ±0.5 °C. A single value does not establish an episode. Recent values can change. The seasonal index stays separate from the hourly model.
- **Demo · Flood wave** advances five simulated minutes every three seconds. The amber 2.40 m band belongs only to the exercise. Pause freezes this browser and Resume jumps to the current step.
- **Demo · Sensor gap** drops the previous observation. HydroShield breaks the graph at the gap and withholds the estimate.
- [Water security](http://localhost:8870/#water) keeps the finished-water chlorine example separate from the WATER-01 case. pH, alum dose and fluoride are unreported. Alum dose describes a treatment input.
- [Satellite](http://localhost:8870/#evidence) shows two saved US Sentinel-2 scenes from 22 May 2019. Each has an image, a water index and a reference label. The Brazilian study layers below cover a different location and time.

## Regional board on localhost

Open [Blumenau](http://localhost:8870/?region=br&base=0&site=4#indicators), [Chiang Mai](http://localhost:8870/?region=th&city=chiang-mai&base=0&site=1#indicators) or [Bangkok](http://localhost:8870/?region=th&city=bangkok&base=0&site=1#indicators). Brazil opens first. Older Thailand links without a city still open Chiang Mai. Green countries have a map. All other regions are locked. Green says nothing about hazards, readiness or regional model accuracy.

1. Select **Globe** and rotate the Earth. On the [Thailand globe](http://localhost:8870/?region=th&city=bangkok&view=globe#indicators), click either city pin or its label to open terrain. Under **Thailand**, use **City** to switch between Chiang Mai and Bangkok ([Krung Thep Maha Nakhon](https://monitor.bangkok.go.th/expat/about-us?slug=about-us)). The gold line connects the city markers geographically. **Planning base** lists four public places for each map. These are planning anchors. No actual dispatch facility is implied.
2. On **Terrain**, drag to pan, zoom with the wheel or +/−, use the crosshair to return to base or fit all locations. The keyboard also supports arrows, Home and Enter. Select a numbered location or use the list when markers are close together. Under **Layers**, toggle **Waterlines** or the latitude and longitude grid. Follow the Ping River in Chiang Mai or the Chao Phraya and canals in Bangkok. In Bangkok, **View Gulf coastline** centers the [river mouth and Gulf of Thailand](http://localhost:8870/?region=th&city=bangkok&view=gulf#indicators). The crosshair returns to the base. Outlines show mapped banks and shores. They cannot establish the current water level, inundation or a safe route. Gold marks the selection. The dashed line uses Rust's great-circle distance and initial bearing. It gives no travel time or road conditions.
3. Click the selected marker again or choose **Case file**. **Ask Hydro** searches the local library for that exercise. **Run review** explicitly starts a fixed-rules LangGraph or Google ADK review. Exercise input is a fixed identifier and a standard evidence question. A key detected by the agent service blocks the free workflow. **Review decision** opens the saved run and signed role controls. Only the operator can acknowledge. A supervisor can approve a simulated referral. All holds remain in force.
4. Gold diamonds indicate filed exercises bookmarked in this browser. **Copy view** includes the region, city, base, location, layer choices, preset view and optional exercise. Manual pan and zoom positions stay in the current tab. A recipient needs a local HydroShield installation. The link omits the run ID, signed session, decisions and secrets. Actual receipts remain scoped to their service session. Clearing a local shortcut leaves the server history intact.
5. **Simulated wave** jumps to the simulated Rust wave and human review queue. **Cases on hold** opens the exercise picker. **Decisions** opens the existing role-specific task list. Queue counts span the service's demo cases. They are independent of the selected coordinates.

### Live river cases

Use the blue river label on **Terrain** or the readings row under the map. The crosshair beside that row centers the gauge even when the selected base is far away. A case shows the river and one-hour rainfall with separate station codes and local observation times. The twelve-hour trace breaks at missing intervals. The newest level can have no recent trend. The rainfall total is for the hour reported by the source.

| City | Measurement and reference | Hold after this age for river / rain |
| --- | --- | --- |
| Blumenau | [AlertaBlu PADKND](https://monitoramento.defesacivil.itajai.sc.gov.br/api/v1/rios/20001) stage and published attention level. [PADKNDCHUVA](https://monitoramento.defesacivil.itajai.sc.gov.br/api/v1/chuvas/20002) rain. The marker uses the approximate bridge location. | 30 / 30 min |
| Chiang Mai | [ThaiWater P.1](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/waterlevel_load) elevation less the verified 300.50 m offset, compared with the reported critical gauge height. Rain at the nearby ridtele_TP.1 sensor. | 150 / 180 min |
| Bangkok | ThaiWater CPY015 elevation and lower bank in metres above mean sea level. The bank is a local comparison, with tidal influence. [ThaiWater rainfall](https://api-v3.thaiwater.net/api/v1/thaiwater30/public/rain_24h) supplies the hourly field for both Thai cities. | 45 / 120 min |

The [Rust rules](../scripts/regional_warning.rs) flag a level at or above its station reference. A second cue requires two consecutive increases, an average rise of at least 0.10 m/h and a remaining margin of at most 0.30 m. The two intervals must each be within half to one and a half times the nominal cadence of 5, 60 and 10 minutes respectively. Rain at or above 20 mm in one hour prompts independent review. These are experimental screening choices. Monitoring means no rule triggered on the available readings. No flood probability, lead time or official warning is inferred. Check the municipal authority before any action.

The local worker checks four fixed, credential-free endpoints every five minutes while subscribed. The board reads shared Redis state every 30 seconds and the subscription lapses 100 seconds after the last visible board check. No new observation is created by refreshing the browser. After a failed fetch, time reversal or age limit, affected values remain marked where available and their cues stop. All cues stop if the worker has been silent for 390 seconds. The binary and source hashes must match the local build manifest. The board can still show readings if the native rules are offline.

A signed operator can **Mark reviewed** for that specific observation and signal. The shared receipt and evidence expire after 30 days. A changed reading or signal requires a fresh review. Review leaves the warning, training queue and all holds unchanged. No messages, equipment commands, model prompts or Google Maps API calls are generated by a gauge check. See the [evidence register](research/RESEARCH_SOURCES.md) for scope.

Build and test from the repository root. The last command uses disposable local stores and cached Docker images.

```bash
uv run --no-sync python -m scripts.build_regional_warning
uv run --no-sync pytest -q tests/test_regional_water.py tests/test_regional_water_browser.py
HYDROSHIELD_CLUSTER_TEST=1 uv run --no-sync pytest -q tests/test_regional_water_cluster.py
```

### Historical flood replay

Open the [replay directly](http://localhost:8870/?region=br&replay=1#indicators). Choose **Replay** beside the river readings or **Flood replay** in a station case. Switch cities inside the comparison without changing the map or submitting a review. Each dated link opens the corresponding public report. Expand **False alarms, coverage and sources** for unscored cases and missing data. This view uses a frozen local result and does not invoke the live worker, paid models or any external map service.

The replay found a river cue before five of six selected reports. The median among those five was 4 hours. These elapsed times use observations and report clocks. Publications can lag water-level observations and impacts can precede the report. The analysis cannot establish actual warning delivery time or citywide recall.

| Local reference | First sampled Rust cue | Lead to report | Reference alone | Evidence in 12 h |
| --- | --- | --- | --- | --- |
| [Blumenau, 7 Oct 2023 at 18:00](https://www.cruzeirodovale.com.br/geral/rio-passa-dos-8-metros-e-blumenau-confirma-enchente/) | [13:00 · 6.00 m](https://ocp.news/seguranca/nivel-do-rio-itajai-acu-sobe-34-centimetros-em-uma-hora-e-chega-aos-6-metros-em-blumenau) | 5 h | 5 h | 2 bulletin readings |
| [Blumenau, 12 Oct 2023 at 10:00](https://www.jornaldepomerode.com.br/rio-itajai-acu-atinge-8m-em-blumenau-e-cidade-entra-em-estado-de-enchente/) | [09:00 · 7.88 m](https://portalmenina.com.br/nivel-do-rio-itajai-acu-volta-a-subir-em-blumenau-e-cidade-pode-ter-nova-enchente/) | 1 h | 1 h | 1 bulletin reading |
| [Chiang Mai, 24 Sep 2024 around 21:00](https://www.naewna.com/local/831284) | 17:00 · 3.73 m | 4 h | 4 h | 12 of 12 hourly |
| [Chiang Mai, 3 Oct 2024 evening update at 20:00](https://www.chiangmainews.co.th/news/chiangmai/3458481/) | 08:00 · 3.61 m | 12 h | 11 h | 12 of 12 hourly |
| [Bangkok, 8 Nov 2021 around 08:00](https://www.pptvhd36.com/news/%E0%B8%AA%E0%B8%B1%E0%B8%87%E0%B8%84%E0%B8%A1/160059) | First cue at 08:00 | Missed | Missed | 72 of 72 ten-minute |
| [Bangkok, 13 Oct 2022 at 09:49](https://www.matichon.co.th/local/news_3615852) | 07:20 · 1.88 m MSL | 2 h 29 min | Unknown | 71 of 72 ten-minute |

**False alarms.** The [11 September 2026 reading](https://oblumenauense.com.br/?p=395922) of 6.73 m at 22:00 would trigger a review. Blumenau [peaked at 7.86 m](https://www.nsctotal.com.br/cotidiano/nivel-do-rio-em-blumenau-chega-perto-da-cota-de-alerta-maximo-mas-cidade-deve-escapar-de-enchente) the following morning without reaching its 8 m flood criterion. This is one false alarm against that criterion, even though the 4 m attention rule operated as designed. The two Thai samples have no independently verified no-flood controls. One chosen negative case cannot establish a rate.

**Station comparison.** Of 18 grouped rising episodes at CPY015, 15 had complete follow-up without a 2.16 m crossing and three had insufficient follow-up. The P.1 rise reached 3.70 m within 12 hours. A station's bank height cannot label city impacts. Both reported Bangkok floods illustrate that risk. Do not count unconfirmed rises as 15 false street-flood alerts. The Blumenau observations were too sparse to test five-minute rises.

**Coverage.** The archive contains 1,251 valid levels of 1,464 hourly slots in Chiang Mai and 16,793 of 17,568 ten-minute slots in Bangkok. One 11.54 m Bangkok reading was outside the production parser range. No level or rain values were filled. The public hourly rain endpoint returned a rolling current window for the requested dates. The rain cue remains unvalidated. Two 2025 Bangkok reports remain outside the timed sample. See the [frozen procedure](ADR-026-REGIONAL-FLOOD-REPLAY.md) and [source register](research/RESEARCH_SOURCES.md#regional-flood-replay).

Run `uv run --no-sync python -m scripts.benchmark_regional` to rebuild and compare the receipt offline with the six local files in `tmp/regional-validation/`. On a fresh setup add `--download` to retrieve missing public files. An upstream revision fails its digest check. Use `--write` only for an intentional receipt refresh, then run the normal demo builder. The replay reads the same Rust function as the live worker with frozen source hashes. Test with `uv run --no-sync pytest -q tests/test_regional_validation.py tests/test_regional_water_browser.py`.

### Coverage and sources

Blumenau shows 21 historical surface-water locations from the audited 5 October 2026 municipal campaign. Each has one sample. O₂ is dissolved oxygen, BOD₅ is five-day biochemical oxygen demand and IQA is the reported index. These observations cannot establish drinking-water quality or a forecast. Each Thai city has 13 public reference locations. Each city also has a separate public river gauge on the terrain map. None has a validated regional forecast. Dashes mean unreported. Saved US SegFormer scenes, synthetic cases and the Australian gauge remain separate exercises. The local board never issues public alerts.

The map uses [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright) for places, roads and waterways, including the [BBBike Bangkok extract](https://download.bbbike.org/osm/bbbike/Bangkok/) dated 19 December 2026, [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) for small-scale country, coast, river and lake outlines, and [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) accessed 20–21 December 2026 UTC for shaded elevations. Map layers are approximate and limited to each local extract. Empty grid areas lie outside the terrain snapshot. The [terrain source credits](https://github.com/tilezen/joerd/blob/master/docs/attribution.md) and OpenStreetMap terms apply to the relevant layers. Keep derived municipal data local pending any redistribution review.

The running board makes no automatic requests to Google. [Google Maps links](https://developers.google.com/maps/documentation/urls/get-started) open a point or directions on demand and send just the chosen coordinates as search terms. To opt into the separate [Google Maps Embed API](https://developers.google.com/maps/documentation/embed/usage-and-billing), configure a dedicated browser key restricted to Maps Embed and the two loopback website origins on port 8870. Supply it as `HYDROSHIELD_MAPS_EMBED_BROWSER_KEY` in the launch environment. The launcher passes it only to the gateway. The key is visible to a browser using the optional satellite frame, so never substitute a private server credential. The map works without a key.

### Rebuilding the local atlas

The [public board](https://hydroshield-demo.vercel.app/#indicators) has the same three maps, planning bases and location controls. Its Blumenau numbers refer to public places, so a number there cannot identify a municipal sample. The historical comparison summarizes city records. See the [public build and local container](DEPLOY_VERCEL_RAILWAY.md#public-regional-board).

The gateway reads three terrain files and a globe overlay under `tmp/region-board/`. They survive service restarts and stay outside the portable HTML. The builder needs the existing sibling HydroShield-data campaign, the project's Python environment with Pillow, NumPy and SciPy, and Rust. The public inputs are cached under `tmp/regional-inputs/`. The default rebuild is offline. Add `--download` to fetch missing inputs or `--region bkk` to rebuild Bangkok and the shared globe. To prepare a Bangkok input from BBBike instead of Overpass, put its Bangkok.osm.pbf file into an empty input directory and run `python -m scripts.bangkok_extract INPUT_DIRECTORY` using pyosmium 4.4.0. Keep the resulting bkk.json with the other map inputs. The builder rejects a broken shoreline.

```sh
uv run --no-sync python -m scripts.regional_pack
uv run --no-sync python -m hydroshield.cli.prepare_demo
uv run --no-sync pytest -q tests/test_regional_board.py tests/test_regional_browser.py
rustc --edition=2024 --test scripts/region.rs -o tmp/region-tests
tmp/region-tests
```

## Early warning and pump energy on localhost

Open [Indicators → Overview](http://localhost:8870/#indicators). Both exercises use synthetic data. The existing intake cases, two-reading rules, holds, satellite evidence and public climate feeds stay separate.

1. **Early warning** follows the same accelerated Rust wave as **View wave**. A projected crossing in the next 15 simulated minutes or a level already at 2.40 m opens an internal review. A gap, stale reading or public gauge cannot open one. The worker runs without a browser. The display stops using its last sample after 15 real seconds.
2. **Review log** shows the first trigger, deadline, wave count and latest receipt. Use **Sign in** and choose the Operator demo account to acknowledge. A supervisor flag appears in the queue after 60 real seconds without acknowledgement. The local alerts worker checks about every five seconds. Repeated waves share one outstanding review and keep its original deadline. Acknowledgement records receipt only. It cannot change a hold or issue a public alert.
3. **Energy management** compares three consecutive one-hour pairs of pump kWh and delivered m³. Peak shift uses 150 kWh for 300 m³. The reference uses 120 kWh for 300 m³. The 25% difference is a simulated comparison. Peak power is the highest hourly average. Each hour must match reference volume within 10% and pumping head within 5%. Try **Higher demand**, **Missing hour** and **No delivery** to see which metrics are withheld.
4. **Compare shifts** shows the meter pairs. Change **Hourly target** to see the sum of positive hourly overruns and the total three-hour budget. A 50 kW target gives 150 kWh over three hours. The peak shift fits the total while hour two exceeds the target by 20 kWh. The target stays in this tab. This exercise makes no claim of savings, carbon reductions or operating feasibility.

Rust calculates both sets of measurements. LangChain runs deterministic local transformations. Google ADK assigns the review and stops for human input. A PostgreSQL row records the handoff across restarts. Redis holds only the short-lived display snapshot. There is no hosted inference, provider key, equipment connection or outbound notification in this workflow. The optional public observations elsewhere in HydroShield remain separate.

### Validation and next steps

Run `python -B scripts/build_river.py` for the pinned offline Rust checks. The Python tests are `tests/test_city_monitor.py`, `tests/test_city_browser.py` (local Chromium) and `tests/test_city_cluster.py` (isolated PostgreSQL and Redis with `HYDROSHIELD_CLUSTER_TEST=1`). The cluster test uses its own temporary stores. Start the original local dashboard with `python -m backend.cluster.local`.

Before a utility trial, agree a site threshold and named duty roster, replay missed, late and false reviews on held-out events, and validate meter times, head and delivered volumes on comparable shifts. Measure lead time, acknowledgements by deadline, false reviews per station-day and kWh/m³ separately. The synthetic log cannot validate real-world performance.

## Historical comparison

For [Savages Crossing station 143001C](https://water-monitoring.information.qld.gov.au/), the target is the change in gauge height from the current observation, in millimetres. The previous-reading baseline keeps the current level at all three horizons. A second baseline replays the former six-hour median slope. In each row of the table the same 6,864 hourly starting times and three observed targets were used. Values show mean absolute error in millimetres, calculated as the sum of absolute prediction errors divided by the number of eligible origins.

| 2025 test | +1 hour | +2 hours | +3 hours |
| --- | ---: | ---: | ---: |
| Rust using levels and rain | 2.63 | 5.89 | 10.18 |
| Rust using levels alone | 2.65 | 5.93 | 10.21 |
| Former trend | 6.18 | 12.13 | 18.36 |
| Previous reading | 7.65 | 14.80 | 21.93 |

The reduction against the previous reading was 65.6%, 60.2% and 53.5%. Most of the gain came from level history. For the 914 starting times with rain in the previous six hours, the full model scored 5.21, 12.77 and 22.70 mm against 13.99, 27.04 and 40.05 mm for the previous reading. Recent readings can still favour persistence. The rolling check uses exact one-hour targets within the latest continuous run, including any level-only or irregular-time fallback used at each origin.

The [archive reader](../scripts/river_history.py) aligns observations on the hour in Queensland local time, UTC+10. Each year stands alone. Seven levels ending at the origin support a fair comparison with the old trend. Rain covers six completed hours ending at the origin. The three later observations are targets only. The fit and test accept only quality codes 1 and 10. Duplicate or unordered times are rejected. No missing period is filled. Of 8,751 possible 2025 windows, 1,887 were excluded for incomplete or lower-quality inputs or targets. This leaves 78.4% coverage. Quality filtering can exclude difficult periods.

Development compared whole-series and two-regime fits using 2022–23 for fitting and 2024 for model selection. The frozen split uses the changing-level model when any of the last three hourly changes exceeds 3 mm in absolute value. The final offline fit used 23,500 eligible windows from 2022–24. Each horizon has separate coefficients for the last three changes and rain totals for the last hour, preceding two hours and preceding three hours. Robust regression uses 35 iteratively reweighted solves, a 0.75 mm residual floor and a diagonal penalty of 2. A separate fit handles missing rainfall. [Rust](../src/river-rs/src/calibrated.rs) runs the same compiled coefficients in the benchmark and on the live worker.

This is a retrospective, single-station study. The archive can contain later revisions, and delivery times were unavailable. Overlapping windows are correlated. The results do not establish flood-event detection, peak accuracy, inundation extent, operational skill or performance at another site. The model omits upstream releases, catchment runoff, tides and future rain. Operational evaluation would require independent events, decision-time data and qualified hydrological review.

## Sources and live behaviour

[State of Queensland, Water Monitoring Information Portal](https://water-monitoring.information.qld.gov.au/) supplies the river trace and rainfall under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [service guide](https://water-monitoring.information.qld.gov.au/wini/Documents/WMIP_API_2025.pdf) describes point levels (100.00, metres above gauge zero) and rainfall (10.00, millimetres). HydroShield requests end-labelled totals anchored to the hour, converts timestamps to UTC and derives estimates. Live observations can be provisional. The public view shows the supplied quality code.

The [publisher](../backend/cluster/river.py) checks the station every five minutes while viewed. The station may report hourly. The browser checks Redis-backed snapshots every ten seconds for public observations and every three seconds for exercises. The shared subscription expires one minute after viewers leave. A failed station check clears the estimate. Missing or rejected rainfall uses the separately fitted level-only model. If exact one-hour lags are unavailable, a continuous series can fall back to the former damped trend. Short histories, stale readings at two hours and recent gaps with insufficient recovery withhold projections. NOAA can fail independently.

The local dashboard reads `GET /demo/cluster/river/{mode}` for `public`, `demo` or `gap`. The Rust process receives relative offsets, stage differences and rain amounts through a bounded pipe. No browser location, account data, case ID or API key goes to these public sources. No new sign-in is needed.

## Reproduce locally

The [benchmark report](../backend/cluster/river_benchmark.json) records counts, errors, source digests and the weight digest. The ignored directory `tmp/savages-history/` holds eight source snapshots. The download command fetches only missing years and variables. Publisher revisions can change the digests. Review differences before regenerating weights.

```sh
uv run --no-sync python scripts/benchmark_river.py download
uv run --no-sync python scripts/build_river.py
uv run --no-sync python scripts/benchmark_river.py verify
uv run --no-sync python -m hydroshield.cli.prepare_demo
uv run --no-sync pytest -q tests/test_river_monitor.py tests/test_river_calibration.py
HYDROSHIELD_CLUSTER_TEST=1 uv run --no-sync pytest -q tests/test_river_cluster.py
uv run --no-sync pytest -q tests/test_river_browser.py
uv run --no-sync python -m backend.cluster.local
```

To recalibrate intentionally, run `scripts/benchmark_river.py fit`. Review the candidate in `tmp/weights.rs` before updating the source constants. Rebuild with `scripts/build_river.py`, then run `scripts/benchmark_river.py benchmark` to prepare a candidate fixture in `tmp/river_benchmark.json`. Verify compares fresh calibration and measured Rust results against the saved report without writing either. The dashboard never compiles or trains a model. The [local cluster](ADR-024-LOCAL-REPLICAS.md) needs Docker, and browser tests require Playwright with Chromium.
