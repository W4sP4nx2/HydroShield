const DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions";
const DECISIONS_MODEL = "typesafe/jev-1.14";

// Display values and evidence digests from HydroShield's synthetic intake replay.
const cases = {
  "INTAKE-01": {
    id: "INTAKE-01",
    title: "Two elevated readings",
    state: "Qualified for review",
    readings: [["09:00", "34 NTU"], ["09:05", "38 NTU"]],
    lab: "35 NTU bench turbidity at 09:05 UTC",
    quality: "Current · latest reading at 09:05 UTC",
    next: "Duty operator acknowledges the evidence",
    why: "Both scheduled readings cleared quality checks and exceeded the replay threshold of 30 NTU.",
    owner: "The duty supervisor can then approve a referral to the water-quality analyst.",
    digest: "5a8811e9cd5bf4602389159eefd5b7c0b947cdc34c5e445f37114b37e0485d81",
    focus: {
      run_of_readings: {
        title: "Verify the two scheduled readings",
        why: "The site, units, times and two threshold crossings determine whether this replay qualifies.",
      },
      lab_context: {
        title: "Compare the bench result",
        why: "The 35 NTU bench result is a separate observation. Check its sample time before using it for context.",
      },
    },
  },
  "INTAKE-02": {
    id: "INTAKE-02",
    title: "Missing scheduled reading",
    state: "Held for data quality",
    readings: [["10:00", "36 NTU"], ["10:05", "Missing"]],
    lab: "18 NTU bench turbidity at 10:05 UTC",
    quality: "Stale · 5 minutes old against a 2-minute replay limit",
    next: "Duty supervisor reviews the feed gap",
    why: "The 10:05 reading is missing. The last reading is too old to qualify under the replay rule.",
    owner: "The duty supervisor can refer the feed gap to the OT lead. The case stays held.",
    digest: "ef39b513494af1b9e813f54538d7d9479903d2d2eddd954b8d87e10dc5db4022",
    focus: {
      feed_gap: {
        title: "Check the missing 10:05 sensor observation",
        why: "The overdue observation is the reason for the hold. Review feed status and the reported timestamp.",
      },
      lab_context: {
        title: "Check what the bench result covers",
        why: "The 18 NTU bench result describes its own sample. The 10:05 sensor observation is still missing.",
      },
    },
  },
};

// The terminal uses the same allowed choices. No extra HTTP route is registered.
export function reviewOptions(caseId) {
  if (!Object.hasOwn(cases, caseId)) throw new Error("Unknown synthetic case");
  return structuredClone(cases[caseId].focus);
}

function publicCase({ focus, ...record }) {
  return record;
}

function json(data, status = 200, headers = {}) {
  return Response.json(data, { status, headers: { "Cache-Control": "no-store", ...headers } });
}

async function suggestFocus(record, key, signedIn) {
  const fallback = (mode) => ({
    source: "HydroShield replay",
    mode,
    ...Object.values(record.focus)[0],
  });

  if (!key || !signedIn) return fallback(key ? "sign_in_required" : "key_missing");

  try {
    const response = await fetch(DECISIONS_URL, {
      method: "POST",
      redirect: "error",
      signal: AbortSignal.timeout(9_000),
      headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
      body: JSON.stringify({
        model: DECISIONS_MODEL,
        state: {
          replay: "Synthetic raw-water intake review",
          case_id: record.id,
          readings_utc: record.readings,
          raw_water_threshold_ntu: 30,
          feed_status: record.quality,
          bench_turbidity: record.lab,
          locked_case_status: record.state,
        },
        questions: {
          review_focus: {
            type: "choice",
            instructions: "Choose one existing piece of evidence for a municipal reviewer to inspect first. Prioritize evidence that explains the locked case status. Return a review focus only.",
            criteria: Object.fromEntries(
              Object.entries(record.focus).map(([id, item]) => [id, item.title + ". " + item.why]),
            ),
          },
        },
      }),
    });

    if (!response.ok) return fallback("provider_unavailable");
    const result = await response.json();
    const answer = result?.answers?.review_focus;
    if (
      typeof result?.model !== "string" ||
      !/^typesafe\/jev-1\.14(?:-\d{8})?$/.test(result.model) ||
      result?.provider?.toLowerCase?.() !== "typesafe" ||
      answer?.type !== "choice" ||
      typeof answer.choice !== "string" ||
      !Object.hasOwn(record.focus, answer.choice)
    ) {
      return fallback("invalid_provider_response");
    }

    return {
      source: "OpenRouter Decisions",
      mode: "live",
      model: result.model,
      ...record.focus[answer.choice],
    };
  } catch {
    return fallback("provider_unavailable");
  }
}

async function demo(request, env) {
  if (request.method !== "POST") return json({ error: "Use POST." }, 405, { Allow: "POST" });
  const origin = request.headers.get("Origin");
  if (origin && origin !== new URL(request.url).origin) {
    return json({ error: "Use the demo from this Site." }, 403);
  }
  if (request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    return json({ error: "Use application/json." }, 415);
  }
  if (Number(request.headers.get("Content-Length")) > 1024) {
    return json({ error: "Request is too large." }, 413);
  }

  let body;
  try {
    const raw = await request.text();
    if (raw.length > 1024) return json({ error: "Request is too large." }, 413);
    body = JSON.parse(raw);
  } catch {
    return json({ error: "Invalid JSON." }, 400);
  }

  if (body?.action === "demo" && Object.keys(body).length === 1) {
    return json({ cases: Object.values(cases).map(publicCase) });
  }
  if (body?.action === "review" && typeof body.caseId === "string" && Object.keys(body).length === 2) {
    if (!Object.hasOwn(cases, body.caseId)) return json({ error: "Unknown replay case." }, 404);
    const record = cases[body.caseId];
    const signedIn = Boolean(request.headers.get("oai-authenticated-user-id")?.trim());
    return json({
      case: publicCase(record),
      focus: await suggestFocus(record, env?.OPENROUTER_API_KEY, signedIn),
    });
  }

  return json({ error: "Choose a demo or review request." }, 400);
}

export default {
  fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/demo") return demo(request, env);
    if (pathname !== "/") return new Response("Not found", { status: 404 });
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response(null, { status: 405, headers: { Allow: "GET, HEAD" } });
    }
    return new Response(request.method === "HEAD" ? null : page, {
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  },
};

const page = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>HydroShield | Municipal review demo</title>
<meta name="description" content="HydroShield's evidence review workflow, using two synthetic intake cases.">
<style>
:root {
  color-scheme: dark;
  --page: #080f1b; --masthead: #0b1524; --panel: #101d2d;
  --border: #29394b; --text: #eef5fb; --muted: #a4b6c9;
  --accent: #5ce4ca; --amber: #f5c777;
  font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--text); font-size: 1rem; line-height: 1.55; }
[hidden] { display: none !important; }
a { color: inherit; }
button { font: inherit; cursor: pointer; border-radius: .5rem; }
a:focus-visible, button:focus-visible, summary:focus-visible, h3:focus-visible {
  outline: 2px solid var(--accent); outline-offset: 4px;
}
.skip { position: absolute; top: -4rem; left: 1rem; }
.skip:focus { top: .75rem; padding: .45rem; z-index: 1; background: var(--page); }
.masthead { background: var(--masthead); border-bottom: 1px solid var(--border); }
.bar, main { width: min(72rem, 100% - 3rem); margin: 0 auto; }
.bar { min-height: 4rem; display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
.brand { display: inline-flex; gap: .6rem; align-items: center; font-weight: 750; font-size: 1.3rem; letter-spacing: -.04em; }
.brand b { color: var(--accent); }
.mark { display: grid; place-items: center; border: 1px solid #3e827d; background: #133435; width: 2rem; height: 2rem; border-radius: .55rem; }
.mark::before { content: ""; width: .49rem; height: .7rem; border: 2px solid var(--accent); border-radius: 75% 35% 60% 50%; transform: rotate(28deg); }
.demo-label, .tag { font-size: .875rem; color: var(--muted); }
.demo-label { display: flex; align-items: center; gap: .5rem; }
.demo-label::before { content: ""; width: .4rem; height: .4rem; border-radius: 50%; background: var(--accent); }
main { padding: clamp(2rem, 5vw, 4.25rem) 0 2rem; }
h1, h2, h3, p { margin: 0; }
h1 { font-size: clamp(2rem, 5vw, 3.2rem); line-height: 1.14; letter-spacing: -.05em; }
h2 { font-size: 1.17rem; letter-spacing: -.015em; }
h3 { font-size: 1.02rem; }
.lede { color: var(--muted); margin: .65rem 0 1.5rem; max-width: 59ch; }
.layout { display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(15rem, 1fr); gap: 1.1rem; align-items: start; }
.panel, .case { border: 1px solid var(--border); border-radius: .8rem; }
.panel { padding: clamp(1rem, 2.4vw, 1.5rem); background: var(--panel); }
.queue { display: grid; gap: .8rem; margin-top: 1rem; }
#queue-status { margin-top: .6rem; }
.case { background: var(--page); padding: 1rem; }
.case-head { display: flex; justify-content: space-between; align-items: start; gap: .5rem 1rem; flex-wrap: wrap; margin-bottom: .65rem; }
.tag { border: 1px solid var(--border); border-radius: 2rem; padding: .12rem .55rem; white-space: nowrap; }
.tag[data-state="Qualified for review"] { color: var(--accent); border-color: #38625d; }
.tag[data-state="Held for data quality"] { color: var(--amber); border-color: #625337; }
.muted, dt, .case-id, summary span { color: var(--muted); }
.case-id { font: .875rem/1.4 ui-monospace, monospace; }
.why { margin-top: .25rem; }
button { color: var(--accent); background: #122f34; border: 1px solid #356963; margin-top: .85rem; padding: .36rem .72rem; min-height: 2.55rem; }
button:hover { background: #174047; }
button:disabled { color: var(--muted); cursor: wait; }
.review { border-top: 1px solid var(--border); margin-top: 1rem; padding-top: .9rem; }
.review dl { display: grid; grid-template-columns: minmax(6rem, max-content) 1fr; gap: .36rem .75rem; margin: .6rem 0 .8rem; font-size: .9375rem; }
.review dd { margin: 0; overflow-wrap: anywhere; }
.review code { font-size: .875rem; }
.focus { border-left: 2px solid var(--accent); padding-left: .75rem; margin-top: .8rem; }
.focus-source { color: var(--muted); font-size: .875rem; }
.focus h3 { margin-top: .18rem; }
details { margin-top: 1rem; }
details p { margin-top: .6rem; }
summary { cursor: pointer; font-weight: 650; }
.pipeline { list-style: none; margin: .9rem 0 0; padding: 0 0 0 1rem; border-left: 1px solid #3a585f; }
.pipeline li { position: relative; padding-bottom: 1.02rem; }
.pipeline li:last-child { padding: 0; }
.pipeline li::before { content: ""; position: absolute; top: .56rem; left: -1.22rem; width: .4rem; height: .4rem; border-radius: 50%; background: var(--accent); }
.pipeline p { color: var(--muted); font-size: .9375rem; margin-top: .14rem; }
footer { color: var(--muted); font-size: .875rem; border-top: 1px solid var(--border); margin-top: 1.3rem; padding-top: .8rem; }
@media (max-width: 50rem) { .bar, main { width: calc(100% - 2rem); } .layout { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 24rem) { .review dl { display: block; } .review dd { margin-bottom: .35rem; } }
</style>
</head>
<body>
<a class="skip" href="#workspace">Skip to workspace</a>
<header class="masthead"><div class="bar">
<span class="brand"><span class="mark" aria-hidden="true"></span><span>Hydro<b>Shield</b></span></span>
<span class="demo-label">Synthetic replay</span>
</div></header>
<main id="workspace" tabindex="-1">
<h1>Municipal review queue</h1>
<p class="lede">Review raw-water intake evidence, see why a case qualified or was held, and find the next human reviewer.</p>
<div class="layout">
  <section class="panel" aria-labelledby="intake-title">
    <h2 id="intake-title">Intake cases</h2>
    <p id="queue-status" role="status" class="muted">Loading replay evidence…</p>
    <button type="button" id="retry" hidden>Try loading again</button>
    <div class="queue" id="queue"></div>
  </section>
  <section class="panel" aria-labelledby="pipeline-title">
    <h2 id="pipeline-title">Data pipeline</h2>
    <ol class="pipeline" role="list">
      <li><strong>Collect evidence</strong><p>Read intake turbidity, feed status and bench lab results.</p></li>
      <li><strong>Check data quality</strong><p>Verify site, units, scheduled observations and freshness.</p></li>
      <li><strong>Apply the replay rule</strong><p>Qualify a case when two valid, scheduled readings exceed 30 NTU and the latest reading is current. Hold the case if required evidence is missing.</p></li>
      <li><strong>Review and hand off</strong><p>Show the reason and the responsible reviewer. OpenRouter can suggest which evidence to read first.</p></li>
    </ol>
  </section>
</div>
<details class="panel">
  <summary>Product stage</summary>
  <p>The research prototype replays two synthetic cases. The municipal duty supervisor is the first reviewer. A water utility operations lead would sponsor a pilot.</p>
  <p>For a pilot, the utility needs to confirm its own rule and evidence access, then compare replay-assisted reviews with its current workflow.</p>
</details>
<footer>Human review only. Raw-water turbidity is an intake signal. Lab testing and the utility’s procedures govern drinking-water safety.</footer>
</main>

<template id="case-template">
  <article class="case">
    <div class="case-head">
      <div><div class="case-id"></div><h3 class="case-title"></h3></div>
      <span class="tag"></span>
    </div>
    <p><strong class="next"></strong></p>
    <p class="why muted"></p>
    <button type="button" class="review-button" aria-expanded="false">Review evidence</button>
    <section class="review" hidden>
      <h3 tabindex="-1">Evidence review</h3>
      <dl>
        <dt>Scheduled · UTC</dt><dd class="readings"></dd>
        <dt>Sensor health</dt><dd class="quality"></dd>
        <dt>Lab context</dt><dd class="lab"></dd>
        <dt>Evidence SHA-256</dt><dd><code class="digest"></code></dd>
      </dl>
      <p class="owner"></p>
      <div class="focus" role="status" aria-live="polite">
        <p class="focus-source"></p>
        <h3 class="focus-title"></h3>
        <p class="focus-why"></p>
      </div>
    </section>
  </article>
</template>

<script>
const queue = document.querySelector("#queue");
const queueStatus = document.querySelector("#queue-status");
const retry = document.querySelector("#retry");
const focusNotes = {
  key_missing: "HydroShield replay · hosted OpenRouter key pending",
  sign_in_required: "HydroShield replay · OpenRouter requires a signed-in reviewer",
  provider_unavailable: "HydroShield replay · OpenRouter unavailable",
  invalid_provider_response: "HydroShield replay · OpenRouter returned an unsupported focus",
};
async function api(body) {
  const response = await fetch("/api/demo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("Demo request failed");
  return response.json();
}
function renderCase(record) {
  const card = document.querySelector("#case-template").content.firstElementChild.cloneNode(true);
  const fill = (selector, value) => { card.querySelector(selector).textContent = value; };
  fill(".case-id", record.id);
  fill(".case-title", record.title);
  fill(".tag", record.state);
  card.querySelector(".tag").dataset.state = record.state;
  fill(".next", record.next);
  fill(".why", record.why);
  fill(".readings", record.readings.map(([utc, value]) => utc + " · " + value).join(" / "));
  fill(".quality", record.quality);
  fill(".lab", record.lab);
  fill(".digest", record.digest);
  fill(".owner", record.owner);

  const button = card.querySelector(".review-button");
  const review = card.querySelector(".review");
  review.id = "review-" + record.id;
  button.setAttribute("aria-controls", review.id);
  button.setAttribute("aria-label", "Review evidence for " + record.id);
  let completed = false;
  button.addEventListener("click", async () => {
    const opening = review.hidden;
    review.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
    button.textContent = opening ? "Hide evidence" : "Review evidence";
    button.setAttribute("aria-label", button.textContent + " for " + record.id);
    if (!opening) return;
    review.querySelector("h3").focus();
    if (completed) return;
    button.disabled = true;
    fill(".focus-source", "Loading suggested review focus…");
    try {
      const { focus } = await api({ action: "review", caseId: record.id });
      fill(".focus-source", focus.mode === "live" ? focus.source + " · " + focus.model : focusNotes[focus.mode]);
      fill(".focus-title", focus.title);
      fill(".focus-why", focus.why);
      completed = true;
    } catch {
      fill(".focus-source", "Review focus unavailable. Hide and reopen this review to try again.");
    } finally {
      button.disabled = false;
    }
  });
  return card;
}
async function loadQueue() {
  retry.hidden = true;
  queueStatus.textContent = "Loading replay evidence…";
  try {
    const { cases } = await api({ action: "demo" });
    queue.replaceChildren(...cases.map(renderCase));
    queueStatus.textContent = "";
  } catch {
    queueStatus.textContent = "Replay evidence could not be loaded.";
    retry.hidden = false;
  }
}
retry.addEventListener("click", loadQueue);
void loadQueue();
</script>
</body>
</html>`;
