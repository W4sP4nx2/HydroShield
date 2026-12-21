'use strict';

const byId = (id) => document.getElementById(id);
const status = byId('rehearsal-status');
const reload = byId('rehearsal-refresh');
const caseList = byId('rehearsal-cases');
const cohort = byId('rehearsal-pilot');
const utcTime = (timestamp) => timestamp.slice(11, 16) + ' UTC';
let busy = false;
let recovery = null;
let loading = false;
// An unloaded permission table and the signed-out "everyone" role have different labels.
let roleId = null;
let renderedRole;
const APPROVER = 'demo-duty-supervisor';

class RequestError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function rows(items) {
  const list = element('dl', undefined, 'setting-list');
  for (const [label, value] of items) {
    const row = element('div');
    row.append(element('dt', label), element('dd', value));
    list.append(row);
  }
  return list;
}

function evidence(record) {
  const health = record.sensor_health;
  const readingRows = record.expected_times.map((time) => {
    const readings = record.records.filter((item) => item.observed_at_utc === time);
    const readingIds = record.usable_reading_ids_by_time;
    const candidates = readings.filter((item) =>
      item.quality_status === 'valid' && (
        readingIds ? item.record_id === readingIds[time]
          : time === health.last_observed_at_utc || record.trigger_record_ids.includes(item.record_id)
      )
    );
    if (candidates.length === 1) {
      const sample = candidates[0];
      return [utcTime(time), sample.value + ' ' + sample.unit + ' · ' + sample.record_id];
    }
    return [utcTime(time), readings.length ? 'No usable reading' : 'Missing reading'];
  });
  const healthText = health.last_observed_at_utc
    ? health.state + ' · last observed ' + utcTime(health.last_observed_at_utc) + ' · ' +
      health.age_minutes + ' min old at the decision'
    : health.state + ' · no usable scheduled reading';
  const scada = record.scada_records;
  const lab = record.laboratory_result;
  const section = element('div');
  section.append(
    element('h3', 'Turbidity sensor'),
    rows([...readingRows, ['Sensor freshness', healthText]]),
    element('h3', 'SCADA historian'),
    rows([['Intake pump', scada[0].value], ['Turbidity feed', scada[1].value.replaceAll('_', ' ')],
      ['Historian timestamp', utcTime(scada[1].observed_at_utc)]]),
    element('h3', 'Raw-water laboratory result'),
    rows([['Bench turbidity', lab.result_value + ' ' + lab.result_unit + ' · ' + lab.interpretation],
      ['Sample', lab.sample_id], ['Collected / reported', utcTime(lab.collected_at_utc) + ' / ' + utcTime(lab.reported_at_utc)]]),
  );
  return section;
}

const {can, who} = window.HydroShieldRoles;

function waitingFor(permission) {
  if (roleId === null) return element('p', 'Checking permissions…', 'context-inline');
  return element('p', 'Waiting for: ' + who(permission) + '. Sign in with that demo account at the top of the page to continue.', 'context-inline');
}

function casePanel(record, ack, approval) {
  const article = element('article', undefined, 'panel');
  const heading = element('div', undefined, 'panel-heading');
  const title = element('h2', record.case_id, 'intake-case-title');
  title.id = 'intake-case-' + encodeURIComponent(record.case_id);
  title.tabIndex = -1;
  article.setAttribute('aria-labelledby', title.id);
  const qualified = record.state === 'QUALIFIED';
  const stale = record.sensor_health.state === 'STALE';
  heading.append(
    title,
    element('span', ack ? 'Acknowledged' : qualified ? 'Review required' : 'Evidence hold',
      'pill ' + (ack ? 'teal' : qualified ? 'amber' : 'rose')),
  );
  article.append(heading, evidence(record), element('p', qualified
    ? 'Two scheduled readings above ' + record.rule.upper_limit + ' NTU. Qualified at ' + utcTime(record.qualified_at_utc) + '.'
    : stale
      ? 'The second reading is missing and the last value is stale. The intake case stays on hold. The supervisor can refer the feed issue to OT.'
      : 'The required intake evidence is incomplete. Acknowledgement is unavailable.', 'context-inline'));
  article.append(element('p', 'Evidence receipt ' + record.evidence_sha256.slice(0, 16), 'muted'));

  if (ack) {
    article.append(element('p', 'Duty operator ' + ack.reviewer + ' acknowledged at ' +
      utcTime(ack.simulated_acknowledged_at_utc) + ' on the rehearsal clock.', 'context-inline'));
  } else if (qualified) {
    article.append(can('acknowledge') ? acknowledgementForm(record) : waitingFor('acknowledge'));
  }
  if (record.handoff) {
    article.append(handoffPanel(record, ack, approval));
  }
  return article;
}

function decisionForm(record, path, label, field, message) {
  const form = element('form', undefined, 'handoff');
  form.setAttribute('aria-label', label);
  const confirmLabel = element('label', undefined, 'confirm-review');
  const confirmation = element('input');
  confirmation.type = 'checkbox';
  confirmation.required = true;
  confirmLabel.append(confirmation, document.createTextNode(path === 'acknowledge'
    ? 'I reviewed this evidence' : 'I approve this simulated referral'));
  const submit = element('button', label, 'button primary');
  submit.type = 'submit';
  form.append(field.label, confirmLabel, submit);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (busy || recovery) return;
    const titleId = 'intake-case-' + encodeURIComponent(record.case_id);
    const recorded = message + record.case_id + '.';
    setBusy(true);
    try {
      try {
        const receipt = await request('/demo/intake/cases/' + encodeURIComponent(record.case_id) + '/' + path, {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            [field.key]: field.control.value.trim(),
            confirmed: confirmation.checked,
            evidence_sha256: record.evidence_sha256,
          }),
        });
        if (receipt?.case_id !== record.case_id || receipt.evidence_sha256 !== record.evidence_sha256) {
          throw new Error('Unexpected decision receipt');
        }
      } catch (error) {
        if (error instanceof RequestError && error.code < 500 && error.code !== 409) {
          status.textContent = error.message;
          field.control.focus();
        } else {
          const reason = error instanceof RequestError && error.code === 409
            ? error.message : 'The decision could not be confirmed.';
          requireRefresh(titleId, reason);
        }
        return;
      }
      try {
        await refresh();
        status.textContent = recorded;
        focusTitle(titleId);
      } catch {
        requireRefresh(titleId, recorded, recorded);
      }
    } finally {
      setBusy(false);
      if (recovery) reload.focus();
    }
  });
  return form;
}

function acknowledgementForm(record) {
  const label = element('label', 'Duty operator demo alias');
  const control = element('input');
  control.required = true;
  control.maxLength = 70;
  control.autocomplete = 'off';
  label.append(control);
  return decisionForm(record, 'acknowledge', 'Acknowledge intake case',
    {label, control, key: 'reviewer'}, 'Acknowledgement recorded for ');
}

function handoffPanel(record, ack, approval) {
  const plan = record.handoff;
  const section = element('section');
  section.append(element('h3', 'Handoff to ' + plan.recipient_role));
  if (approval) {
    section.append(element('p', 'Simulated handoff approved by the ' + approval.approver_role +
      ' (' + approval.approved_by + ') for the ' + approval.recipient_role + '.', 'context-inline'));
    return section;
  }
  section.append(element('p', 'Approval required from the ' + plan.approver_role + '.', 'muted'));
  if (plan.requires_acknowledgement && !ack) {
    section.append(element('p', 'Awaiting duty operator acknowledgement.', 'context-inline'));
    return section;
  }
  if (!can('refer')) {
    section.append(waitingFor('refer'));
    return section;
  }
  const label = element('p', 'You act as the ' + plan.approver_role + '.', 'muted');
  const control = {value: APPROVER, focus: () => section.querySelector('input').focus()};
  section.append(decisionForm(record, 'handoff', 'Approve simulated handoff',
    {label, control, key: 'approver_id'}, 'Simulated handoff recorded for '));
  return section;
}

function metric(label, value) {
  const card = element('div', undefined, 'stat');
  card.append(element('span', label, 'stat-name'), element('strong', value));
  return card;
}

async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new RequestError(response.status, typeof payload?.detail === 'string'
      ? payload.detail : 'Check the selected role and confirmation.');
  }
  return response.json();
}

function setBusy(value) {
  busy = value;
  reload.disabled = value;
  for (const submit of caseList.querySelectorAll('button[type="submit"]')) {
    submit.disabled = value || recovery !== null;
  }
}

function requireRefresh(titleId, reason, recorded = '') {
  recovery = {titleId, reason, recorded};
  status.textContent = reason + ' Refresh case state to update the cases and cohort.';
  reload.hidden = false;
  cohort.hidden = true;
}

async function refresh() {
  const data = await request('/demo/intake/state');
  void window.HydroShieldRoles.syncIntake(data);
  const active = document.activeElement;
  const focusedCase = active?.classList.contains('intake-case-title') ? active.id : null;
  caseList.replaceChildren(...data.cases.map((record) =>
    casePanel(record, data.acknowledgements[record.case_id], data.handoffs[record.case_id])
  ));
  const pilot = data.pilot;
  byId('rehearsal-decision').textContent = pilot.decision;
  byId('rehearsal-metrics').replaceChildren(
    metric('Acknowledged within 60 minutes', pilot.acknowledged_cases + ' / ' + pilot.mature_cases),
    metric('Median simulated acknowledgement', pilot.median_acknowledgement_minutes === null
      ? 'Pending' : pilot.median_acknowledgement_minutes + ' min'),
    metric('Independently registered misses', String(pilot.missed_event_ids.length)),
  );
  byId('rehearsal-miss').textContent = pilot.missed_event_ids.length
    ? 'Held case remains in the cohort · ' + pilot.missed_event_ids.join(', ') + '.'
    : 'All registered cases were detected.';
  cohort.hidden = false;
  reload.hidden = true;
  recovery = null;
  renderedRole = roleId;
  if (focusedCase) focusTitle(focusedCase);
}

function focusTitle(id) {
  const title = byId(id);
  if (title?.classList.contains('intake-case-title') || title?.id === 'rehearsal-title') {
    title.focus({preventScroll: true});
    title.scrollIntoView({block: 'start'});
  }
}

reload.addEventListener('click', async () => {
  if (busy || !recovery) return;
  const {titleId, reason, recorded} = recovery;
  setBusy(true);
  try {
    await refresh();
    status.textContent = recorded || 'Case state refreshed.';
    focusTitle(titleId);
  } catch {
    status.textContent = reason + ' Case state is still unavailable.';
  } finally {
    setBusy(false);
    if (recovery) reload.focus();
  }
});

window.addEventListener('hashchange', () => focusTitle(location.hash.slice(1)));
async function show() {
  // Sign-in lookup and token renewal can finish in either order relative to
  // the first case request. Render once with the role current at response time.
  if (loading || busy || recovery || renderedRole === roleId) return;
  loading = true;
  const first = renderedRole === undefined;
  try {
    await refresh();
    status.textContent = '';
    if (first) focusTitle(location.hash.slice(1));
  } catch {
    requireRefresh('rehearsal-title', 'Case evidence is unavailable.');
  } finally {
    loading = false;
  }
}
window.HydroShieldRoles.watch(({id}) => {
  roleId = id;
  void show();
});
void show();
