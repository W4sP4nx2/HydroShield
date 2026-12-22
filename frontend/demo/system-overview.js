'use strict';

// System overview: what is running, what the AI has done and the recent events. The server decides who may see the events.
window.HydroShieldSystem = (() => {
  const PARTS = {dashboard: 'Dashboard', agents: 'Agents', contracts: 'Typed messages', hydro_search: 'Hydro search', flood_model: 'Flood model',
    record_store: 'Record log', model_service: 'Camera service'};
  const REASONS = {QUOTA: 'quota used up', RATE_LIMIT: 'too many calls', OVERLOADED: 'overloaded', INVALID_KEY: 'key not accepted', TIMEOUT: 'no answer in time',
    CONNECTION: 'not reached', BAD_ANSWER: 'answer discarded', TOKEN_LIMIT: 'token limit', OTHER: 'other'};
  const BLOCKS = {request: 'Request', ai_call: 'AI call', plan: 'Plan', evidence: 'Evidence', satellite: 'Satellite', vision: 'Vision', brief: 'Brief',
    research: 'Research team', triage: 'Triage', challenger: 'Challenger', citations: 'Citation check', guardrail: 'Guardrail', review: 'Review coordinator', person: 'Person', handoff: 'Handoff', log: 'Log'};
  const RESULTS = {DONE: 'Done', ANSWERED: 'Answered', FAILED: 'Failed', TIMED_OUT: 'Timed out', WAITING: 'Waiting for a person', REFUSED: 'Refused',
    REJECTED: 'Broke its contract', EVENT_REFUSED: 'Event left out'};
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const KEYS = {request: 'Your own key, in this tab', session: 'Your own key, for this session', environment: 'From this server’s environment', none: 'Fixed rules decide'};
  const get = async (address, headers = {}) => {
    const response = await fetch(address, {cache: 'no-store', headers});
    const data = await response.json().catch(() => ({}));
    return {ok: response.ok, data};
  };
  const number = (value) => value.toLocaleString('en');
  const list = (entries) => entries.filter(([, count]) => count > 0).map(([name, count]) => `${name} ${number(count)}`).join(', ');

  function age(seconds) {
    const [days, hours, minutes] = [Math.floor(seconds / 86400), Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60];
    return days ? `${days} d ${hours} h` : hours ? `${hours} h ${minutes} min` : `${minutes} min`;
  }

  function tile(name, value, detail) {
    return make('article', {className: 'stat'}, make('span', {className: 'stat-name', textContent: name}),
      make('strong', {textContent: value}), make('span', {textContent: detail}));
  }

  function showStatus(ready, info) {
    const down = (ready?.checks ?? []).filter((part) => !part.ready);
    const line = byId('system-status');
    const text = !ready?.checks ? 'The status could not be read' : down.length ? `${down.length} of ${ready.checks.length} parts down` : 'All parts running';
    line.classList.toggle('down', !ready?.checks || down.length > 0);
    line.replaceChildren(make('b', {textContent: text}), ...(info ? [make('span', {textContent: `Up for ${age(info.uptime_seconds)}`}),
      make('span', {textContent: `Version ${info.version}`}), make('span', {textContent: `Commit ${info.commit.slice(0, 7)}`})] : []));
    byId('system-down').hidden = !down.length;
    byId('system-down').replaceChildren(...down.map((part) => make('li', {textContent: `${PARTS[part.name] ?? part.name}: ${part.detail}${part.required ? '' : ' Not required.'}`})));
  }

  function showTiles(info, ready) {
    const calls = info.ai.reduce((sum, item) => sum + item.calls, 0);
    const failed = Object.values(info.failures).reduce((sum, count) => sum + count, 0);
    const looked = info.cache.hits + info.cache.misses;
    const camera = ready?.checks?.find((part) => part.name === 'model_service');
    const effort = info.effort_today;
    byId('system-tiles').replaceChildren(
      tile('Agent runs today', number(info.runs_today), list([['Rules only', effort.RULES ?? 0], ['One AI agent', effort.TRIAGE ?? 0], ['Two AI agents', effort.FULL ?? 0]]) || 'No run yet today'),
      tile('AI calls', number(calls), info.ai.filter((item) => item.calls).map((item) => `${item.provider}: ${number(item.calls)} calls, ${number(item.tokens)} tokens`).join('. ') || 'No AI used yet'),
      tile('AI key', info.key.set ? 'Yes' : 'No', KEYS[info.key.source]),
      tile('AI failures', number(failed), list(Object.entries(info.failures).map(([name, count]) => [REASONS[name], count])) || 'None'),
      tile('Holds open', number(info.holds_open), 'Water cases and satellite scenes'),
      tile('Cards waiting', number(info.cards_waiting), 'Waiting for your role'),
      tile('Hydro answers', number(info.hydro.answered), `${number(info.hydro.refused)} refused`),
      tile('Cache hits', looked ? `${Math.round(100 * info.cache.hits / looked)}%` : 'None yet', `${number(info.cache.hits)} of ${number(looked)} lookups`),
      tile('Peak memory', `${number(info.peak_memory_mb)} MB`, 'Agent service'),
      ...(info.records ? [tile('Shared records', `${number(info.records.kept_kb)} KB`,
        `${number(info.records.visitors)} visitors, limit ${number(info.records.limit_kb)} KB. Redis: ${number(info.records.redis_memory_kb)} KB, ${number(info.records.commands_per_second)} commands a second, ${number(info.records.connections)} connections. Kept ${info.records.hours} hours.`)] : []),
      tile('Camera service', camera?.ready ? 'Reached' : 'Down', camera?.detail.replace(/[A-Z]+(?:_[A-Z]+)+/g, (code) => code.replaceAll('_', ' ').toLowerCase()) ?? 'Not checked'));
    byId('system-note').textContent = info.hosted
      ? 'These counts are kept in memory. On this public site they go back to zero whenever Vercel restarts the function, and each running copy counts on its own.'
      : 'These counts go back to zero when the service restarts. Agent runs today come from the record log and stay.';
  }

  function eventRow(event) {
    const extra = [event.reason && (REASONS[event.reason] ?? event.reason), event.route, event.status && `status ${event.status}`].filter(Boolean).join(', ');
    const run = make('td');
    if (event.trace_id) {
      const button = make('button', {type: 'button', className: 'button subtle', textContent: event.trace_id.slice(0, 8)});
      button.setAttribute('aria-label', `Open run ${event.trace_id.slice(0, 8)} in Run history`);
      button.addEventListener('click', () => { location.hash = 'agent-contract'; void window.HydroShieldRuns.open(event.trace_id); });
      run.append(button);
    }
    return make('tr', {}, make('td', {textContent: event.at.slice(11, 19)}), make('td', {textContent: event.level}),
      make('th', {scope: 'row', textContent: BLOCKS[event.block] ?? event.block}),
      make('td', {textContent: `${RESULTS[event.outcome] ?? event.outcome}${extra ? `: ${extra}` : ''}`}),
      make('td', {textContent: event.latency_ms === undefined || event.latency_ms === null ? '' : `${number(event.latency_ms)} ms`}),
      make('td', {textContent: event.role ?? ''}), run);
  }

  async function events() {
    const roles = window.HydroShieldRoles;
    const may = roles.can('view_logs');
    byId('events-view').hidden = !may;
    byId('events-role').hidden = may;
    byId('events-role').textContent = `To see the events, sign in with this demo account: ${roles.who('view_logs')}.`;
    if (!may) return;
    const form = new FormData(byId('events-form'));
    const query = new URLSearchParams([...form].filter(([, value]) => value));
    const answers = await Promise.all([get(`/agents/api/events?${query}`), get(`/demo/events?${query}`)]);
    const found = answers.flatMap((answer) => (answer.ok ? answer.data.events : [])).sort((a, b) => b.at.localeCompare(a.at)).slice(0, 100);
    byId('events-list').replaceChildren(...(found.length ? found.map(eventRow) : [make('tr', {}, make('td', {colSpan: 7, textContent: 'No events match.'}))]));
    byId('events-status').textContent = answers.every((answer) => answer.ok) ? `${found.length} events shown, newest first.`
      : 'Some events could not be read. Check the filter and try again.';
  }

  const workloads = {capture: 'Arrival replay', windows: 'Rolling windows', buoy: 'Buoy forecasts'};
  const ms = (n) => n.toLocaleString('en', {maximumFractionDigits: 2}) + ' ms';
  let replayRequest = 0;

  async function replay() {
    if (!['localhost', '127.0.0.1'].includes(location.hostname)) return;
    const current = ++replayRequest;
    const panel = byId('replay-panel');
    const note = byId('replay-message');
    try {
      const {ok, data} = await get('/demo/replay/performance');
      if (current !== replayRequest) return;
      if (!ok) throw new Error('No report');
      panel.hidden = false;
      const engine = data.mode === 'python' ? 'Python only'
        : data.mode === 'auto' && !data.report?.passed ? 'Python fallback'
        : !data.available ? 'Rust unavailable' : 'Rust ' + data.version + ' · ' + (data.mode === 'auto' ? 'Auto' : 'Required');
      byId('replay-engine').textContent = engine;
      const report = data.report;
      byId('replay-evaluation').hidden = !report;
      if (!report) {
        note.textContent = 'No matching evaluation. Build the worker and run the replay checks locally.';
        return;
      }
      const verdict = report.passed ? 'All replay checks passed' : 'Review the failed checks';
      note.replaceChildren(make('b', {className: report.passed ? 'replay-good' : 'replay-warn', textContent: verdict}),
        ' · ', make('span', {textContent: 'Median of ' + report.repeats + ' runs'}), ' · ',
        make('time', {dateTime: report.finished, textContent: report.finished.slice(0, 16).replace('T', ' ') + ' UTC'}));
      byId('replay-rows').replaceChildren(...report.rows.map(row => {
        const title = make('strong', {}, make('span', {textContent: workloads[row.name]}),
          make('small', {textContent: number(row.size) + (row.name === 'buoy' ? ' rows' : ' slots')}));
        const value = (label, textContent) => make('span', {}, make('small', {textContent: label}), textContent);
        return make('li', {className: 'replay-row'}, title, value('Python', ms(row.python)), value('Rust', ms(row.rust)),
          make('b', {className: row.passed ? 'replay-good' : 'replay-warn', textContent: row.speedup.toFixed(2) + '×'}),
          make('span', {className: row.parity ? '' : 'replay-warn', textContent: row.parity ? 'Exact match' : 'Mismatch'}));
      }));
      byId('replay-latency').replaceChildren(...report.rows.map(row => make('div', {},
        make('span', {textContent: workloads[row.name]}), ' · ≥ ' + row.target + '× · p95 ',
        'Python ' + ms(row.python_p95) + ' / Rust ' + ms(row.rust_p95))));
    } catch {
      if (current === replayRequest) panel.hidden = true;
    }
  }

  async function load() {
    void replay();
    try {
      const [ready, info] = await Promise.all([get('/ready'), get('/agents/api/overview', window.HydroShieldAgentReview.keyHeader())]);
      showStatus(ready.data, info.ok ? info.data : null);
      if (info.ok) showTiles(info.data, ready.data);
      await events();
    } catch {
      showStatus(null, null);
    }
  }

  byId('events-form').elements.block.append(...Object.entries(BLOCKS).map(([id, text]) => new Option(text, id)));
  byId('events-form').addEventListener('submit', (event) => { event.preventDefault(); void events(); });
  byId('system-refresh').addEventListener('click', () => { void load(); });
  window.HydroShieldRoles.watch(() => { if (!byId('system').hidden) void load(); });
  return {load};
})();
