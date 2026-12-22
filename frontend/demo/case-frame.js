'use strict';

// The same three steps on every evidence page: what was read, which rule applies and what a person decides.
// Only a page with a case that somebody acts on has buttons. The others say that nothing is decided there.
window.HydroShieldFrame = (() => {
  const LIMITS = 'No data from an operating plant, measured plant baseline, customer, signed pilot, revenue or measured climate benefit yet. '
    + 'The satellite model that lost to a simple water index runs on two example images, for research only. It cannot decide a case.';
  const KINDS = {REAL: ['Real data', 'teal'], SYNTHETIC: ['Synthetic', 'neutral'], SIMULATED: ['Simulated', 'amber']};
  const RESEARCH = 'No decision here: research only.';
  const NO_PROCEDURE = 'No procedure applies. This is a research limit, not a plant rule.';
  const PAGES = {
    turbidity: {kind: 'REAL', source: 'USGS monitoring station, Louisiana, 2025', note: NO_PROCEDURE, person: RESEARCH},
    timing: {kind: 'REAL', source: 'USGS readings, 2025. The delivery times are simulated.', note: NO_PROCEDURE, person: RESEARCH},
    capacity: {kind: 'REAL', source: 'USGS readings, 2025 and 2026. The reviews are simulated.', note: NO_PROCEDURE, person: RESEARCH},
    flood: {kind: 'SYNTHETIC', source: 'Invented river gauge, case FLOOD-01', case: 'FLOOD-01'},
    water: {kind: 'SYNTHETIC', source: 'Invented chlorine sensor, case WATER-01', case: 'WATER-01'},
    cyber: {kind: 'SYNTHETIC', source: 'Invented sign-in log, case OT-01', note: 'No procedure text exists for this case. A site must supply its own.', own: true},
    evidence: {kind: 'REAL', source: 'Public satellite data, southern Brazil', rule: 'No local trigger. A satellite image alone cannot start a case.',
      note: 'No procedure applies. The layers still need an independent review.', person: RESEARCH},
    pilot: {kind: 'SIMULATED', source: 'Two invented pilot reports', note: 'No procedure applies. The target and the limits are proposals.',
      person: 'No decision here: simulated results only.'},
  };
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const line = (page, step, text) => { byId(`${page}-case-${step}-line`).textContent = text; };

  function step(page, number, name, title, ...children) {
    const id = `${page}-case-${name}`;
    const heading = make('h2', {id, tabIndex: -1}, make('span', {textContent: number}), ' · ', make('span', {textContent: title}));
    const part = make('section', {className: 'duty-step'}, heading, make('p', {className: 'duty-line', id: `${id}-line`}), ...children);
    part.setAttribute('aria-labelledby', id);
    return part;
  }

  // The same fields as in the agent conversation, so the shared view can fill them.
  function decisions(page) {
    const id = (name) => `${page}-case-${name}`;
    const gaps = [...byId('duty-gap').options].map((option) => new Option(option.text, option.value));
    return [
      make('div', {id: id('fields'), className: 'duty-fields', hidden: true},
        make('label', {}, 'Your alias ', make('input', {id: id('alias'), maxLength: 40, autocomplete: 'off', spellcheck: false})),
        make('label', {id: id('gap-label')}, 'What is missing? ', make('select', {id: id('gap')}, ...gaps))),
      make('ul', {id: id('choices'), className: 'duty-choices'}), make('p', {id: id('status'), role: 'status'})];
  }

  function build(page, setup) {
    const id = (name) => `${page}-case-${name}`;
    const [kind, tone] = KINDS[setup.kind];
    const acts = Boolean(setup.case || setup.own);
    const frame = make('div', {className: 'panel case-frame'},
      step(page, '1', 'reading', 'Reading', make('p', {className: 'muted'}, make('span', {className: `pill ${tone}`, textContent: kind}), ' ', make('span', {textContent: setup.source})),
        ...(acts ? [make('ul', {id: id('readings'), className: 'duty-readings'})] : [])),
      step(page, '2', 'rule', 'Rule', make('div', {id: id('passages')}),
        make('p', {id: id('source'), className: 'muted', hidden: !setup.note, textContent: setup.note ?? 'Demo scenario text, not an approved procedure. A site must supply its own.'})),
      step(page, '3', 'person', 'Human decision', ...(acts ? decisions(page) : [])));
    frame.dataset.translate = '';
    const intro = byId(page).querySelector('.page-intro');
    intro.dataset.translate = '';
    intro.after(frame);
    if (setup.rule) line(page, 'rule', setup.rule);
    if (setup.person) line(page, 'person', setup.person);
    if (setup.case) follow(page, setup.case);
  }

  // The card above the case shows its newest reading, never an earlier one.
  function residual({readings, met}) {
    const last = readings.at(-1);
    const missing = !last || last.value === null;
    byId('water-residual').textContent = missing ? 'Unreported' : last.value.toFixed(2);
    byId('water-residual').classList.toggle('below-limit', !missing && Boolean(met));
    byId('water-residual-source').textContent = missing ? '' : `${last.place} · ${last.at.slice(0, 10)} ${last.at.slice(11, 16)} UTC`;
    byId('water-residual-source').hidden = missing;
  }

  // A case that the agents review. The page reads where it stands. A review starts only when somebody asks for one.
  function follow(page, caseId) {
    const {mount, record} = window.HydroShieldDuty;
    const call = (...args) => window.HydroShieldAgentReview.call(...args);
    const start = make('button', {type: 'button', className: 'button subtle', textContent: 'Start a review', hidden: true});
    const view = mount(`${page}-case`, record, load);
    byId(`${page}-case-status`).before(start);

    async function load() {
      if (!['http:', 'https:'].includes(location.protocol)) {
        line(page, 'person', 'Open the dashboard from the local server to decide this case.');
        return;
      }
      try {
        const found = await call(`duty/${caseId}`);
        if (page === 'water') residual(found.view);
        const open = Boolean(found.run_id) && found.view.decision === null;
        view.show(found.run_id ? found : {...found, view: {...found.view, choices: []}});
        start.hidden = open;
      } catch (error) {
        line(page, 'person', error.message);
      }
    }

    start.addEventListener('click', async () => {
      start.disabled = true;
      try {
        window.HydroShieldAgentActivity.record(await call('review', 'POST', {case_id: caseId, question: ''}));
        window.HydroShieldCards.load();
        await load();
        byId(`${page}-case-person`).focus();
      } catch (error) {
        line(page, 'person', error.message);
      } finally {
        start.disabled = false;
      }
    });
    const look = () => { if (!byId(page).hidden) void load(); };
    new MutationObserver(look).observe(byId(page), {attributes: true, attributeFilter: ['hidden']});
    look();
  }

  for (const [page, setup] of Object.entries(PAGES)) if (byId(page)) build(page, setup);
  for (const place of document.querySelectorAll('.limits-line')) place.textContent = LIMITS;
  return {line};
})();
