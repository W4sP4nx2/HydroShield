'use strict';

window.HydroShieldAgentReview = (() => {
  const MODES = {AI_ASSISTED: 'AI-assisted', RULES_ONLY: 'Rules only', RULES_FALLBACK: 'Rules fallback'};
  const byId = (id) => document.getElementById(id);
  let loaded = false;
  let reviewId = null;
  let browserKey = ''; // Hosted demo only. Never stored, so a reload forgets it.
  let onKeyChange = () => {};

  async function call(name, method = 'GET', body) {
    const options = {method, cache: 'no-store', headers: {}};
    if (browserKey) options.headers['X-OpenRouter-Key'] = browserKey;
    if (body) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    const response = await fetch(`/agents/api/${name}`, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof data.detail === 'string' ? data.detail : null;
      throw new Error(data.error || detail || 'The agent service is not available.');
    }
    return data;
  }

  function say(text, failed = false) {
    byId('byok-status').textContent = text;
    byId('byok-status').classList.toggle('byok-error', failed);
  }

  function showKey(source) {
    const own = source === 'session' || source === 'browser';
    const active = own || source === 'server';
    const pill = byId('byok-state');
    pill.textContent = own ? 'Your key is active' : active ? 'Server key active' : 'No key';
    pill.className = `pill ${active ? 'teal' : 'amber'}`;
    byId('byok-forget').hidden = !own;
    onKeyChange({active, own});
    byId('provider-access').textContent = active
      ? 'On for agent review of synthetic cases' : 'Off until you add a key';
  }

  // The Hydro chat uses these too, so there is only one copy of the key.
  async function useKey(key) {
    browserKey = '';
    const {key_source: source} = await call('key', 'POST', {key});
    if (source === 'browser') browserKey = key;
    showKey(source);
  }

  async function forgetKey() {
    browserKey = '';
    showKey((await call('key', 'DELETE')).key_source);
  }

  async function busy(form, text, work) {
    const buttons = [...form.querySelectorAll('button')];
    for (const button of buttons) button.disabled = true;
    say(text);
    try {
      await work();
    } catch (error) {
      say(error.message, true);
    } finally {
      for (const button of buttons) button.disabled = false;
    }
  }

  function showMaps(scene, testResult) {
    const percent = (value) => `${(100 * value).toFixed(1)}%`;
    byId('satellite-summary').textContent = `Public Sentinel-2 image, USA, ${scene.observed}. This scene shows ${scene.title}. Blue marks water. Compared with the expert label, the trained model overlaps ${percent(scene.reference.model_iou)} and the water index ${percent(scene.reference.index_iou)}. ${testResult} Model loaded from ${scene.model_source}, ${scene.latency_ms} ms. Contains modified Copernicus Sentinel data 2019, from Sen1Floods11.`;
    byId('satellite-maps').replaceChildren(...scene.images.map((image) => {
      const figure = document.createElement('figure');
      const caption = Object.assign(document.createElement('figcaption'), {textContent: image.label});
      figure.append(Object.assign(new Image(), {src: image.src, alt: `${image.label} for ${scene.scene_id}`}), caption);
      return figure;
    }));
    byId('satellite-view').hidden = false;
  }

  function showReview(result) {
    reviewId = result.review_id;
    byId('agent-mode').textContent = MODES[result.mode];
    byId('agent-mode').className = `pill ${result.mode === 'AI_ASSISTED' ? 'teal' : 'neutral'}`;
    byId('agent-hold').hidden = !result.hold;
    byId('agent-action').textContent = result.action_text;
    byId('agent-notice').textContent = result.notice;
    byId('agent-answer').textContent = result.answer;
    byId('agent-answer').hidden = !result.answer;
    byId('agent-facts').replaceChildren(...result.cited.map((id) =>
      Object.assign(document.createElement('li'), {textContent: `${id}: ${result.facts[id]}`})));
    byId('agent-concern').textContent = result.concern ? result.concern.text : 'Runs only with a key.';
    byId('agent-vision').textContent = result.facts.V1;
    byId('agent-usage').textContent = result.usage.map((item) =>
      `${item.agent}: ${item.model}, ${item.latency_ms} ms, ${item.tokens ?? '?'} tokens`).join(' · ');
    byId('agent-receipt').textContent = '';
    byId('agent-decision-form').hidden = false;
    byId('agent-result').hidden = false;
    byId('agent-result-title').focus();
  }

  async function load() {
    if (loaded) return;
    try {
      if (!['http:', 'https:'].includes(location.protocol)) {
        throw new Error('Open the dashboard from the local server to use your key.');
      }
      const data = await call('state');
      showKey(data.key_source);
      if (data.key_mode === 'header') {
        byId('byok-hint').textContent = 'Your key stays in this tab. It passes through this site’s server to OpenRouter with each request and is never saved. Reloading the page forgets it. Use a key with a low credit limit.';
      }
      byId('agent-case').replaceChildren(...data.cases.map((item) =>
        new Option(`${item.case_id}: ${item.facts.C1}`, item.case_id)),
        ...data.satellite.scenes.filter(() => data.satellite.status !== 'UNAVAILABLE').map((id) =>
          new Option(`${id}: Satellite water map from the trained model (research only)`, id)));
      byId('byok-model').textContent = `${data.model} through ${data.provider}`;
      byId('byok-panel').querySelectorAll('button').forEach((button) => { button.disabled = false; });
      say('');
      loaded = true;
    } catch (error) {
      byId('byok-state').textContent = 'Unavailable';
      byId('byok-panel').querySelectorAll('button').forEach((button) => { button.disabled = true; });
      say(error.message, true);
    }
  }

  byId('byok-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const key = byId('byok-key').value.trim();
    byId('byok-key').value = '';
    void busy(event.currentTarget, 'Checking the key with OpenRouter…', async () => {
      await useKey(key);
      say('Key accepted. Run the agents on a case.');
    });
  });

  byId('byok-forget').addEventListener('click', () => {
    forgetKey().then(() => say('Key removed from memory.')).catch((error) => say(error.message, true));
  });

  byId('pipeline-run').addEventListener('click', (event) => {
    void busy(event.currentTarget.parentElement, 'Testing the model and the data pipeline…', async () => {
      const model = await call('live-test', 'POST', {route: 'strict'});
      byId('pipeline-model').textContent = model.status === 'PASS'
        ? `Passed. ${model.resolved_model} through ${model.reported_provider}, ${model.latency_ms} ms.`
        : `Failed. ${model.hint}`;
      const focus = await call('review-focus', 'POST', {});
      byId('pipeline-focus').textContent = focus.status === 'ACCEPTED'
        ? `Passed. The AI chose the next gap to review: ${focus.next_action}`
        : `Used the local default. ${focus.hint}`;
      byId('pipeline-result').hidden = false;
      const passed = model.status === 'PASS' && focus.status === 'ACCEPTED';
      say(passed ? 'Both checks passed.' : 'At least one check did not pass.', !passed);
    });
  });

  byId('agent-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const question = byId('agent-question').value;
    void busy(event.currentTarget, 'Agents are reviewing the case…', async () => {
      byId('agent-result').hidden = true;
      const result = await call('review', 'POST', {case_id: byId('agent-case').value, question});
      byId('satellite-view').hidden = true;
      if (result.case_id.startsWith('SAT-')) showMaps(await call('satellite', 'POST', {scene_id: result.case_id}), result.facts.M4);
      showReview(result);
      say(`Review of ${result.case_id} is ready for your decision.`);
    });
  });

  byId('agent-decision-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const decision = event.submitter?.value;
    if (!decision) return;
    void busy(form, 'Recording your decision…', async () => {
      const record = await call('decision', 'POST',
        {review_id: reviewId, decision, reviewer: byId('agent-reviewer').value});
      form.hidden = true;
      const verb = record.decision === 'APPROVE' ? 'Approved' : 'Rejected';
      byId('agent-receipt').textContent = `${verb} by ${record.reviewer}. Receipt ${record.record_sha256.slice(0, 16)}. Simulation only: nothing was sent.`;
      say('Decision recorded.');
    });
  });

  return {load, call, useKey, forgetKey, watchKey: (listener) => { onKeyChange = listener; }};
})();
