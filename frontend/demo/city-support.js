'use strict';

// Local operator walkthrough. Only explicit confirmation starts a review.
// Never attach the optional model key from Technical settings.
(() => {
  if (!document.querySelector('meta[name="hs-cluster"][content="local"]')) return;
  const byId = id => document.getElementById(id);
  const roles = window.HydroShieldRoles;
  const node = (tag, textContent, className = '') => Object.assign(document.createElement(tag), {textContent, className});
  const engine = node('select', '');
  engine.id = 'support-engine';
  engine.setAttribute('aria-label', 'Hydro mode');
  engine.append(new Option('Policy search', 'search'), new Option('LangGraph', 'langgraph'),
    new Option('Google ADK', 'adk'), Object.assign(new Option('Gemini · off', 'gemini'), {disabled:true}));
  byId('hydro-mode').replaceWith(engine);
  const guidance = node('p', '', 'hydro-note support-guide');
  engine.closest('.hydro-head').after(guidance);
  const help = node('details', '', 'support-help');
  help.append(node('summary', 'How Hydro checks a case'),
    node('p', 'Qdrant matches a demo policy or case. LangGraph and Google ADK can then verify evidence, check citations and hold a review for a person.'),
    node('p', 'Source checks matched 7 of 7 short prompts and 4 of 7 reworded prompts. Use a case ID when in doubt. No drinking-water verdicts.'));
  guidance.after(help);
  const scenarios = {
    'FLOOD-01': ['Rising river', 'River rising fast', 'Field verification lead', 'Confirm the gauge and request a field check.'],
    'WATER-01': ['Contamination signal', 'Suspected contamination', 'Qualified laboratory', 'Confirmation sample missing.'],
    'INTAKE-02': ['Sensor gap', 'Missing intake reading', 'OT lead', 'Check the missing reading and the stale feed.'],
    'SAT-01': ['Satellite 01', 'Why is SAT-01 on hold?', 'Satellite analyst', 'Compare the water map and reference label.'],
    'SAT-02': ['Satellite 02', 'Why is SAT-02 on hold?', 'Satellite analyst', 'Inspect false water before any referral.'],
    'Wastewater quality': ['Pollution', 'Pollution at outfall', 'Water quality analyst', 'The BOD result is out of date. Check the sample time and reporting period.'],
    'ALARM-01': ['Two OT alarms', 'OT cyber alarm', 'OT lead', 'Stale sensor and communication fault. Check each alarm separately. Cyber incident unconfirmed. Gemini is off.'],
    tsunami: ['Tsunami', 'Is there a tsunami warning?', '', ''],
  };
  const filed = new Map();
  const pending = new Set();
  let version = 0;

  async function call(path, payload) {
    const response = await fetch('/agents/api/' + path, {
      cache:'no-store', redirect:'error', signal:AbortSignal.timeout(45000),
      ...(payload && {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)}),
    });
    if (!response.ok) throw new Error('Local evidence unavailable. Check the agent service.');
    return response.json();
  }

  async function available() {
    const state = await call('state');
    if (state.key_mode !== 'header' || state.key_source !== null) {
      throw new Error('Free mode unavailable. No request sent to a model.');
    }
    return state;
  }

  function update() {
    guidance.textContent = engine.value === 'search' ? 'Qdrant · Search demo policies and cases locally.'
      : 'Check the source, verify the owner, then create a held review. Fixed rules · No AI calls.';
    for (const card of document.querySelectorAll('.support-draft')) {
      const button = card.querySelector('button');
      if (!button) continue;
      const id = card.dataset.case;
      const receipt = filed.get(id);
      const enabled = roles.can('view') && engine.value !== 'search';
      if (!receipt && !pending.has(id) && card.dataset.ready) {
        card.querySelector('[role=status]').textContent = card.dataset.evidence + ' · ' + engine.selectedOptions[0].textContent;
      }
      button.disabled = Boolean(receipt) || pending.has(id) || !enabled || !card.dataset.ready;
      button.textContent = receipt ? (receipt.startsWith('Unconfirmed') ? 'Check history' : 'Review created') : pending.has(id) ? 'Checking…' :
        engine.value === 'search' ? 'Choose an engine' : !enabled ? 'Checking permissions' : 'Create review';
      if (receipt) card.querySelector('[role=status]').textContent = receipt;
    }
  }
  roles.watch(update);
  engine.addEventListener('change', () => {
    update();
    byId('hydro-input').focus();
  });
  update();

  async function submit(card, key, name) {
    const id = card.dataset.case;
    if (pending.has(id) || filed.has(id) || !roles.can('view') || !card.dataset.ready) return;
    const status = card.querySelector('[role=status]');
    let sent = false;
    pending.add(id);
    update();
    try {
      const state = await available();
      if (!state.engines[key] || !roles.can('view')) {
        status.textContent = 'Engine unavailable. Recheck the source and engine.';
        delete card.dataset.ready;
        return;
      }
      if (card.dataset.camera && !currentDrawing()) {
        status.textContent = 'Camera evidence changed. Review withheld. Recheck the drawing.';
        delete card.dataset.ready;
        return;
      }
      if (!id.startsWith('SAT-') && !state.cases.some(c => c.case_id === id &&
          c.evidence_sha256 === card.dataset.digest && c.state === 'HELD')) {
        status.textContent = 'Evidence changed. Ask Hydro again.';
        delete card.dataset.ready;
        return;
      }
      const question = card.dataset.camera ? 'Review the synthetic river readings. Drawn mask is illustrative only.' :
        'Which evidence still needs review?';
      sent = true;
      const result = await call('review', {case_id:id, engine:key, question});
      if (result.case_id !== id || result.evidence_sha256 !== card.dataset.digest || !result.review_id || result.mode !== 'RULES_ONLY' ||
          !result.hold || result.human_decision !== 'AWAITING') throw new Error();
      const vision = result.facts.V1 || '';
      filed.set(id, name + ' · Held for a person. ' + result.action_text + ' ' + vision +
        ' Review ' + result.review_id + '. Open the bell to follow the case.');
      window.HydroShieldAgentActivity.record(result);
      void window.HydroShieldRuns.load();
      void window.HydroShieldCards.load();
    } catch {
      // A timeout can occur after the run was saved. Avoid unintentional duplicate writes.
      if (sent) filed.set(id, 'Unconfirmed. Check the bell and run history before retrying.');
      else {
        delete card.dataset.ready;
        status.textContent = 'Service unavailable. No review sent. Ask again when ready.';
      }
    } finally {
      pending.delete(id);
      update();
    }
  }

  async function draft(item, reply, message, key, name, turn) {
    if (reply.scope !== 'ANSWERED' || key === 'search') return;
    const heading = reply.sources[0]?.heading.split(' > ').pop() || '';
    const id = heading.startsWith('SAT-01 and SAT-02') ? (/SAT-02/i.test(message) ? 'SAT-02' : 'SAT-01')
      : Object.keys(scenarios).find(k => heading.startsWith(k + ':') || (k === 'Wastewater quality' && heading.startsWith(k)));
    if (!id) return;
    const details = node('details', '', 'support-source');
    details.append(node('summary','Source · ' + heading.split(':')[0]), ...item.children);
    item.append(details);
    const [, , owner, advice] = scenarios[id];
    const card = node('section', '', 'support-draft');
    card.dataset.case = id;
    const status = node('p', '', 'muted');
    status.setAttribute('role','status');
    card.append(node('strong', id + ' · ' + owner), node('p', advice), status);
    item.prepend(card);
    if (id === 'FLOOD-01') {
      const drawing = currentDrawing();
      card.append(node('p', drawing ? 'Drawn example · ' + drawing : 'Drawing excluded · stale or uncertain frame.', 'muted'));
      if (drawing) card.dataset.camera = 'current';
    }
    if (id === 'Wastewater quality' || id === 'ALARM-01') {
      status.textContent = 'Support only · No matching case workflow. No referral sent.';
      return;
    }
    status.textContent = 'Verifying case evidence…';
    try {
      const state = await available();
      if (!state.engines[key]) throw new Error();
      let evidence;
      if (id.startsWith('SAT-')) {
        if (!state.satellite.scenes.includes(id)) throw new Error();
        const scene = await call('satellite', {scene_id:id});
        if (scene.scene_id !== id || scene.status !== 'RESEARCH_ONLY' || !scene.evidence_sha256) throw new Error();
        const pct = x => (x * 100).toFixed(1) + '%';
        card.dataset.digest = scene.evidence_sha256;
        evidence = 'Research scene · Model water ' + pct(scene.model_water) + ' · Index water ' + pct(scene.index_water);
      } else {
        const record = state.cases.find(c => c.case_id === id);
        if (record?.data_class !== 'SYNTHETIC' || record.state !== 'HELD' || !record.evidence_sha256) throw new Error();
        card.dataset.digest = record.evidence_sha256;
        const last = record.facts.R3 || record.facts.R2;
        card.insertBefore(node('p', last), status);
        evidence = 'Demo · Held · Evidence ' + record.evidence_sha256.slice(0, 8);
      }
      if (turn !== version) return;
      card.dataset.evidence = evidence;
      status.textContent = evidence + ' · ' + name;
      const button = node('button', 'Create review', 'button primary');
      button.type = 'button';
      button.addEventListener('click', () => void submit(card, engine.value, engine.selectedOptions[0].textContent));
      card.dataset.ready = 'true';
      card.append(button);
      update();
    } catch {
      status.textContent = 'Cannot verify this case or engine. Review withheld.';
    }
  }

  function currentDrawing() {
    if (byId('flood-scenario').value !== 'current' || byId('flood-mask').disabled) return '';
    return byId('flood-mask-result').textContent.split('.')[0];
  }

  function bind(open) {
    // A board shortcut only searches the existing local policy library.
    window.HydroShieldSupport.explain = id => {
      if (!['FLOOD-01','WATER-01','INTAKE-02','SAT-01','SAT-02'].includes(id)) return;
      engine.value = 'search';
      update();
      open('Why is ' + id + ' on hold?');
    };
    const bulletin = byId('case-blumenau');
    bulletin.hidden = false;
    byId('policy-comparison').addEventListener('click', () => {
      engine.value = 'search';
      update();
      open('What is the turbidity policy?');
    });
    const drawing = node('button', 'Review example', 'button subtle');
    drawing.id = 'support-camera';
    drawing.type = 'button';
    byId('flood-mask').after(drawing);
    const check = () => {
      drawing.disabled = !currentDrawing();
      drawing.textContent = drawing.disabled ? 'Drawing withheld' : 'Review example';
    };
    byId('flood-scenario').addEventListener('change', () => queueMicrotask(check));
    window.addEventListener('DOMContentLoaded', check);
    drawing.addEventListener('click', () => {
      if (!currentDrawing()) return;
      if (engine.value === 'search') engine.value = 'langgraph';
      update();
      open('Why is FLOOD-01 on hold?');
    });
    for (const [view, ids] of Object.entries({
      flood:['FLOOD-01','tsunami'], water:['WATER-01','INTAKE-02','Wastewater quality'],
      cyber:['ALARM-01'], evidence:['SAT-01','SAT-02'],
    })) {
      const row = node('div', '', 'support-tools');
      row.dataset.keep = '';
      const choice = node('select', '');
      choice.setAttribute('aria-label', 'Support example');
      ids.forEach(id => choice.append(new Option(scenarios[id][0], id)));
      row.append(node('span', 'Demo', 'muted'));
      if (view === 'evidence') {
        // Respect the existing scene picker, including its second scene.
        choice.value = byId('scene-choice').value;
        byId('scene-choice').addEventListener('change', event => { choice.value = event.target.value; });
      } else if (ids.length > 1) row.append(choice);
      else row.append(node('span', scenarios[ids[0]][0]));
      const trigger = node('button', 'Ask Hydro', 'button subtle');
      trigger.type = 'button';
      trigger.addEventListener('click', () => {
        const scenario = scenarios[choice.value];
        if (!scenario) return;
        if (engine.value === 'search') engine.value = 'langgraph';
        update();
        open(scenario[1]);
      });
      row.append(trigger);
      byId(view).querySelector('.page-intro').append(row);
    }
  }

  window.HydroShieldSupport = {
    bind, available, call,
    async ask(payload, item) {
      const key = engine.value;
      const name = engine.selectedOptions[0].textContent;
      const turn = ++version;
      await available();
      const reply = await call('hydro/chat', payload);
      return {reply, render:() => draft(item, reply, payload.message, key, name, turn)};
    },
  };
})();
