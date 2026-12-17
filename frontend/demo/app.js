'use strict';

const caseSpecs = [
  {
    id: 'FLD-01', domain: 'Flood IoT', title: 'Persistent rise in river level',
    unit: 'm', source: 'Synthetic river gauge', threshold: 2.4, stepMinutes: 5,
    destination: 'Field verification lead', rule: 'Two consecutive 5-minute readings ≥ 2.40 m',
    samples: [
      {time: '2026-12-05T02:10:00Z', value: 2.18, quality: 'valid'},
      {time: '2026-12-05T02:15:00Z', value: 2.45, quality: 'valid'},
      {time: '2026-12-05T02:20:00Z', value: 2.62, quality: 'valid'},
    ],
    limitation: 'This exercise threshold is illustrative. Local sensor calibration, river conditions and field verification determine how a real event is interpreted.',
  },
  {
    id: 'OT-01', domain: 'Defensive SCADA', title: 'Repeated authentication anomalies',
    unit: 'denied', source: 'Synthetic OT access summary', threshold: 6, stepMinutes: 5,
    destination: 'OT security lead', rule: 'At least 6 denied authentications in two consecutive 5-minute bins',
    samples: [
      {time: '2026-12-05T02:10:00Z', value: 1, quality: 'valid'},
      {time: '2026-12-05T02:15:00Z', value: 7, quality: 'valid'},
      {time: '2026-12-05T02:20:00Z', value: 9, quality: 'valid'},
    ],
    limitation: 'Aggregation can surface a pattern for review. A maintenance window or service-account issue may explain it. Analyst adjudication is required.',
  },
];

function evaluateSignal(spec) {
  const {samples, stepMinutes, threshold} = spec;
  const stepMs = stepMinutes * 60_000;
  const times = samples.map((sample) => Date.parse(sample.time));
  const valid = samples.length >= 2 && samples.every((sample, index) =>
    sample.quality === 'valid' && sample.time.endsWith('Z') &&
    Number.isFinite(sample.value) && sample.value >= 0 && Number.isFinite(times[index]) &&
    (index === 0 || times[index] - times[index - 1] === stepMs)
  );
  const triggered = valid && samples.some((sample, index) =>
    index > 0 && sample.value >= threshold && samples[index - 1].value >= threshold
  );
  return {valid, triggered};
}

const waterEvidence = [
  {
    title: 'Raw water / intake', owner: 'Duty operator',
    indicators: [
      ['River level', '2.62 m', 'Current'],
      ['Intake flow', '235 L/s', 'Current'],
      ['Intake turbidity', '38 NTU', 'Current'],
    ],
    status: 'Operator review', tone: 'amber',
    control: 'Confirm level, intake flow and calibrated raw-water turbidity together. Apply the site’s registered intake rule.',
  },
  {
    title: 'Drinking water', owner: 'Water-quality analyst',
    indicators: [
      ['Finished-water turbidity', '0.30 NTU', 'Current'],
      ['Free chlorine residual', '0.55 mg/L', 'Current'],
      ['E. coli verification', 'Lab result pending', 'Missing result'],
    ],
    status: 'Verification pending', tone: 'amber',
    control: 'Separate process readings from lab verification. Use the approved sample point, method and interpretation with the result.',
  },
  {
    title: 'Wastewater / outfall', owner: 'Water-quality analyst',
    indicators: [
      ['Effluent flow', '118 L/s', 'Current'],
      ['Effluent pH', '7.2 pH units', 'Current'],
      ['BOD₅ verification', 'New lab result due', 'Stale result'],
    ],
    status: 'Evidence hold', tone: 'rose',
    control: 'Check outfall, sample time and the licensed reporting period. Record an independent bypass or overflow event when reported.',
  },
];

const cyberFeeds = [
  {name: 'OT authentication summary', expected: 3, received: 3, last: '02:20 UTC'},
  {name: 'OT event-export heartbeat', expected: 3, received: 2, last: '02:15 UTC'},
];

let focusCaseAfterNavigation = false;

const nistFunctions = [
  ['Govern', 'Partial', 'Claim limits, human authority and pilot stop rules. Named risk and data owners are pending.', 'Approved roles, risk register and evidence review cadence.'],
  ['Identify', 'Partial', 'Fixture inventory, source contracts and release manifest. Authorized utility asset and data-flow inventory is pending.', 'Approved asset and dependency inventory and threat assessment.'],
  ['Protect', 'Partial', 'Local-first processing and a read-only plant boundary. Named access, encryption and secret rotation need evidence.', 'Deny-by-default access, protected transport and stores, and tested key lifecycle.'],
  ['Detect', 'Partial', 'Validation receipts and readiness checks. Security telemetry and alerts need evaluation.', 'Test integrity, security and capacity monitoring.'],
  ['Respond', 'Missing', 'Fail-closed rules exist. A cybersecurity incident plan has yet to be exercised.', 'Approved and exercised incident response and escalation.'],
  ['Recover', 'Missing', 'A manual research rebuild is possible. Restore targets and exercises are missing.', 'Measured recovery objectives, clean restore and revocation exercises.'],
];

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

let tableCount = 0;

function table(headers, rows, className) {
  const wrapper = element('div', undefined, 'table-wrap');
  wrapper.tabIndex = 0; // Keyboard users can scroll a wide table.
  wrapper.setAttribute('role', 'region');
  tableCount += 1;
  wrapper.setAttribute('aria-label', `Table ${tableCount}: ${headers.slice(0, 3).join(', ')}`);
  const tableNode = element('table', undefined, className);
  const header = tableNode.createTHead().insertRow();
  for (const name of headers) {
    const heading = element('th', name);
    heading.scope = 'col';
    header.append(heading);
  }
  const body = tableNode.createTBody();
  for (const row of rows) {
    const rowNode = body.insertRow();
    for (const item of row) {
      const cell = rowNode.insertCell();
      if (item instanceof HTMLElement) cell.append(item);
      else cell.textContent = String(item);
    }
  }
  wrapper.append(tableNode);
  return wrapper;
}

const byId = (id) => document.getElementById(id);
const sandbox = createDemoSandbox();
const cases = caseSpecs.map((spec) => ({...spec, ...evaluateSignal(spec), handoff: null}));
let selectedCase = cases[0];
let selectedKey = '';
let cameraStatus;

// OT-01 has no agent review. Its choices stay in this tab, next to the handoff that Case review records.
const cyberNotes = {};
const cyberView = window.HydroShieldDuty.mount('cyber-case', async (shown, action, gap, reviewer) => {
  const time = new Date().toISOString();
  const record = cases.find((item) => item.id === 'OT-01');
  const supervisor = window.HydroShieldRoles.current() === 'supervisor';
  if (action === 'FORWARD') record.handoff = {reviewer, time};
  else cyberNotes[action] = {gap, reviewer, time, closes: action === 'FLAG_GAP' && supervisor};
  renderOperations();
}, () => showCyberCase());

function pill(text, tone) {
  return element('span', text, 'pill ' + tone);
}

function caseStatus(record) {
  if (record.handoff) return ['Handoff recorded', 'teal'];
  if (record.triggered) return ['Review required', 'amber'];
  return record.valid ? ['No rule match', 'neutral'] : ['Evidence hold', 'rose'];
}

function renderOperations() {
  const detected = cases.filter((record) => record.triggered).length;
  const approved = cases.filter((record) => record.handoff).length;
  byId('metric-detected').textContent = detected;
  byId('metric-awaiting').textContent = detected - approved;
  byId('metric-approved').textContent = approved;

  const items = cases.map((record) => {
    const [status, tone] = caseStatus(record);
    const button = element('button', undefined, 'case-item');
    button.type = 'button';
    button.setAttribute('aria-pressed', String(record === selectedCase));
    const meta = element('span', undefined, 'case-meta');
    meta.append(element('span', record.domain), pill(status, tone));
    button.append(meta, element('strong', record.title), element('small', record.source + ' · ' + record.id));
    button.addEventListener('click', () => {
      selectedCase = record;
      byId('handoff-form').reset();
      renderOperations();
      byId('case-panel').focus({preventScroll: true});
      byId('case-panel').scrollIntoView({block: 'nearest'});
    });
    return button;
  });
  byId('case-list').replaceChildren(...items);

  const record = selectedCase;
  const [status, tone] = caseStatus(record);
  byId('case-domain').textContent = record.domain.toUpperCase() + ' · ' + record.id;
  byId('case-title').textContent = record.title;
  byId('case-status').textContent = status;
  byId('case-status').className = 'pill ' + tone;
  byId('case-explainer').textContent = record.limitation;
  byId('signal-table').replaceChildren(table(
    ['Window (UTC)', 'Observed', 'Quality'],
    record.samples.map((sample) => [
      sample.time.slice(11, 16),
      (record.unit === 'm' ? sample.value.toFixed(2) : sample.value) + ' ' + record.unit,
      sample.quality,
    ]),
    'compact',
  ));
  const trace = [
    ['Intake reviewer', record.valid ? 'Window and fixture quality checks passed.' : 'Hold the case for missing or invalid evidence.'],
    ['Detection reviewer', record.rule + (record.triggered ? ' · triggered.' : ' · no verified trigger.')],
    ['Context reviewer', 'Public satellite coverage is kept separate from this synthetic event.'],
    ['Policy reviewer', record.triggered ? 'Supervisor may record a referral to the ' + record.destination + '.' : 'Handoff disabled for this result.'],
  ];
  byId('review-trace').replaceChildren(...trace.map(([role, finding]) => {
    const item = element('li');
    item.append(element('strong', role), document.createTextNode(' — ' + finding));
    return item;
  }));
  byId('handoff-title').textContent = 'Refer to ' + record.destination;
  byId('handoff-help').textContent = 'Review the signal before recording the local referral.';
  byId('handoff-form').hidden = Boolean(record.handoff || !record.triggered);
  byId('handoff-result').textContent = record.handoff
    ? 'Handoff recorded locally by ' + record.handoff.reviewer + ' for the ' + record.destination + ' at ' + record.handoff.time.slice(11, 19) + ' UTC.'
    : '';
}

byId('handoff-form').addEventListener('submit', (event) => {
  event.preventDefault();
  const reviewer = byId('reviewer').value.trim();
  if (!selectedCase.triggered || selectedCase.handoff || !reviewer || !byId('review-confirm').checked) return;
  selectedCase.handoff = {reviewer, time: new Date().toISOString()};
  event.currentTarget.reset();
  renderOperations();
  byId('handoff-result').focus();
});

function navigate(id, moveFocus = true) {
  const viewId = {profile: 'account', pricing: 'settings', keys: 'playground', usage: 'playground'}[id] ?? id;
  const destination = document.getElementById(viewId);
  if (!destination?.classList.contains('view')) return;
  const {group} = destination.dataset;
  for (const view of document.querySelectorAll('.view')) view.hidden = view !== destination;
  for (const control of document.querySelectorAll('.nav-primary')) {
    const active = control.dataset.group === group;
    control.classList.toggle('active', active);
    control.setAttribute('aria-expanded', String(active));
  }
  for (const pages of document.querySelectorAll('.nav-pages')) {
    pages.hidden = pages.dataset.groupPanel !== group;
    for (const control of pages.querySelectorAll('[data-nav]')) {
      if (control.dataset.nav === viewId) control.setAttribute('aria-current', 'page');
      else control.removeAttribute('aria-current');
    }
  }
  cameraStatus?.show(viewId);
  if (viewId === 'agent-contract') {
    window.HydroShieldAgentContract.load();
    window.HydroShieldAgentActivity.load();
  }
  if (viewId === 'settings') window.HydroShieldAgentReview.load();
  if (viewId !== 'playground') byId('hide-key').click();
  if (viewId === 'playground') {
    refreshKeys();
    renderUsage();
    if (id !== viewId) byId(id).open = true;
  }
  if (viewId === 'system') window.HydroShieldSystem.load();
  if (viewId === 'cyber') renderCyber();
  if (viewId === 'duplicate-review') {
    const worksheet = byId('duplicate-review-worksheet');
    const localDemo = ['127.0.0.1', 'localhost'].includes(location.hostname);
    byId('duplicate-review-offline').hidden = localDemo;
    worksheet.hidden = !localDemo;
    if (localDemo && !worksheet.hasAttribute('src')) worksheet.src = worksheet.dataset.src;
  }
  if (viewId === 'operations' && focusCaseAfterNavigation) {
    focusCaseAfterNavigation = false;
    byId('case-panel').focus({preventScroll: true});
    byId('case-panel').scrollIntoView({block: 'start'});
    return;
  }
  if (moveFocus) {
    window.scrollTo(0, 0);
    const title = id === 'profile' ? byId('profile') : destination.querySelector('h1');
    title.tabIndex = -1;
    title.focus({preventScroll: id !== 'profile'});
  }
}

document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-nav]');
  if (!button) return;
  if (button.dataset.preset) {
    byId('endpoint').value = button.dataset.preset;
    updateScopeHint();
  }
  const caseId = button.dataset.caseId;
  if (caseId) {
    const record = cases.find((item) => item.id === caseId);
    if (record) {
      selectedCase = record;
      byId('handoff-form').reset();
      renderOperations();
      focusCaseAfterNavigation = true;
    }
  }
  const next = button.dataset.nav;
  if (location.hash !== '#' + next) location.hash = next;
  else navigate(next);
});

window.addEventListener('hashchange', () => navigate(location.hash.slice(1) || 'indicators'));
navigate(location.hash.slice(1) || 'indicators', false);

function refreshKeys() {
  const keys = sandbox.listKeys();
  const selection = byId('active-key');
  const option = element('option', 'No key · returns 401');
  option.value = '';
  selection.replaceChildren(option);
  for (const key of keys) {
    const option = element('option', key.name + ' · ' + key.scope + (key.revoked ? ' · revoked' : ''));
    option.value = key.id;
    selection.append(option);
  }
  selection.value = selectedKey;

  const list = byId('key-list');
  if (!keys.length) {
    list.replaceChildren(element('p', 'No demo keys have been created.', 'key-list-empty'));
    return;
  }
  const keyRows = keys.map((key) => {
    const action = element('button', key.revoked ? 'Revoked' : 'Revoke', 'button subtle');
    action.type = 'button';
    action.disabled = key.revoked;
    action.setAttribute('aria-label', (key.revoked ? 'Revoked ' : 'Revoke ') + key.name);
    action.addEventListener('click', () => {
      sandbox.revokeKey(key.id);
      byId('hide-key').click();
      refreshKeys();
      byId('key-feedback').textContent = 'Revoked ' + key.name + '. Using it in the playground now returns 401.';
      byId('key-feedback').focus();
    });
    return [key.name, key.prefix + '…', key.scope, action];
  });
  list.replaceChildren(table(['Key', 'Token prefix', 'Scope', 'Action'], keyRows));
}

byId('key-form').addEventListener('submit', (event) => {
  event.preventDefault();
  try {
    const key = sandbox.createKey(byId('key-name').value, byId('key-scope').value);
    selectedKey = key.id;
    byId('new-token').textContent = key.token;
    byId('key-created').hidden = false;
    byId('key-feedback').textContent = 'Demo key created and selected in the playground.';
    event.currentTarget.reset();
    refreshKeys();
  } catch (error) {
    byId('key-feedback').textContent = error.message;
  }
});

byId('hide-key').addEventListener('click', () => {
  byId('key-created').hidden = true;
  byId('new-token').textContent = '';
});

byId('copy-key').addEventListener('click', async () => {
  const code = byId('new-token');
  try {
    await navigator.clipboard.writeText(code.textContent);
    byId('key-feedback').textContent = 'Demo key copied.';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(code);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    byId('key-feedback').textContent = 'Key selected. Use your system copy shortcut.';
  }
});

const SYNTHETIC_SCOPE = {basin_id: 'SYN-BASIN', jurisdiction: 'SYNTHETIC', case_time_utc: '2026-12-05T09:05:00Z'};
const syntheticReading = (record_id, observed_at_utc, value) => ({
  record_id, source_kind: 'iot', basin_id: 'SYN-BASIN', jurisdiction: 'SYNTHETIC', station_id: 'SYN-INTAKE',
  observed_at_utc, source_revision: 'synthetic-feed-v1', quality_status: 'valid', sensor_id: 'SYN-TURBIDITY-01',
  measurement_name: 'turbidity', value, unit: 'NTU', calibration_revision: 'synthetic-calibration-v1',
});

const EDGE_PAYLOAD_DEFAULTS = {
  '/agents/api/review': {case_id: 'INTAKE-02', question: 'Why is this case on hold?'},
  '/agents/api/image-check': {scene_id: 'SAT-01'},
  '/agents/api/satellite': {scene_id: 'SAT-01'},
  '/agents/api/hydro/search': {q: 'turbidity policy'},
  '/agents/api/hydro/chat': {message: 'What is the turbidity policy?'},
  '/agents/evidence/message:send': {
    message: {messageId: 'playground-1', role: 'ROLE_USER', parts: [{data: {case_id: 'INTAKE-01'}}]},
  },
  '/edge/v1/cases/evaluate': {
    ...SYNTHETIC_SCOPE, case_id: 'INTAKE-01', case_kind: 'WATER_QUALITY_INCIDENT', station_id: 'SYN-INTAKE', window_minutes: 5,
    records: [
      syntheticReading('READ-0900', '2026-12-05T09:00:00Z', 34),
      syntheticReading('READ-0905', '2026-12-05T09:05:00Z', 38),
    ],
  },
  '/edge/v1/evidence/search': {...SYNTHETIC_SCOPE, query_text: 'high turbidity intake procedure', limit: 5},
  '/edge/v1/evidence/brief': {
    ...SYNTHETIC_SCOPE, query_text: 'high turbidity intake procedure', task: 'summary', language: 'en', limit: 5,
  },
  '/edge/v1/vision/analyze': {
    capture_id: 'CAP-DEMO-01',
    station_id: 'ETA-02-INTAKE',
    basin_id: 'itajai-acu',
    jurisdiction: 'BR-SC',
    case_time_utc: '2026-12-16T09:00:00Z',
    frame_path: 'frame_001.jpg',
  },
  '/demo/rag/agent-brief': {
    engine: 'langgraph',
    llm_provider: 'none',
    query_text: 'Qual o procedimento quando a turbidez passa de 30 NTU na ETA 2?',
    basin_id: 'itajai-acu',
    jurisdiction: 'BR-SC',
    case_time_utc: '2026-12-16T09:00:00Z',
    language: 'pt-BR',
    sample_excerpts: [
      {
        chunk_id: 'SOP-ETA2-PT@2026.1#chunk-0001',
        text: 'Se a turbidez na captação da ETA 2 ultrapassar 30 NTU em duas leituras consecutivas, registrar ocorrência e acionar o supervisor de turno.',
      },
      {
        chunk_id: 'SOP-ETA2-PT@2026.1#chunk-0002',
        text: 'Confirmar amostra laboratorial antes de alterar dosagem ou manobra de válvulas.',
      },
    ],
  },
};

const EDGE_GET_SCOPES = {
  '/edge/health': 'public (no auth)',
  '/edge/ready': 'public (no auth)',
  '/edge/v1/system/status': 'system:read',
  '/edge/v1/vision/readiness': 'public (no auth)',
  '/edge/v1/vision/metrics': 'case:evaluate',
  '/edge/v1/research/runs': 'system:read',
  '/edge/v1/research/satellite-context': 'system:read',
};

function isLiveEndpoint(endpoint) {
  return ['/edge/', '/agents/'].some((path) => endpoint.startsWith(path))
    || ['/demo/rag/agent-brief', '/demo/intake/state', '/health', '/ready'].includes(endpoint);
}

function isLivePostEndpoint(endpoint) {
  return endpoint in EDGE_PAYLOAD_DEFAULTS;
}

function updateScopeHint() {
  const endpoint = byId('endpoint').value;
  const isLive = isLiveEndpoint(endpoint);
  const hasBody = isLivePostEndpoint(endpoint);
  byId('demo-key-label').hidden = isLive;
  byId('edge-token-label').hidden = !endpoint.startsWith('/edge/');
  byId('request-body-label').hidden = !hasBody;
  if (isLive) {
    if (['/health', '/ready', '/agents/health', '/agents/ready'].includes(endpoint)) {
      byId('scope-hint').textContent = endpoint.endsWith('/health')
        ? 'Says only that the program answers · no key needed' : 'Checks each part, 503 if a required one is down · no key needed';
    } else if (endpoint.startsWith('/agents/')) {
      byId('scope-hint').textContent = 'Agent service · uses the AI key from this tab, if you added one';
    } else if (endpoint === '/demo/intake/state') {
      byId('scope-hint').textContent = 'Intake cases and handoffs for this browser';
    } else if (endpoint === '/demo/rag/agent-brief') {
      byId('scope-hint').textContent = 'Local research runner · switch engine ("langchain" | "langgraph") and llm_provider ("none" | "ollama")';
    } else if (endpoint in EDGE_GET_SCOPES) {
      byId('scope-hint').textContent = 'Live mounted edge API (GET) · permission: ' + EDGE_GET_SCOPES[endpoint];
    } else {
      const edgeScope = endpoint === '/edge/v1/evidence/search' || endpoint === '/edge/v1/evidence/brief'
        ? 'evidence:search'
        : 'case:evaluate';
      byId('scope-hint').textContent = 'Live mounted edge API (POST) · required permission: ' + edgeScope;
    }
    if (hasBody) {
      byId('request-body').value = JSON.stringify(EDGE_PAYLOAD_DEFAULTS[endpoint], null, 2);
    }
  } else {
    const scope = endpoint === '/v1/system/status' ? 'system:read' : 'evidence:read';
    byId('scope-hint').textContent = 'Required demo scope · ' + scope;
  }
}

byId('endpoint').addEventListener('change', updateScopeHint);
byId('active-key').addEventListener('change', (event) => { selectedKey = event.target.value; });
byId('request-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const endpoint = byId('endpoint').value;
  const status = byId('response-status');

  if (isLiveEndpoint(endpoint)) {
    const hasBody = isLivePostEndpoint(endpoint);
    let payload;
    if (hasBody) {
      try {
        payload = JSON.parse(byId('request-body').value);
      } catch (error) {
        status.textContent = '400 · Invalid JSON';
        status.className = 'pill rose';
        byId('request-output').textContent = JSON.stringify({detail: error.message}, null, 2);
        return;
      }
    }

    const headers = {};
    if (hasBody) headers['Content-Type'] = 'application/json';
    if (endpoint.startsWith('/agents/')) Object.assign(headers, window.HydroShieldAgentReview.keyHeader());
    if (endpoint.endsWith('/message:send')) headers['A2A-Version'] = '1.0';
    const token = byId('edge-token').value.trim();
    if (token && endpoint.startsWith('/edge/')) headers.Authorization = 'Bearer ' + token;

    status.textContent = 'Sending…';
    status.className = 'pill neutral';
    try {
      const response = await fetch(endpoint, {
        method: hasBody ? 'POST' : 'GET',
        headers,
        body: hasBody ? JSON.stringify(payload) : undefined,
      });
      const text = await response.text();
      let body;
      try {
        body = JSON.parse(text);
      } catch {
        body = {raw: text};
      }
      const labels = {
        200: 'OK',
        401: 'Credential required',
        403: 'Scope denied',
        404: 'Not available here',
        422: 'Validation error',
        503: 'Service not ready',
      };
      status.textContent = response.status + ' · ' + (labels[response.status] || response.statusText || 'Response');
      status.className = 'pill ' + (response.ok ? 'teal' : 'rose');
      byId('request-output').textContent = JSON.stringify(body, null, 2);
    } catch (error) {
      status.textContent = 'Network error';
      status.className = 'pill rose';
      byId('request-output').textContent = JSON.stringify({detail: error.message}, null, 2);
    }
    return;
  }

  const result = sandbox.execute(endpoint, byId('active-key').value);
  const labels = {200: 'OK', 401: 'Credential required', 403: 'Scope denied', 404: 'Unknown route'};
  status.textContent = result.status + ' · ' + labels[result.status];
  status.className = 'pill ' + (result.status === 200 ? 'teal' : 'rose');
  byId('request-output').textContent = JSON.stringify(result.body, null, 2);
});

function renderUsage() {
  const usage = sandbox.getUsage();
  byId('usage-total').textContent = usage.total;
  byId('usage-ok').textContent = usage.byStatus[200] || 0;
  byId('usage-denied').textContent = (usage.byStatus[401] || 0) + (usage.byStatus[403] || 0);
  byId('usage-table').replaceChildren(usage.recent.length
    ? table(['Method', 'Endpoint', 'Status'], usage.recent.map((row) => [
        row.method, row.endpoint, pill(String(row.status), row.status === 200 ? 'teal' : 'rose'),
      ]))
    : element('p', 'Run a playground request to populate this view.', 'key-list-empty'));
}

function renderWater() {
  byId('water-table').replaceChildren(table(['Point', 'Indicator', 'Reading', 'Evidence'],
    waterEvidence.flatMap((layer) => layer.indicators.map(([name, value, state]) => [
      layer.title, name, value, state === 'Current' ? state : pill(state, layer.tone)])), 'compact'));
  byId('water-checks').replaceChildren(...waterEvidence.map((layer) => {
    const item = element('li');
    item.append(element('strong', layer.title), ' · ', element('span', layer.owner), ' · ', element('span', layer.control));
    return item;
  }));
}

function renderSatelliteEvidence() {
  const {sentinel_1: radar, sentinel_2: optical, imerg, next_decision, claim_ceiling,
    unresolved_assumptions} = HYDROSHIELD_DEMO_EVIDENCE;
  const number = new Intl.NumberFormat('en');
  const layers = imerg ? 3 : 2;
  byId('summary-satellite-coverage').textContent = layers + ' / 3';
  window.HydroShieldFrame.line('evidence', 'reading', `Layers present: ${layers} of 3.`);
  byId('satellite-layers').replaceChildren(table(
    ['Source', 'Date (UTC)', 'Coverage and quality'],
    [
      ['Sentinel-1 RTC · VV/VH', radar.acquired_utc.slice(0, 10),
        number.format(radar.valid_pixels) + ' aligned valid radar pixels'],
      ['Sentinel-2 L2A · scene classification', optical.acquired_utc.slice(0, 10),
        number.format(optical.valid_pixels) + ' of ' + number.format(optical.input_pixels) + ' pixels passed masking'],
      ['GPM IMERG · native cell', imerg ? imerg.window_utc[0].slice(0, 10) : '—',
        imerg ? imerg.accumulation_mm.toFixed(3) + ' mm of rain in one ' + imerg.native_grid_degrees + '° cell, ' + imerg.valid_intervals + ' of ' + imerg.expected_intervals + ' half-hours verified' : 'Native-cell pixels missing'],
    ],
  ));
  byId('satellite-decision').textContent = next_decision === 'REQUEST_INDEPENDENT_REVIEW' ? 'Request independent review' : 'Review status unavailable';
  byId('satellite-claim').textContent = claim_ceiling;
  const sameDay = radar.acquired_utc.slice(0, 10) === optical.acquired_utc.slice(0, 10);
  byId('satellite-assumptions').textContent = (sameDay ? '' : 'The radar and optical dates differ. ') +
    unresolved_assumptions.join(' ');
}

function formatReadingTime(value) {
  return new Date(value).toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
}

function distanceFromLimit(value, limit, unit) {
  const difference = Number((value - limit).toFixed(2));
  if (!difference) return 'at limit';
  return Math.abs(difference) + ' ' + unit + (difference > 0 ? ' above' : ' below');
}

function intakeSummaryCard(record, acknowledgement, handoff) {
  const {case_id: id, sensor_health: health, records, rule, state} = record;
  const current = health.state === 'CURRENT';
  const qualified = state === 'QUALIFIED';
  const candidates = records.filter((item) =>
    item.observed_at_utc === health.last_observed_at_utc && item.quality_status === 'valid'
  );
  const readingIds = record.usable_reading_ids_by_time;
  // Older demo responses report the latest usable timestamp without the record ID.
  const matching = readingIds
    ? candidates.filter((item) => item.record_id === readingIds[health.last_observed_at_utc]) : candidates;
  const observation = matching.length === 1 ? matching[0] : undefined;
  const card = element('section', undefined, 'intake-overview-case');
  card.setAttribute('aria-label', id);
  const heading = element('div', undefined, 'intake-overview-heading');
  const badge = !qualified ? pill('Evidence hold', 'rose')
    : !observation ? pill('Check evidence', 'amber')
      : handoff ? pill('Handoff recorded', 'teal')
        : acknowledgement ? pill('Acknowledged', 'teal') : pill('Review required', 'amber');
  heading.append(element('h3', id), badge);

  const readings = element('p', undefined, 'intake-overview-readings');
  const limit = rule.upper_limit + ' ' + rule.unit + ' limit';
  readings.append(
    element('strong', observation ? observation.value + ' ' + observation.unit : 'Reading unavailable'),
    element('span', observation
      ? limit + ' · ' + distanceFromLimit(observation.value, rule.upper_limit, rule.unit) : limit),
  );
  const age = observation
    ? (current ? 'Current' : 'Stale') + ' at replay decision · ' + health.age_minutes +
      ' min old, ' + health.max_age_minutes + ' min limit'
    : 'No usable reading at replay decision';
  const source = observation
    ? 'Synthetic turbidity sensor · ' + formatReadingTime(observation.observed_at_utc)
    : 'Synthetic turbidity sensor';
  const missing = record.missing_times.map((value) => formatReadingTime(value).slice(11));
  const ruleReason = rule.minimum_breaches + ' scheduled readings above the intake limit.';
  const holdReason = missing.length ? 'Missing reading at ' + missing.join(', ') + '.'
    : 'Required evidence is incomplete.';
  const recipient = record.handoff?.recipient_role;
  let next, reason, action;
  if (!observation) {
    next = 'Duty operator checks the case evidence';
    reason = 'The latest usable reading could not be verified.';
    action = 'View case evidence';
  } else if (handoff && qualified) {
    next = handoff.recipient_role + ' reviews the referred case';
    reason = 'The operator acknowledged the case and the supervisor approved the handoff.';
    action = 'View handoff receipt';
  } else if (handoff) {
    next = handoff.recipient_role + ' verifies the sensor feed';
    reason = holdReason + ' The supervisor approved a feed referral. The intake case remains on hold.';
    action = 'View feed referral';
  } else if (acknowledgement && qualified && record.handoff) {
    next = record.handoff.approver_role + ' reviews the analyst handoff';
    reason = 'The operator has acknowledged the qualifying readings.';
    action = 'Review handoff';
  } else if (qualified) {
    next = 'Duty operator reviews and acknowledges';
    reason = ruleReason;
    action = 'Review and acknowledge';
  } else if (recipient) {
    next = record.handoff.approver_role + ' reviews a referral to the ' + recipient;
    reason = holdReason + ' The intake case stays on hold until its evidence is checked.';
    action = 'Review feed issue';
  } else {
    next = 'Duty operator checks the case evidence';
    reason = holdReason;
    action = 'View case evidence';
  }
  const guidance = element('div', undefined, 'intake-next-step');
  const basis = element('p', undefined, 'muted');
  basis.append(element('strong', 'Why'), document.createTextNode(' ' + reason));
  guidance.append(element('h4', 'Suggested next step'), element('p', next), basis);
  const link = element('a', action, 'button subtle');
  link.href = '/intake-rehearsal#intake-case-' + encodeURIComponent(id);
  link.setAttribute('aria-label', action + ' for ' + id);
  card.append(
    heading, readings, element('p', source, 'muted'), element('p', age, 'muted'),
    guidance, link,
  );
  return card;
}

function intakeQueuePriority(record, handoff) {
  if (record.state !== 'QUALIFIED') return 1;
  return handoff ? 2 : 0;
}

async function loadIntakeOverview() {
  const status = byId('intake-overview-status');
  const link = byId('intake-overview-link');
  const casesList = byId('summary-intake');
  if (!['http:', 'https:'].includes(location.protocol)) {
    status.textContent = 'Open the local server to view intake replay evidence.';
    return;
  }
  link.hidden = false;
  try {
    const response = await fetch('/demo/intake/state', {
      cache: 'no-store', signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error('Replay unavailable');
    const data = await response.json();
    if (data.mode !== 'SYNTHETIC_REHEARSAL' || !Array.isArray(data.cases) || !data.cases.length) {
      throw new Error('Replay evidence unavailable');
    }
    const orderedCases = [...data.cases].sort((left, right) =>
      intakeQueuePriority(left, data.handoffs[left.case_id]) -
      intakeQueuePriority(right, data.handoffs[right.case_id])
    );
    casesList.replaceChildren(...orderedCases.map((record) =>
      intakeSummaryCard(record, data.acknowledgements[record.case_id], data.handoffs[record.case_id])
    ));
    status.textContent = '';
  } catch {
    casesList.replaceChildren();
    status.textContent = 'Intake replay evidence unavailable.';
  }
}

function renderIndicators(gauge) {
  const latest = gauge.samples.at(-1);
  byId('summary-intake-level').textContent = latest.value.toFixed(2) + ' ' + gauge.unit;
  byId('summary-gauge-limit').textContent = gauge.threshold.toFixed(2) + ' ' + gauge.unit +
    ' limit · ' + distanceFromLimit(latest.value, gauge.threshold, gauge.unit);
  byId('summary-gauge-time').textContent =
    gauge.source + ' · ' + formatReadingTime(latest.time);
  const available = cyberFeeds.filter((feed) => feed.received === feed.expected).length;
  byId('summary-ot-feeds').textContent = available + ' / ' + cyberFeeds.length + ' current · Synthetic';
  const {pilot: {acknowledgement: pilot, review_burden: burden}} = WATER_PILOT_SCENARIOS.matched.comparison;
  byId('headline-time').textContent = pilotMinutes(pilot.median_acknowledgement_minutes);
  byId('headline-time-detail').textContent = `Median from the first qualifying warning to an operator's acknowledgement. ` +
    `${pilot.acknowledged_cases} of ${pilot.mature_cases} cases were acknowledged in time.`;
  byId('headline-false').textContent = (burden.false_review_count / burden.station_days).toFixed(2);
  byId('headline-false-detail').textContent = `False reviews per station-day: ${burden.false_review_count} in ${burden.station_days} days. The proposed limit is 0.10.`;
  byId('summary-pilot-coverage').textContent = pilot.acknowledged_cases + ' / ' + pilot.mature_cases;
  byId('summary-pilot-status').textContent = 'Matched synthetic · ' + pilot.acknowledgement_window_minutes + ' min horizon';
}

function renderFrameworkReceipt() {
  const {review_cases, handoff_scenarios, repeats, engines, status, langgraph_in_memory_p50_ms: unsaved} = FRAMEWORK_REPLAY_RECEIPT;
  byId('framework-scope').textContent = `The same review flow in three engines: ${review_cases} synthetic cases × ${repeats} repeats, and ` +
    `${handoff_scenarios} handoff scenarios. Fixed stand-ins replace the AI models, so the times are engine overhead only.`;
  byId('framework-status').textContent = status === 'MATCHED' ? 'Matched' : 'Hold';
  byId('framework-table').replaceChildren(table(
    ['Engine', 'Matching runs', 'Missed / false holds', 'Broken handoffs let through', 'Monitor notes sent / expected', 'Stops for a person', 'p50', 'p95'],
    Object.values(engines).map((item) => (item.status === 'RUN' ? [
      item.label, `${item.matched_runs} / ${item.runs}`, `${item.missed_blockers} / ${item.false_blockers}`,
      `${item.broken_handoffs_let_through} of ${item.broken_handoffs}`, `${item.notes_fired} / ${item.notes_expected}`,
      `${item.person_reached} / ${item.person_expected}`, `${item.p50_ms.toFixed(1)} ms`, `${item.p95_ms.toFixed(1)} ms`,
    ] : [item.label, 'Not run', '', '', '', '', '', ''])),
  ));
  byId('framework-cost').textContent = `The product uses LangGraph and saves each step to disk. Without saving, its p50 is ${unsaved.toFixed(1)} ms. No AI provider was called.`;
}

function renderCyber() {
  const current = cyberFeeds.filter((feed) => feed.received === feed.expected).length;
  const missing = cyberFeeds.reduce((gaps, feed) => gaps + feed.expected - feed.received, 0);
  byId('cyber-feeds').textContent = `Feeds that are current: ${current} of ${cyberFeeds.length}. Missing exports: ${missing}.`;
  byId('cyber-table').replaceChildren(table(
    ['Source', 'Valid / expected', 'Last seen', 'State'],
    cyberFeeds.map((feed) => [
      feed.name, feed.received + ' / ' + feed.expected, feed.last,
      feed.received === feed.expected ? pill('Current', 'teal') : pill('Feed gap', 'amber'),
    ]),
    'compact',
  ));
  showCyberCase();
}

function showCyberCase() {
  const {samples, threshold, triggered, handoff, destination} = cases.find((item) => item.id === 'OT-01');
  const clock = (time) => time.slice(11, 16) + ' UTC';
  const {ACKNOWLEDGE: seen, FLAG_GAP: gap} = cyberNotes;
  const open = !handoff && !gap?.closes;
  const past = samples.filter((sample) => sample.value >= threshold).length;
  cyberView.show({case_id: 'OT-01', run_id: 'OT-01', view: {
    readings: samples.map((sample, index) => ({id: `R${index + 1}`, measure: 'Denied sign-ins in 5 minutes', place: 'SYN-OT-01', at: sample.time,
      value: sample.value, unit: 'denied', quality: sample.quality === 'valid' ? 'VALID' : 'FAILED_CHECK'})),
    reading: `Usable readings: ${samples.filter((sample) => sample.quality === 'valid').length} of ${samples.length}.`,
    rule: triggered ? `Rule met: ${past} windows in a row with ${threshold} or more denied sign-ins.` : 'The rule is not met.',
    person: handoff ? `Forwarded to ${destination} at ${clock(handoff.time)}.`
      : gap ? `Gap flagged at ${clock(gap.time)}. ${gap.closes ? 'Not forwarded.' : 'Waiting for the supervisor.'}`
        : seen ? `Acknowledged at ${clock(seen.time)}. Waiting for the supervisor.` : 'Waiting for a person.',
    met: triggered, passages: [], decision: null,
    choices: [
      {action: 'ACKNOWLEDGE', roles: ['operator'], open: open && triggered && !seen, done_at: seen?.time ?? null},
      {action: 'FORWARD', roles: ['supervisor'], open: open && triggered, done_at: handoff?.time ?? null},
      {action: 'FLAG_GAP', roles: gap ? ['supervisor'] : ['operator', 'supervisor'], open, done_at: gap?.time ?? null}],
  }});
  byId('cyber-case-source').hidden = false;
}

const pilotMinutes = (value) => value === null ? '—' : value + ' min';
const pilotPercent = (fraction) => fraction === null ? '—' : Math.round(fraction * 100) + '%';
const pilotColumnLabels = ['Outcome', 'Baseline fixture', 'Pilot fixture'];
const pilotRunLabels = {
  matched: 'Original pilot',
  replay: 'Corrected replay',
  ack_replay: 'Acknowledgement replay',
  workload_replay: 'Workload fix replay',
  fresh_matched: 'Fresh pilot before fix',
  fresh_workload: 'Fresh pilot after fix',
  fresh_review_gate: 'Fresh pilot after evidence gate',
  fresh_second_below: 'Second reading 26 NTU',
  fresh_second_above: 'Second reading 34 NTU',
};
const pilotReduction = new Intl.NumberFormat('en', {maximumFractionDigits: 1});
const pilotGuardrails = {
  COVERAGE_FELL: 'Coverage fell',
  P90_INCREASED: 'p90 got slower',
  FALSE_REVIEWS_PER_STATION_DAY_INCREASED: 'False reviews increased',
  TOTAL_REVIEWS_PER_STATION_DAY_INCREASED: 'Total reviews increased',
  MISSED_EVENTS_INCREASED: 'Missed events increased',
};
const pilotBindingLabels = {
  site_id: 'Site',
  case_roster_sha256: 'Case roster',
  station_day_calendar_sha256: 'Station-day calendar',
  observation_end_utc: 'UTC cutoff',
  rule_revision: 'Rule revision',
  acknowledgement_window_minutes: 'Follow-up horizon',
  denominator_counts: 'Denominator counts',
};
const pilotPair = byId('pilot-report-pair');
const currentPilotScenario = () => WATER_PILOT_SCENARIOS[pilotPair.value];
const matchedPilotReceipt = (scenario) => scenario.gate === 'MATCHED' ? scenario.comparison : null;

const pilotOutcomeMeasures = [
  ['Median among acknowledged by horizon', ({acknowledgement}) => pilotMinutes(acknowledgement.median_acknowledgement_minutes)],
  ['Acknowledged / mature', ({acknowledgement}) => acknowledgement.acknowledged_cases + ' / ' + acknowledgement.mature_cases, 'COVERAGE_FELL'],
  ['p90 among acknowledged by horizon', ({acknowledgement}) => pilotMinutes(acknowledgement.p90_acknowledgement_minutes), 'P90_INCREASED'],
  ['Independently adjudicated missed events', ({missed_event_count}) => missed_event_count, 'MISSED_EVENTS_INCREASED'],
  ['False reviews / eligible station-days', ({review_burden}) => review_burden.false_review_count + ' / ' + review_burden.station_days, 'FALSE_REVIEWS_PER_STATION_DAY_INCREASED'],
  ['Total reviews / eligible station-days', ({review_burden}) => review_burden.total_review_count + ' / ' + review_burden.station_days, 'TOTAL_REVIEWS_PER_STATION_DAY_INCREASED'],
  ['Slowest acknowledged by horizon', ({acknowledgement}) => acknowledgement.slowest_acknowledgement_minutes.join(', ') + ' min'],
  ['No acknowledgement by horizon', ({acknowledgement}) => acknowledgement.unacknowledged_cases],
  ['Late acknowledgements', ({acknowledgement}) => acknowledgement.late_acknowledgement_cases],
  ['No recorded acknowledgement', ({acknowledgement}) => acknowledgement.no_acknowledgement_record_cases],
  ['Follow-up still pending', ({acknowledgement}) => acknowledgement.pending_followup_cases],
];

function pilotComparisonRows({baseline, pilot, guardrail_failures, unevaluated}, showFailures = false, replay = null) {
  return pilotOutcomeMeasures.map(([label, value, guardrail]) => {
    const result = [label, value(baseline)];
    if (replay) result.push(value(WATER_PILOT_SCENARIOS[replay.prior_scenario].comparison.pilot));
    result.push(value(pilot));
    if (showFailures) {
      const passes = replay && replay.prior_scenario !== 'matched' && guardrail;
      if (guardrail_failures.includes(guardrail)) result.push(pill(pilotGuardrails[guardrail], 'rose'));
      else if (unevaluated.includes(guardrail)) result.push('Unavailable');
      else result.push(passes ? 'Pass' : '');
    }
    if (replay) {
      let trend = '';
      if (replay.guardrails_improved.includes(guardrail)) trend = pill('Improved', 'teal');
      else if (replay.guardrails_worsened.includes(guardrail)) trend = pill('Worsened', 'rose');
      else if (guardrail) trend = 'Unchanged';
      result.push(trend);
    }
    return result;
  });
}

function pilotBindingValue(key, value) {
  if (key === 'denominator_counts') {
    return `${value.registered_cases} registered · ${value.mature_cases} mature · ${value.station_days} station-days`;
  }
  if (key.endsWith('_sha256')) {
    const digest = element('code', value.slice(0, 16) + '…');
    digest.title = value;
    digest.setAttribute('aria-label', value);
    return digest;
  }
  return key === 'acknowledgement_window_minutes' ? pilotMinutes(value) : value;
}

const pilotCaseFilter = byId('pilot-case-filter');
const pilotCaseStatus = {
  ON_TIME: 'On time',
  LATE: 'Late acknowledgement',
  UNACKNOWLEDGED: 'No acknowledgement recorded',
  PENDING: 'Pending follow-up',
};

function caseTiming(outcome) {
  const status = pilotCaseStatus[outcome.status];
  return outcome.delay_minutes === null ? status : status + ' · ' + pilotMinutes(outcome.delay_minutes);
}

function caseAdjudication(outcome) {
  if (outcome.independently_missed === null) return 'Outside mature cohort';
  return outcome.independently_missed ? 'Adjudicated miss' : 'No adjudicated miss';
}

function pilotCaseDetail(caseTrace, drilldown, toggle) {
  const detail = byId('pilot-case-detail');
  if (toggle.getAttribute('aria-expanded') === 'true') {
    toggle.setAttribute('aria-expanded', 'false');
    detail.hidden = true;
    detail.replaceChildren();
    return;
  }
  const choices = byId('pilot-case-table').querySelectorAll('button');
  for (const choice of choices) choice.setAttribute('aria-expanded', String(choice === toggle));
  const heading = element('h3', caseTrace.case_id);
  heading.id = 'pilot-case-detail-title';
  heading.tabIndex = -1;
  const rows = element('dl', undefined, 'setting-list');
  for (const [label, value] of [
    ['Station', caseTrace.station_id],
    ['Qualified (UTC)', caseTrace.onset_at_utc],
    ['Acknowledgement deadline (UTC)', caseTrace.deadline_at_utc],
    ['Observation cutoff (UTC)', drilldown.observation_end_utc],
    ['Baseline acknowledgement', caseTiming(caseTrace.baseline)],
    ['Baseline acknowledgement time (UTC)', caseTrace.baseline.acknowledged_at_utc || 'No record'],
    ['Pilot acknowledgement', caseTiming(caseTrace.pilot)],
    ['Pilot acknowledgement time (UTC)', caseTrace.pilot.acknowledged_at_utc || 'No record'],
    ['Pilot adjudication', caseAdjudication(caseTrace.pilot)],
  ]) {
    const row = element('div');
    row.append(element('dt', label), element('dd', value));
    rows.append(row);
  }
  const explanations = {
    ON_TIME: 'The acknowledgement was recorded within the follow-up horizon.',
    LATE: 'The acknowledgement arrived after the deadline and counts against timely coverage.',
    UNACKNOWLEDGED: 'The follow-up window ended without a recorded acknowledgement.',
    PENDING: 'The observation cutoff arrived before the follow-up window ended. The case is outside the mature denominator.',
  };
  const provenance = element('details');
  provenance.append(
    element('summary', 'Case evidence receipt'),
    element('p', 'Routing adjudication · ' + drilldown.adjudication_revision),
    element('p', 'Case SHA-256 · ' + caseTrace.case_evidence_sha256, 'case-digest'),
  );
  detail.replaceChildren(heading, rows, element('p', explanations[caseTrace.pilot.status]), provenance);
  if (caseTrace.pilot.independently_missed === true) {
    detail.append(window.HydroShieldRoutingReview.panel(caseTrace));
  }
  detail.hidden = false;
  heading.focus();
}

function renderPilotCases() {
  const scenario = currentPilotScenario();
  const drilldown = matchedPilotReceipt(scenario) ? scenario.case_drilldown : null;
  const detail = byId('pilot-case-detail');
  detail.hidden = true;
  detail.replaceChildren();
  const container = byId('pilot-case-table');
  if (!drilldown) {
    container.replaceChildren();
    byId('pilot-case-summary').textContent = '';
    return;
  }

  const replayedCases = new Set(scenario.replay?.routes?.map((route) => route.case_id));
  const filters = {
    exceptions: ({pilot}) => pilot.status === 'LATE' ||
      pilot.status === 'UNACKNOWLEDGED' || pilot.independently_missed,
    late: ({pilot}) => pilot.status === 'LATE',
    unacknowledged: ({pilot}) => pilot.status === 'UNACKNOWLEDGED',
    missed: ({pilot}) => pilot.independently_missed,
    replayed: ({case_id}) => replayedCases.has(case_id),
    all: () => true,
  };
  const visibleCases = drilldown.cases.filter(filters[pilotCaseFilter.value]);
  byId('pilot-case-summary').textContent =
    visibleCases.length + ' of ' + drilldown.cases.length + ' registered cases shown';
  const rows = visibleCases.map((caseTrace) => {
    const button = element('button', caseTrace.case_id, 'text-button');
    button.type = 'button';
    button.setAttribute('aria-controls', 'pilot-case-detail');
    button.setAttribute('aria-expanded', 'false');
    button.addEventListener('click', () => pilotCaseDetail(caseTrace, drilldown, button));
    return [
      button,
      caseTiming(caseTrace.baseline),
      caseTiming(caseTrace.pilot),
      caseTrace.pilot.independently_missed
        ? pill(caseAdjudication(caseTrace.pilot), 'rose') : caseAdjudication(caseTrace.pilot),
    ];
  });
  container.replaceChildren(table(
    ['Case', 'Baseline acknowledgement', 'Pilot acknowledgement', 'Pilot adjudication'], rows,
  ));
}

pilotCaseFilter.addEventListener('change', renderPilotCases);
byId('pilot-open-cases').addEventListener('click', () => byId('pilot-case-title').focus());
const showPilotLine = (step, text) => window.HydroShieldFrame.line('pilot', step, text);

function renderReplay(replay) {
  const hasRoutes = Boolean(replay?.routes?.length);
  byId('pilot-replay-panel').hidden = !hasRoutes;
  byId('pilot-case-filter').querySelector('option[value="replayed"]').hidden = !hasRoutes;
  if (!hasRoutes) {
    byId('pilot-replay-routes').replaceChildren();
    byId('pilot-replay-provenance').replaceChildren();
    return;
  }
  const hasPriorTiming = replay.prior_scenario !== 'matched';
  byId('pilot-replay-description').textContent = hasPriorTiming
    ? 'Each case reuses its existing warranted review episode. Coverage changes only after a separate simulated operator acknowledgement.'
    : 'Each timely delivery clears a routing miss and adds a warranted review. Only a separate simulated operator acknowledgement changes coverage.';
  const columns = ['Case', 'Delivered to duty queue (UTC)', 'Operator acknowledged (UTC)', 'Review episode'];
  if (hasPriorTiming) columns.splice(1, 0, 'Prior acknowledgement');
  const routes = replay.routes.map((route) => {
    const row = [route.case_id, route.delivered_at_utc, route.operator_acknowledged_at_utc || 'No record', route.review_id];
    if (hasPriorTiming) row.splice(1, 0, caseTiming(route.prior_outcome));
    return row;
  });
  byId('pilot-replay-routes').replaceChildren(table(columns, routes, 'compact'));
  byId('pilot-replay-provenance').replaceChildren(
    element('p', 'Run · ' + replay.replay_id),
    element('p', 'Replay SHA-256 · ' + replay.replay_sha256, 'case-digest'),
    element('p', 'Prior comparison SHA-256 · ' + replay.source_comparison_sha256, 'case-digest'),
  );
}

function renderWorkloadAudit(audit) {
  byId('pilot-workload-panel').hidden = !audit;
  if (!audit) return;
  const {false_review_trace: trace, warranted_review_ids: warranted, similar_warranted: similar} = audit;
  const suppressed = trace.filter((row) => row.earlier_review_id).length;
  byId('pilot-workload-result').textContent = `${suppressed} exact duplicates suppressed. All ${warranted.length} warranted review episodes kept.`;
  const container = byId('pilot-workload-trace');
  container.replaceChildren(table(
    ['Review', 'Observed (UTC)', 'Source packet', 'Earlier matching review', 'Workload decision'],
    trace.map((review) => [
      review.review_id, review.observed_at_utc, review.packet_id, review.earlier_review_id || 'None',
      review.disposition === 'SUPPRESS_EXACT_DUPLICATE'
        ? 'Suppress repeat with same station, packet and payload'
        : 'Keep distinct packet for review',
    ]),
  ));
  byId('pilot-warranted-list').replaceChildren(...warranted.map((id) => element('li', id)));
  byId('pilot-similar-panel').hidden = !similar;
  if (similar) {
    byId('pilot-similar-trace').replaceChildren(table(
      ['Earlier review', 'Later review', 'Field that differs', 'Result'],
      similar.map((row) => [row.earlier_review_id, row.later_review_id, row.different_field, 'Both kept']),
    ));
  }
}

const reviewGateDecisions = {
  CLOSE_NO_BREACH: 'Close · Two valid readings within threshold',
  KEEP_INCOMPLETE_WINDOW: 'Keep for manual review · Incomplete or invalid window',
  KEEP_ISOLATED_BREACH: 'Keep for manual review · One elevated reading',
  KEEP_SUSTAINED_BREACH: 'Keep review · Sustained breach',
};

function renderReviewGate(audit) {
  byId('pilot-review-gate-panel').hidden = !audit;
  if (!audit) return;
  const kept = new Set(audit.warranted_review_ids);
  const closed = audit.trace.filter((row) => row.disposition === 'CLOSE_NO_BREACH').length;
  byId('pilot-review-gate-summary').textContent = `${closed} ${closed === 1 ? 'alert' : 'alerts'} closed using two valid readings at or below the ${audit.threshold_ntu} NTU fixture threshold. All ${kept.size} warranted alerts kept. Manual review still counts toward workload.`;
  const columns = ['Review', 'Readings (UTC)', 'Gate disposition'];
  const traceRow = (row) => {
    const evidence = row.expected_utc.map((time) => {
      const found = row.readings.filter((entry) => entry.observed_at_utc === time);
      const observations = found.map((entry) => `${entry.value_ntu} NTU (${entry.quality_status})`);
      return `${time.slice(0, 16).replace('T', ' ')} ${observations.join(', ') || 'missing'}`;
    });
    return [row.review_id, evidence.join(' · '), reviewGateDecisions[row.disposition]];
  };
  const mainTrace = audit.trace.filter((row) => !kept.has(row.review_id));
  const warrantedTrace = audit.trace.filter((row) => kept.has(row.review_id));
  byId('pilot-review-gate-trace').replaceChildren(table(columns, mainTrace.map(traceRow)));
  byId('pilot-review-gate-kept').replaceChildren(
    table(columns, warrantedTrace.map(traceRow)),
    element('p', `Source · ${audit.source_revision} / ${audit.sensor_id} / ${audit.calibration_revision}`),
    element('p', 'Evidence SHA-256 · ' + audit.evidence_sha256, 'case-digest'),
  );
}

const operatorDecisions = {
  REQUEST_MANUAL_VERIFICATION: 'Request manual verification',
  ACKNOWLEDGE_SUSTAINED_REVIEW: 'Acknowledge sustained-breach review',
};

function renderOperatorAudit(audit) {
  byId('pilot-operator-panel').hidden = !audit;
  if (!audit) return;
  byId('pilot-operator-decision').textContent = `${audit.review_id} · ${operatorDecisions[audit.decision]}`;
  const labels = {
    SECOND_READING_OBSERVED: 'Second reading observed',
    RULE_EVALUATED: 'Evidence gate evaluated',
    OPERATOR_DISPOSITION: 'Simulated operator decision',
  };
  const descriptions = {
    SECOND_READING_OBSERVED: ({value_ntu, quality_status}) => `${value_ntu} NTU (${quality_status})`,
    RULE_EVALUATED: ({disposition, valid_breaches}) => `${reviewGateDecisions[disposition]} · ${valid_breaches} of 2 scheduled readings breached`,
    OPERATOR_DISPOSITION: ({decision, role}) => `${role} · ${operatorDecisions[decision]}`,
  };
  byId('pilot-operator-audit').replaceChildren(table(
    ['Event', 'Time (UTC)', 'Actor', 'Evidence or decision'],
    audit.events.map((event) => [labels[event.event_type], event.occurred_at_utc,
      event.actor_id, descriptions[event.event_type](event.details)]),
  ));
  byId('pilot-operator-digests').replaceChildren(
    element('p', 'Source evidence SHA-256 · ' + audit.anchor_sha256, 'case-digest'),
    table(['Event', 'Previous SHA-256', 'Event SHA-256'], audit.events.map((event) => [
      labels[event.event_type], pilotBindingValue('previous_sha256', event.previous_sha256),
      pilotBindingValue('event_sha256', event.event_sha256),
    ])),
    element('p', 'Final event SHA-256 · ' + audit.head_sha256, 'case-digest'),
  );
}

function renderPilotSummary(receipt) {
  const guardrails = byId('pilot-decision-guardrails');
  guardrails.replaceChildren();
  guardrails.hidden = true;
  if (!receipt) {
    showPilotLine('reading', 'The two reports do not match.');
    showPilotLine('rule', 'No comparison. Both reports must cover the same cases.');
    for (const id of ['pilot-median', 'pilot-improvement', 'pilot-coverage',
      'pilot-coverage-counts', 'pilot-decision', 'pilot-decision-reason', 'pilot-horizon']) {
      byId(id).textContent = '';
    }
    return;
  }
  const {
    baseline, pilot, decision, guardrail_failures, median_minutes_saved: saved,
    relative_reduction_percent: reduction, meets_25_percent_hypothesis: target,
  } = receipt;
  const ack = pilot.acknowledgement;
  showPilotLine('reading', `Acknowledged in time: ${ack.acknowledged_cases} of ${ack.mature_cases} cases.`);
  showPilotLine('rule', `${target === null ? 'The 25% target could not be checked.' : target ? 'The 25% target is met.' : 'The 25% target is not met.'} Limits broken: ${guardrail_failures.length} of 5.`);
  byId('pilot-median').textContent = pilotMinutes(ack.median_acknowledgement_minutes);
  const improvement = saved === null ? 'Median comparison unavailable'
    : saved === 0 ? 'No median change'
    : pilotMinutes(Math.abs(saved)) + (saved > 0 ? ' faster' : ' slower');
  byId('pilot-improvement').textContent = [
    improvement,
    reduction === null ? '' : pilotReduction.format(Math.abs(reduction)) + '%' +
      (reduction >= 0 ? '' : ' increase'),
    target === null ? '' : target ? '25% hypothesis met' : '25% hypothesis unmet',
  ].filter(Boolean).join(' · ');
  byId('pilot-coverage').textContent = pilotPercent(ack.acknowledgement_coverage);
  byId('pilot-coverage-counts').textContent = ack.acknowledged_cases + ' of ' +
    ack.mature_cases + ' mature cases';
  byId('pilot-horizon').textContent = 'Follow-up window · ' + pilotMinutes(ack.acknowledgement_window_minutes);
  byId('pilot-decision').textContent = decision.replaceAll('_', ' ');
  const reasons = {
    HOLD: `${guardrail_failures.length} ${guardrail_failures.length === 1 ? 'guardrail' : 'guardrails'} failed. Values show baseline → pilot.`,
    INSUFFICIENT_EVIDENCE: 'Some guardrails or the timing target could not be evaluated.',
    TARGET_NOT_MET: 'The median reduction fell below 25%.',
    READY_FOR_HUMAN_REVIEW: 'All five guardrails passed and the timing target was met.',
  };
  byId('pilot-decision-reason').textContent = reasons[decision];
  for (const [, value, guardrail] of pilotOutcomeMeasures) {
    if (guardrail_failures.includes(guardrail)) {
      guardrails.append(element('li', `${pilotGuardrails[guardrail]} · ${value(baseline)} → ${value(pilot)}`));
    }
  }
  guardrails.hidden = !guardrails.childElementCount;
}

function renderPilot() {
  const scenario = currentPilotScenario();
  const receipt = matchedPilotReceipt(scenario);
  const mismatchFields = scenario.mismatch_fields || [];
  const verdict = byId('pilot-cohort-verdict');
  verdict.className = 'pill ' + (receipt ? 'teal' : 'rose');
  verdict.textContent = receipt ? 'Cohort matched' : 'Comparison blocked';
  const replacement = scenario.case_replacement;
  byId('pilot-cohort-status').textContent = receipt
    ? 'Both reports share the same scope and denominators. Workflow guardrails determine the result below.'
    : mismatchFields.map((key) => pilotBindingLabels[key]).join(', ') +
      (mismatchFields.length === 1 ? ' differs. ' : ' differ. ') +
      (replacement ? `The pilot substituted ${replacement.pilot_case_id} for ${replacement.baseline_case_id}. ` : '') +
      'Comparison metrics, case review and CSV export are unavailable for this pair.';
  byId('pilot-cohort-details').open = !receipt;
  byId('pilot-cohort-fields').replaceChildren(table(
    ['Field', 'Baseline report', 'Pilot report', 'Check'],
    Object.entries(scenario.baseline_binding).map(([key, value]) => [
      pilotBindingLabels[key],
      pilotBindingValue(key, value),
      pilotBindingValue(key, scenario.pilot_binding[key]),
      mismatchFields.includes(key) ? pill('Mismatch', 'rose') : 'Match',
    ]),
    'compact',
  ));

  byId('download-pilot-csv').disabled = !receipt;
  byId('pilot-export-scope').textContent = receipt
    ? 'Baseline and pilot metrics with cohort digest'
    : 'CSV export requires a matched cohort';
  byId('pilot-export-status').textContent = '';
  byId('pilot-results').hidden = !receipt;
  const replay = receipt ? scenario.replay : null;
  renderReplay(replay);
  renderWorkloadAudit(replay?.workload_audit);
  renderReviewGate(replay?.review_gate_audit);
  renderOperatorAudit(replay?.operator_audit);
  window.HydroShieldWorkloadFit.render(receipt ? scenario.workload_fit : null);
  pilotCaseFilter.value = replay?.routes ? 'replayed'
    : pilotPair.value.startsWith('fresh_') ? 'all' : 'exceptions';
  renderPilotCases();
  renderPilotSummary(receipt);
  if (!receipt) {
    byId('pilot-table').replaceChildren();
    return;
  }

  const comparisonColumns = replay
    ? ['Outcome', 'Baseline fixture', pilotRunLabels[replay.prior_scenario],
      pilotRunLabels[pilotPair.value], 'Replay guardrail vs baseline', 'Change vs prior run']
    : [pilotColumnLabels[0], pilotColumnLabels[1],
      pilotPair.value === 'fresh_matched' ? pilotRunLabels.fresh_matched : pilotColumnLabels[2], 'Guardrail'];
  byId('pilot-table').replaceChildren(table(
    comparisonColumns, pilotComparisonRows(receipt, true, replay),
  ));
}

pilotPair.addEventListener('change', renderPilot);
byId('download-pilot-csv').addEventListener('click', () => {
  const scenario = currentPilotScenario();
  const receipt = matchedPilotReceipt(scenario);
  if (!receipt) return;
  const baselineAck = receipt.baseline.acknowledgement;
  const pilotAck = receipt.pilot.acknowledgement;
  const rows = [
    scenario.replay || pilotPair.value === 'fresh_matched'
      ? ['Outcome', 'Baseline fixture', pilotRunLabels[pilotPair.value]] : pilotColumnLabels,
    ['Follow-up horizon', pilotMinutes(baselineAck.acknowledgement_window_minutes), pilotMinutes(pilotAck.acknowledgement_window_minutes)],
    ...pilotComparisonRows(receipt),
    ['Acknowledgement coverage', pilotPercent(baselineAck.acknowledgement_coverage), pilotPercent(pilotAck.acknowledgement_coverage)],
    ['Workflow decision', '', receipt.decision.replaceAll('_', ' ')],
    ['Failed guardrails', '', receipt.guardrail_failures.map((code) => pilotGuardrails[code]).join('; ')],
    ['Matched cohort SHA-256', receipt.matched_cohort_sha256, receipt.matched_cohort_sha256],
  ];
  if (scenario.replay) {
    const {replay} = scenario;
    rows.push(
      ['Synthetic replay ID', '', replay.replay_id],
      ['Original comparison SHA-256', '', replay.source_comparison_sha256],
      ['Replay SHA-256', '', replay.replay_sha256],
    );
    if (replay.workload_audit) {
      const {false_review_trace: trace, warranted_review_ids: warranted} = replay.workload_audit;
      for (const review of trace) {
        rows.push([review.review_id, review.earlier_review_id || '', review.disposition]);
      }
      rows.push(['Warranted review IDs kept', '', warranted.join(' · ')]);
    }
    if (replay.review_gate_audit) {
      const gate = replay.review_gate_audit;
      for (const entry of gate.trace) rows.push([entry.review_id, entry.valid_breaches, entry.disposition]);
      rows.push(['Review gate evidence SHA-256', '', gate.evidence_sha256]);
    }
    if (replay.operator_audit) {
      const audit = replay.operator_audit;
      rows.push(['Simulated operator decision', audit.review_id, audit.decision]);
      rows.push(['Operator audit anchor SHA-256', '', audit.anchor_sha256]);
      for (const event of audit.events) rows.push([event.event_type, event.occurred_at_utc, event.event_sha256]);
    }
  }
  if (scenario.workload_fit) {
    rows.push(['Daily review count fit MSE (reviews squared)', scenario.workload_fit.flat_mse, scenario.workload_fit.best_mse]);
  }
  const csv = rows.map((row) =>
    row.map((cell) => '"' + String(cell).replaceAll('"', '""') + '"').join(',')
  ).join('\r\n');
  const url = URL.createObjectURL(new Blob([csv + '\r\n'], {type: 'text/csv;charset=utf-8'}));
  const link = element('a');
  link.href = url;
  link.download = 'hydroshield-synthetic-pilot-results.csv';
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  byId('pilot-export-status').textContent = 'Pilot results CSV download started.';
});

for (const [name, status, evidence, target] of nistFunctions) {
  const row = byId('nist-rows').insertRow();
  const heading = element('th', name);
  heading.scope = 'row';
  row.append(heading);
  row.insertCell().append(pill(status, status === 'Partial' ? 'amber' : 'rose'));
  row.insertCell().textContent = evidence;
  row.insertCell().textContent = target;
}

const globe = window.HydroShieldGlobe.initGlobe(byId('globe'), {
  selected: 'blumenau',
  onSelect(key) {
    byId('globe-location').textContent = key === 'itajai' ? 'Itajaí' : 'Blumenau';
  },
});
byId('zoom-in').addEventListener('click', () => globe.zoomIn());
byId('zoom-out').addEventListener('click', () => globe.zoomOut());
byId('reset-globe').addEventListener('click', () => {
  globe.reset();
  byId('globe-location').textContent = 'Itajaí–Blumenau';
});
for (const control of document.querySelectorAll('[data-map-place]')) {
  control.addEventListener('click', () => {
    const {mapPlace: place} = control.dataset;
    globe.focus(place);
    byId('globe-location').textContent = place === 'itajai' ? 'Itajaí' : 'Blumenau';
  });
}
updateScopeHint();
renderOperations();
renderWater();
renderCyber();
renderPilot();
const floodGauge = cases.find((record) => record.id === 'FLD-01');
cameraStatus = window.HydroShieldFloodReview.init(floodGauge);
cameraStatus.show(document.querySelector('.view:not([hidden])').id);
renderIndicators(floodGauge);
loadIntakeOverview();
window.addEventListener('pageshow', (event) => {
  if (!event.persisted) return;
  loadIntakeOverview();
  cameraStatus.refresh();
});
renderSatelliteEvidence();
renderFrameworkReceipt();
