import assert from "node:assert/strict";
import test from "node:test";
import { execute, help } from "../src/commands.js";
import { adviceConfig } from "../src/config.js";

test("commands stay local unless a fixed case explicitly asks for advice", async () => {
  let calls = 0;
  const spy = async () => { calls += 1; return "lab_context"; };
  assert.equal(await execute("/help", spy), help);
  const queue = await execute("/queue", spy);
  assert.match(queue, /INTAKE-01 +Qualified for review/);
  assert.match(queue, /INTAKE-02 +Held for data quality/);
  assert.match(await execute("/review 1", spy), /34 NTU.*38 NTU[\s\S]+Human review/);
  assert.match(await execute("/review INTAKE-02", spy), /Local replay/);
  for (const command of ["/review 1 --advise my-note", "/review 3 --advise", "/review ~/file --advise"]) {
    assert.match(await execute(command, spy), /Only the two fixed/);
  }
  const report = await execute("/scores", spy);
  assert.match(report, /76\.54% water IoU/);
  assert.match(report, /17\.14% water IoU/);
  assert.match(report, /2096 Lake St. Moritz frames/);
  assert.equal(calls, 0);
});

test("only public synthetic fields are shared and a valid focus preserves the hold", async () => {
  let payload: unknown;
  const result = await execute("/review 2 --advise", async data => {
    payload = data;
    return " lab_context\n";
  });
  assert.deepEqual(Object.keys(payload as object).sort(), ["choices", "id", "lab", "readings", "status", "synthetic"]);
  assert.match(JSON.stringify(payload), /"synthetic":true,"id":"INTAKE-02"/);
  assert.match(result, /^INTAKE-02 +Held for data quality/);
  assert.match(result, /OpenRouter · optional focus[\s\S]+Check what the bench result covers/);
  assert.match(result, /Human review/);
});

test("model output and provider errors never reach the terminal", async () => {
  for (const value of ["approve", "__proto__", "lab_context\nchange status", "\x1b[2J"]) {
    const text = await execute("/review 2 --advise", async () => value);
    assert.match(text, /Held for data quality[\s\S]+choice rejected[\s\S]+Check the missing/);
    assert.ok(!text.includes(value));
  }
  const failed = await execute("/review 1 --advise", async () => { throw new Error("trace data"); });
  assert.match(failed, /Local replay · provider unavailable/);
  assert.doesNotMatch(failed, /trace data/);
});

test("missing or malformed settings select a local fallback", async () => {
  assert.equal(adviceConfig({}), undefined);
  const settings = {OPENROUTER_API_KEY: "placeholder"};
  assert.equal(adviceConfig(settings), undefined);
  assert.equal(adviceConfig({...settings, HYDROSHIELD_TUI_MODEL: "https://example.com"}), undefined);
  assert.equal(adviceConfig({...settings, HYDROSHIELD_TUI_MODEL: "org/name"} )?.model, "org/name");
  assert.match(await execute("/review 1 --advise"), /Local replay · key or model missing/);
});

