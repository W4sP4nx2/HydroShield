import test from "node:test";
import assert from "node:assert/strict";
import worker from "../site/worker.js";

function call(body, env = {}, signedIn = false, path = "/api/demo") {
  const headers = { "Content-Type": "application/json" };
  if (signedIn) headers["oai-authenticated-user-id"] = "test-reviewer";
  return worker.fetch(new Request("https://demo.invalid" + path, {
    method: "POST", headers, body: JSON.stringify(body)
  }), env);
}

test("single demo route preserves the two synthetic decisions", async () => {
  const { cases } = await (await call({ action: "demo" })).json();
  assert.deepEqual(cases.map(c => c.state), ["Qualified for review", "Held for data quality"]);
  for (const record of cases) {
    const payload = { action: "review", caseId: record.id };
    const result = await (await call(payload)).json();
    assert.equal(result.focus.mode, "key_missing");
    assert.deepEqual(result.case, record);
    assert.equal((await call({ ...payload, privateInput: "reject" })).status, 400);
    assert.equal((await call(payload, {}, false, "/api/review")).status, 404);
  }
});

test("only authenticated fixed-case focus choices can affect wording", async (t) => {
  const env = { OPENROUTER_API_KEY: "fixture" };
  const review = { action: "review", caseId: "INTAKE-02" };
  let choice = "lab_context";
  const remote = t.mock.method(globalThis, "fetch", async (_, init) => {
    const { state } = JSON.parse(init.body);
    assert.equal(state.case_id, "INTAKE-02");
    return Response.json({
      model: "typesafe/jev-1.14", provider: "typesafe",
      answers: { review_focus: { type: "choice", choice } }
    });
  });
  assert.equal((await (await call(review, env)).json()).focus.mode, "sign_in_required");
  assert.equal(remote.mock.callCount(), 0);
  const approved = await (await call(review, env, true)).json();
  assert.equal(approved.focus.mode, "live");
  assert.equal(approved.case.state, "Held for data quality");
  choice = "approve";
  const rejected = await (await call(review, env, true)).json();
  assert.equal(rejected.focus.mode, "invalid_provider_response");
  assert.deepEqual(rejected.case, approved.case);
  assert.equal(remote.mock.callCount(), 2);
});

