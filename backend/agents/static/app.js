"use strict";
const $ = (id) => document.getElementById(id);
const MODES = { AI_ASSISTED: "AI-assisted", RULES_ONLY: "Rules only", RULES_FALLBACK: "Rules fallback" };
let reviewId = null;

async function call(path, method = "GET", body) {
  const options = { method, headers: {} };
  if (body) { options.headers["Content-Type"] = "application/json"; options.body = JSON.stringify(body); }
  const reply = await fetch(path, options);
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error || "The request failed.");
  return data;
}
function say(text, bad = false) { $("status").textContent = text; $("status").className = bad ? "bad" : ""; }
function list(target, rows) {
  target.replaceChildren(...rows.map((text) => Object.assign(document.createElement("li"), { textContent: text })));
}
function showKey(source) {
  $("key-state").textContent = source === "session" ? "Your key is active for this browser session."
    : source === "server" ? "Using the key set on the server." : "No key yet.";
  $("forget").hidden = source !== "session";
}
async function busy(form, text, work) {
  const buttons = [...form.querySelectorAll("button")];
  buttons.forEach((button) => { button.disabled = true; });
  say(text);
  try { await work(); } catch (error) { say(error.message, true); }
  finally { buttons.forEach((button) => { button.disabled = false; }); }
}

$("key-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const key = $("key").value.trim();
  $("key").value = "";
  void busy(event.target, "Checking the key with OpenRouter…", async () => {
    showKey((await call("/api/key", "POST", { key })).key_source);
    say("Key accepted.");
  });
});
$("forget").addEventListener("click", () => {
  call("/api/key", "DELETE").then((data) => { showKey(data.key_source); say("Key forgotten."); })
    .catch((error) => say(error.message, true));
});
$("review-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const caseId = document.querySelector("input[name=case]:checked").value;
  void busy(event.target, "Agents are reviewing the case…", async () => {
    $("result").hidden = true;
    const result = await call("/api/review", "POST", { case_id: caseId, question: $("question").value });
    reviewId = result.review_id;
    $("mode").textContent = MODES[result.mode];
    $("hold").hidden = !result.hold;
    $("action").textContent = result.action_text;
    $("notice").textContent = result.notice;
    $("answer").textContent = result.answer;
    list($("cited"), result.cited.map((id) => `${id}: ${result.facts[id]}`));
    $("concern").textContent = result.concern ? result.concern.text : "Not run without the AI agents.";
    $("vision").textContent = result.facts.V1;
    $("usage").textContent = result.usage.map((item) =>
      `${item.agent}: ${item.model}, ${item.latency_ms} ms, ${item.tokens ?? "?"} tokens`).join(" · ");
    $("receipt").textContent = "";
    $("decision-form").hidden = false;
    $("result").hidden = false;
    $("result-title").focus();
    say(`Review of ${result.case_id} is ready for your decision.`);
  });
});
$("decision-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const decision = event.submitter.value;
  void busy(event.target, "Recording your decision…", async () => {
    const record = await call("/api/decision", "POST",
      { review_id: reviewId, decision, reviewer: $("reviewer").value });
    $("decision-form").hidden = true;
    const verb = record.decision === "APPROVE" ? "Approved" : "Rejected";
    $("receipt").textContent = `${verb} by ${record.reviewer}. Receipt ${record.record_sha256.slice(0, 16)}. Simulation only: nothing was sent.`;
    say("Decision recorded.");
  });
});

call("/api/state").then((data) => {
  showKey(data.key_source);
  const scenes = data.satellite.status === "UNAVAILABLE" ? [] : data.satellite.scenes.map((id) =>
    ({ case_id: id, facts: { C1: "Satellite water map from the trained model (research only)." } }));
  [...data.cases, ...scenes].forEach((item, index) => {
    const label = document.createElement("label");
    const input = Object.assign(document.createElement("input"),
      { type: "radio", name: "case", value: item.case_id, checked: index === 0 });
    label.className = "case";
    label.append(input, ` ${item.case_id}: ${item.facts.C1}`);
    $("cases").append(label);
  });
  list($("agents"), data.agents.map((item) => `${item.name} (${item.uses_ai ? "AI" : "rules"}): ${item.role}`));
}).catch((error) => say(error.message, true));

function showRoles(table) {
  $("role").replaceChildren(...table.roles.map((role) => new Option(role.id === "everyone" ? "Signed out" : `Demo account: ${role.name}`, role.id, false, role.id === table.current)));
  $("role-hint").textContent = `${table.roles.find((role) => role.id === table.current).does} ${table.notice}`;
}
$("role").addEventListener("change", () => {
  const role = $("role").value;
  (role === "everyone" ? call("/api/session", "DELETE") : call("/api/session", "POST", { account: `demo-${role}` })).then(showRoles).catch((error) => say(error.message, true));
});
call("/api/roles").then(showRoles).catch((error) => say(error.message, true));
