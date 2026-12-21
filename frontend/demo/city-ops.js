'use strict';

// This panel belongs to the local municipal queue. The standalone demo stays offline.
(() => {
  if (!document.querySelector('meta[name="hs-cluster"][content="local"]')) return;
  const el = (key) => document.getElementById('city-' + key);
  const roles = window.HydroShieldRoles;
  const overview = document.getElementById('indicators');
  const panel = el('ops');
  overview.querySelector('.overview-cards').after(panel);
  panel.hidden = false;
  const set = (key, value) => {
    if (el(key).textContent !== value) el(key).textContent = value;
  };
  // Use normal dashboard navigation so the target page also loads its evidence.
  function showSection(page, target) {
    const focus = () => {
      if (location.hash !== '#' + page) return;
      target.open = true;
      target.querySelector('summary').focus();
      target.scrollIntoView({block:'center'});
    };
    if (location.hash === '#' + page) return focus();
    window.addEventListener('hashchange', focus, {once:true});
    location.hash = page;
  }
  document.getElementById('open-blumenau').addEventListener('click', () =>
    showSection('water', document.getElementById('case-blumenau')));
  const optics = window.HydroShieldOptical;
  const opticalPanel = document.getElementById('optical-history');
  const openTraining = document.getElementById('open-training');
  if (optics) {
    opticalPanel.hidden = false;
    document.getElementById('scene-viewer').before(opticalPanel);
    const pct = n => (100 * n).toFixed(2) + '%';
    const m = optics.methods;
    const labels = [
      ['lora', 'Original LoRA'], ['frozen', '+1 epoch · frozen'], ['unfrozen', '+1 epoch · unfrozen'],
      ['spectral', 'Spectral only'], ['fusion', 'LoRA + spectral'], ['mndwi', 'MNDWI · 0'],
      ['tuned_mndwi', 'MNDWI · ' + optics.cutoff],
    ];
    for (const [key, name] of labels) {
      const row = document.getElementById('optical-methods').insertRow();
      row.insertCell().textContent = name;
      for (const value of ['iou', 'recall', 'precision']) row.insertCell().textContent = pct(m[key][value]);
    }
    document.getElementById('optical-summary').textContent = 'On ' + optics.chips + ' images, water overlap rose from ' +
      pct(m.lora.iou) + ' for LoRA to ' + pct(m.fusion.iou) + ' with spectral inputs. Tuned MNDWI reached ' +
      pct(m.tuned_mndwi.iou) + '.';
    document.getElementById('optical-finding').textContent = 'Adding LoRA to the spectral model gained ' +
      ((m.fusion.iou - m.spectral.iou) * 100).toFixed(2) + ' points of overlap. It missed ' +
      pct(1 - m.fusion.recall) + ' of labelled water. Tuned MNDWI missed ' + pct(1 - m.tuned_mndwi.recall) +
      '. Both need review on a new flood.';
    for (const button of [openTraining, document.getElementById('training-shortcut')]) {
      button.addEventListener('click', () => showSection('evidence', opticalPanel));
    }
  } else {
    openTraining.hidden = document.getElementById('training-shortcut').hidden = true;
  }

  const report = window.HydroShieldMunicipal;
  function compareCrossings() {
    const study = report[el('threshold').value];
    const methods = study.methods;
    set('coverage', report.valid.toLocaleString('en') + ' of ' + report.slots.toLocaleString('en') +
      ' readings · ' + study.eligible.toLocaleString('en') + ' complete forecasts from below the band · 15 min ahead');
    el('methods').replaceChildren(...[['rust', 'Rust'], ['linear', 'Linear'], ['previous', 'Last value']].map(([key, name]) => {
      const m = methods[key];
      const row = document.createElement('tr');
      for (const cell of [name, m.warned + '/' + study.reachable, m.lead_min == null ? '—' : m.lead_min + ' min',
        m.false_windows, m.precision == null ? '—' : (m.precision * 100).toFixed(1) + '%']) {
        row.insertCell().textContent = cell;
      }
      return row;
    }));
    const diff = methods.rust.false_windows - methods.linear.false_windows;
    set('result', 'Rust produced ' + Math.abs(diff) + (diff > 0 ? ' more' : ' fewer') +
      ' false windows than linear extrapolation across ' + study.observed + ' observed crossings.');
  }
  if (report) {
    const energy = report.energy;
    const annual = energy.annual.Sydney;
    set('energy-bench', 'Sydney moved from ' + annual[0] + ' to ' + annual.at(-1) + ' kWh/m³ (' +
      energy.sydney_change_pct + '%, 2006/07–2010/11). Seoul recorded ' + energy.seoul +
      ' in 2020. Demo shifts use ' + energy.demo.reference.toFixed(2) + ' and ' + energy.demo.peak.toFixed(2) + ' kWh/m³.');
    el('threshold').addEventListener('change', compareCrossings);
    compareCrossings();
  } else {
    el('bench').hidden = true;
  }

  function badge(key, text, tone = 'neutral') {
    set(key, text);
    el(key).className = 'pill ' + tone;
  }
  const clock = (s) => new Date(s * 1000).toLocaleTimeString([], {hour12: false});
  const stamp = (s) => new Date(s * 1000).toLocaleString([], {hour12: false});
  const level = (mm) => (mm / 1000).toFixed(3) + ' m';
  const visible = () => !overview.hidden && !document.hidden;
  let current, timer, pending;
  let writing = false;

  function message(value) {
    set('message', value);
    el('message').hidden = !value;
  }

  function actions() {
    const review = current?.review;
    el('ack').hidden = !review || Boolean(review.ack_at) || !roles.can('acknowledge');
    el('sign').hidden = !review || Boolean(review.ack_at) || roles.current() !== 'everyone';
    el('ack').disabled = writing;
  }

  function warning() {
    const r = current?.review;
    const gauge = current?.signal?.river;
    const live = gauge && gauge.action !== 'withhold';
    const sample = live ? 'Current demo level ' + level(gauge.mm) + ' · ' + clock(current.signal.at) :
      'Monitor offline · forecast withheld';
    set('current', sample);
    if (r) {
      const late = r.escalated_at || current.now >= r.due;
      const status = r.ack_at ? 'Acknowledged' : r.escalated_at ? 'Supervisor review' : late ? 'Overdue' : 'Review due';
      badge('state', status, r.ack_at ? 'teal' : late ? 'rose' : 'amber');
      const lead = gauge?.lead;
      const trend = lead == null ? 'below 2.40 m through +15 min' :
        lead === 0 ? 'at or above 2.40 m' : '2.40 m in ~' + lead + ' min';
      set('trigger', live ? level(gauge.mm) + ' now · ' + trend : 'First trigger · ' + level(r.level_mm));
      set('current', 'First trigger · ' + level(r.level_mm) + (r.lead_min ?
        ' · projected crossing in ' + r.lead_min + ' simulated min' : ' · at or above 2.40 m'));
      const owner = r.ack_at ? 'Operator acknowledged at ' + clock(r.ack_at) :
        (r.escalated_at ? 'Flagged for supervisor · Operator acknowledgement due' :
          'Operator acknowledgement due by ' + clock(r.due));
      set('owner', owner + (live ? '' : ' · monitor offline'));
      set('receipt', 'Opened ' + stamp(r.opened) + ' · ' + r.waves + (r.waves === 1 ? ' wave' : ' waves') +
        ' · due ' + clock(r.due) + (r.escalated_at ? ' · flagged ' + stamp(r.escalated_at) : '') +
        (r.ack_at ? ' · acknowledged after ' + (r.ack_at - r.opened) + ' s' : ' · awaiting acknowledgement'));
    } else {
      badge('state', live ? 'Watching' : 'Unavailable');
      set('trigger', sample);
      set('owner', live ? 'Watching the 2.40 m band over 15 simulated minutes.' : 'Checking again automatically.');
      set('receipt', current ? 'No recorded review yet.' : 'Review queue unavailable.');
    }
    const totals = current?.totals;
    set('total', totals ? totals.opened + (totals.opened === 1 ? ' review · ' : ' reviews · ') + totals.seen + ' acknowledged · ' +
      totals.on_time + ' within 60 s' : '');
    actions();
    document.dispatchEvent(new CustomEvent('hs-city-warning', {detail: current}));
  }

  function budget() {
    const shift = current?.signal?.shifts[el('shift').value];
    const matched = shift?.status === 'matched';
    el('scenario').hidden = !matched;
    if (!matched) return set('budget', '');
    // These are one-hour intervals. The arithmetic describes a target, never a pump schedule.
    const target = Number(el('target').value);
    const excess = shift.hours.reduce((sum, [, kwh]) => sum + Math.max(0, kwh - target), 0);
    const capacity = shift.hours.length * target;
    const over = shift.kwh - capacity;
    set('budget', excess === 0 ? 'All three hours meet this target.' :
      excess + ' kWh above the hourly target. ' + (over > 0 ?
        'The full shift exceeds the ' + capacity + ' kWh budget by ' + over + ' kWh.' :
        'The full shift fits the ' + capacity + ' kWh budget.'));
  }

  function pump() {
    budget();
    const shifts = current?.signal?.shifts;
    const shift = shifts?.[el('shift').value];
    el('meters').replaceChildren();
    el('shift').disabled = !shift;
    if (!shift) {
      badge('change', 'Unavailable');
      set('ratio', 'Meter report unavailable');
      set('energy', 'Checking again automatically.');
      set('advice', 'No current comparison.');
      set('baseline', '');
      return;
    }
    const matched = shift.status === 'matched';
    const delta = shift.change_pct;
    const reference = shifts.reference;
    const reason = {gap: 'Missing hour', no_delivery: 'No delivery', unmatched: 'Different load'};
    badge('change', matched ? (delta > 0 ? '+' : '') + Number(delta.toFixed(1)) + '% vs reference' :
      reason[shift.status], matched ? delta > 0 ? 'amber' : 'teal' : 'neutral');
    set('ratio', shift.ratio == null ? 'Intensity unreported' : shift.ratio.toFixed(2) + ' kWh/m³');
    set('energy', shift.kwh == null ? 'Incomplete readings · shift totals withheld' :
      shift.kwh + ' kWh · ' + shift.m3 + ' m³ delivered · ' + shift.peak_kw + ' kW peak hourly average');
    const peak = shift.hours.find((row) => row[1] === shift.peak_kw);
    const advice = {
      observe: 'This shift matches the reference intensity.',
      review_peak: matched ? 'Check hour ' + (peak[0] + 1) + ' with the energy team. The shift used ' +
        Number(shift.difference_kwh.toFixed(1)) + ' kWh above the matched reference.' : '',
      match_load: 'Find a shift with similar demand and head before comparing energy use.',
      check_meter: 'Recover the missing meter pair before comparing shifts.',
      check_flow: 'Verify the flow meter and delivery record before calculating intensity.',
    };
    set('advice', advice[shift.action]);
    for (const [i, kwh] of reference.hours) {
      const row = document.createElement('tr');
      const hour = shift.hours.find(([slot]) => slot === i);
      for (const value of [i + 1, hour?.[1], hour?.[2], hour?.[3], kwh]) {
        const cell = document.createElement('td');
        cell.textContent = value ?? '—';
        row.append(cell);
      }
      el('meters').append(row);
    }
    set('baseline', 'Reference · ' + reference.ratio.toFixed(2) +
      ' kWh/m³ at 100 m³ per hour and 40 m head. Each hour must match volume within 10% and head within 5%.');
  }

  async function call(options) {
    const response = await fetch('/demo/cluster/city', {cache: 'no-store', redirect: 'error', ...options});
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }

  async function refresh() {
    clearTimeout(timer);
    pending?.abort();
    if (!visible() || writing) return;
    const request = new AbortController();
    pending = request;
    try {
      const data = await call({signal: AbortSignal.any([request.signal, AbortSignal.timeout(10000)])});
      if (request.signal.aborted) return;
      if (!data.exercise) throw new Error('Wrong source');
      current = data;
    } catch {
      if (request.signal.aborted) return;
      current = null;
    }
    warning();
    pump();
    timer = setTimeout(() => { void refresh(); }, 5000);
  }

  async function acknowledge() {
    const review = current?.review;
    if (writing || !review || review.ack_at || !roles.can('acknowledge')) return;
    writing = true;
    pending?.abort();
    actions();
    message('');
    try {
      const receipt = await call({method: 'POST', headers: {'Content-Type': 'application/json'},
        signal: AbortSignal.timeout(12000),
        body: JSON.stringify({action: 'acknowledge', wave: review.wave, last_wave: review.last_wave})});
      if (!receipt.ack_at || receipt.wave !== review.wave) throw new Error('No receipt');
      current.review = receipt;
      warning();
    } catch (error) {
      message(error.message === '409' ? 'The wave changed. Check the updated review.' :
        'Could not confirm acknowledgement. Check the review log and sign-in.');
    } finally {
      writing = false;
      actions();
      void refresh();
    }
  }

  for (const [button, target] of [['history', 'log'], ['compare', 'plan']]) {
    el(button).addEventListener('click', () => {
      el(target).hidden = !el(target).hidden;
      el(button).setAttribute('aria-expanded', String(!el(target).hidden));
    });
  }
  el('sign').addEventListener('click', (event) => {
    event.stopPropagation();
    const button = document.getElementById('role-button');
    if (button.getAttribute('aria-expanded') !== 'true') button.click();
    document.querySelector('[data-account="demo-operator"]')?.focus();
  });
  el('target').addEventListener('change', budget);
  el('shift').addEventListener('change', pump);
  el('ack').addEventListener('click', () => { void acknowledge(); });
  el('wave').addEventListener('click', () => {
    const source = document.getElementById('river-source');
    source.value = 'demo';
    source.dispatchEvent(new Event('change'));
    location.hash = 'flood';
  });
  roles.watch(() => { actions(); message(''); });
  new MutationObserver(() => { void refresh(); }).observe(overview, {attributes: true, attributeFilter: ['hidden']});
  document.addEventListener('visibilitychange', () => { void refresh(); });
  void refresh();
})();
