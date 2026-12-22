'use strict';

window.HydroShieldAgentReview = (() => {
  const MODES = {AI_ASSISTED: 'AI-assisted', RULES_ONLY: 'Rules only', RULES_FALLBACK: 'Rules fallback'};
  const byId = (id) => document.getElementById(id);
  const IMAGE_NOTE = byId('image-check-result').textContent;
  let loaded = false;
  let cameraHost = 'Camera model';
  let browserKey = ''; // Hosted demo only. Never stored, so a reload forgets it.
  let liveSteps = false; // True where the service saves each step at once.
  let onKeyChange = () => {};

  const keyHeader = () => (browserKey ? {'X-AI-Key': browserKey} : {});

  async function call(name, method = 'GET', body) {
    const options = {method, cache: 'no-store', headers: keyHeader()};
    if (body) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    const response = await fetch(`/agents/api/${name}`, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof data.detail === 'string' ? data.detail : null;
      throw Object.assign(new Error(data.error || detail || 'The agent service is not available.'), {traceId: data.trace_id});
    }
    return data;
  }

  function say(text, failed = false) {
    for (const id of ['byok-status', 'agent-status']) {
      byId(id).textContent = text;
      byId(id).classList.toggle('byok-error', failed);
    }
  }

  function showKey(source, provider = null) {
    const own = source === 'session' || source === 'browser';
    const active = own || source === 'server';
    const pill = byId('byok-state');
    pill.textContent = own ? 'Your key is active' : active ? 'Environment key active' : 'No key';
    pill.className = `pill ${active ? 'teal' : 'amber'}`;
    byId('byok-forget').hidden = !own;
    onKeyChange({active, own, provider});
  }

  function showModel(provider, model) {
    byId('byok-model').textContent = provider ? `${model} from ${provider}` : 'fixed rules until you add a key';
  }

  // The Hydro chat uses these too, so there is only one copy of the key.
  async function useKey(key) {
    browserKey = '';
    const {key_source: source, provider, model} = await call('key', 'POST', {key});
    if (source === 'browser') browserKey = key;
    showKey(source, provider);
    showModel(provider, model);
    return provider;
  }

  async function forgetKey() {
    browserKey = '';
    showKey((await call('key', 'DELETE')).key_source);
    showModel();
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

  function describeSource(scene) {
    const source = scene.provenance;
    if (!source.images) return [`Image source: ${source.source}.`, scene.source_notice].filter(Boolean).join(' ');
    const images = source.images.map((image) =>
      `${image.id}, taken ${image.taken_at_utc.slice(0, 16).replace('T', ' ')} UTC, ${image.tile_cloud_percent}% cloud across the full tile`);
    return `Image source: ${source.source}, ${source.level}. ${images.join('; ')}. ${(100 * source.clear_share).toFixed(1)}% of this view is free of cloud, and only that part is compared.`;
  }

  function showMaps(scene, testResult) {
    const percent = (value) => `${(100 * value).toFixed(1)}%`;
    byId('satellite-summary').textContent = `Public Sentinel-2 image, USA, ${scene.observed}. This scene shows ${scene.title}. Blue marks water. Compared with the expert label, the trained model overlaps ${percent(scene.reference.model_iou)} and the water index ${percent(scene.reference.index_iou)}. ${testResult} Model loaded from ${scene.model_source}, ${scene.latency_ms} ms. Contains modified Copernicus Sentinel data 2019. Expert label from Sen1Floods11.`;
    byId('satellite-source').textContent = describeSource(scene);
    byId('satellite-maps').replaceChildren(...scene.images.map((image) => {
      const figure = document.createElement('figure');
      const caption = Object.assign(document.createElement('figcaption'), {textContent: image.label});
      figure.append(Object.assign(new Image(), {src: image.src, alt: `${image.label} for ${scene.scene_id}`}), caption);
      return figure;
    }));
    byId('image-check').dataset.scene = scene.scene_id;
    byId('image-check-result').textContent = IMAGE_NOTE;
    byId('satellite-view').hidden = false;
  }

  function showReview(result) {
    byId('agent-mode').textContent = MODES[result.mode];
    byId('agent-mode').className = `pill ${result.mode === 'AI_ASSISTED' ? 'teal' : 'neutral'}`;
    byId('agent-hold').hidden = !result.hold;
    byId('agent-action').textContent = result.action_text;
    byId('agent-notice').textContent = result.notice;
    byId('agent-answer').textContent = result.answer;
    byId('agent-answer').hidden = !result.answer;
    byId('agent-facts').replaceChildren(...result.cited.map((id) =>
      Object.assign(document.createElement('li'), {textContent: `${id}: ${result.facts[id]}`})));
    byId('agent-concern').textContent = result.trace.find((step) => step.agent === 'challenger').detail;
    byId('agent-reasons').replaceChildren(...result.reasons.map((item) =>
      Object.assign(document.createElement('li'), {textContent: `${item.claim} (${item.cites.join(', ')})`})));
    byId('agent-reasons-row').hidden = !result.reasons.length;
    byId('agent-vision-label').textContent = result.case_id.startsWith('SAT-') ? 'Flood model (satellite)' : cameraHost;
    byId('agent-vision').textContent = result.facts.V1;
    byId('agent-usage').textContent = result.usage.map((item) =>
      `${item.agent}: ${item.model}, ${item.cached ? 'earlier answer reused' : `${item.latency_ms} ms, ${item.tokens ?? '?'} tokens`}`).join(' · ');
    byId('agent-result').hidden = false;
    byId('agent-result-title').focus();
  }

  function setButtons(disabled) {
    for (const button of document.querySelectorAll('#byok-panel button, #agent-form button')) button.disabled = disabled;
  }

  async function load() {
    if (loaded) return;
    try {
      if (!['http:', 'https:'].includes(location.protocol)) {
        throw new Error('Open the dashboard from the local server to use your key.');
      }
      const data = await call('state');
      showKey(data.key_source, data.provider);
      cameraHost = `Camera model (${data.camera_model_host})`;
      byId('records-note').textContent = data.records_note;
      byId('records-note').hidden = !data.records_note;
      byId('records-panel').classList.toggle('exports-off', !data.exports);
      if (data.key_mode === 'header') {
        byId('byok-hint').textContent = 'Your key stays in this tab. It passes through this site’s server to the AI provider with each request and is never saved. Reloading the page forgets it. Use a key with a low credit limit.';
      }
      byId('agent-case').replaceChildren(...data.cases.map((item) =>
        new Option(`${item.case_id}: ${item.facts.C1}`, item.case_id)),
        ...data.satellite.scenes.filter(() => data.satellite.status !== 'UNAVAILABLE').map((id) =>
          new Option(`${id}: Satellite water map from the trained model (research only)`, id)));
      showModel(data.provider, data.model);
      const adk = byId('agent-engine').querySelector('[value="adk"]');
      adk.disabled = !data.engines.adk;
      liveSteps = data.live_steps;
      setButtons(false);
      say('');
      loaded = true;
    } catch (error) {
      byId('byok-state').textContent = 'Unavailable';
      setButtons(true);
      say(error.message, true);
    }
  }

  byId('byok-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const key = byId('byok-key').value.trim();
    byId('byok-key').value = '';
    void busy(event.currentTarget, 'Checking the key…', async () => {
      say(`${await useKey(key)} key accepted. Run the agents on a case.`);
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

  byId('image-check').addEventListener('click', async (event) => {
    const button = event.currentTarget;
    const result = byId('image-check-result');
    button.disabled = true;
    result.textContent = 'The AI is looking at the image…';
    try {
      const reply = await call('image-check', 'POST', {scene_id: button.dataset.scene});
      const percent = (value) => `${(100 * value).toFixed(1)}%`;
      result.textContent = `${reply.text} The water index marks ${percent(reply.index_water)} of the image. Research only: the case stays on hold. ${reply.usage.model}, ${reply.usage.latency_ms} ms.`;
    } catch (error) {
      result.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  byId('agent-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const question = byId('agent-question').value;
    void busy(event.currentTarget, 'Agents are reviewing the case…', async () => {
      byId('agent-result').hidden = true;
      const caseId = byId('agent-case').value;
      const result = await window.HydroShieldTeam.follow(caseId, liveSteps, () => call('review', 'POST',
        {case_id: caseId, question, engine: byId('agent-engine').value}).catch((error) => {
        if (!error.traceId) throw error;
        say('One step did not finish. Continuing from the last finished step…');
        return call(`runs/${error.traceId}/resume`, 'POST', {question});
      }));
      byId('satellite-view').hidden = true;
      if (result.case_id.startsWith('SAT-')) showMaps(await call('satellite', 'POST', {scene_id: result.case_id}), result.facts.M4);
      showReview(result);
      window.HydroShieldAgentActivity.record(result);
      say(`Review of ${result.case_id} is ready for your decision.`);
      void window.HydroShieldRuns.load();
      window.HydroShieldCards.load();
    });
  });

  byId('agent-decide-link').addEventListener('click', (event) => {
    event.preventDefault();
    byId('duty-person').focus();
  });

  return {load, choose: (id) => { byId('agent-case').value = id; }, call, keyHeader, useKey, forgetKey, watchKey: (listener) => { onKeyChange = listener; }};
})();
