'use strict';

(() => {
  const REFRESH_MS = 60000;
  const byId = (id) => document.getElementById(id);

  async function read(path) {
    const response = await fetch(path, {cache: 'no-store', signal: AbortSignal.timeout(15000)});
    if (!response.ok) throw new Error('Alerts are not available. The agent service may be stopped.');
    return response.json();
  }

  function row(alert) {
    const item = document.createElement('li');
    const name = Object.assign(document.createElement('strong'), {textContent: alert.source});
    const text = Object.assign(document.createElement('span'), {textContent: alert.message});
    const pill = document.createElement('span');
    pill.className = `pill ${alert.needs_person ? 'amber' : 'neutral'}`;
    pill.textContent = alert.needs_person ? 'Needs a person' : 'For information';
    item.append(name, text, pill);
    return item;
  }

  async function load() {
    if (!['http:', 'https:'].includes(location.protocol)) {
      byId('alerts-count').textContent = 'Offline';
      return;
    }
    try {
      const [feed, intake] = await Promise.all([
        read('/agents/api/alerts'), read('/demo/intake/state').catch(() => ({})),
      ]);
      // The operator walkthrough keeps its own record, so a case handed off there is no longer waiting.
      const alerts = feed.alerts.filter((alert) =>
        alert.kind !== 'CASE_WAITING' || !intake.handoffs?.[alert.source]);
      byId('alerts-count').textContent = `${alerts.length} open`;
      byId('alerts-list').replaceChildren(...alerts.map(row));
      byId('alerts-status').textContent = alerts.length ? '' : 'Nothing is waiting.';
    } catch (error) {
      byId('alerts-count').textContent = 'Unavailable';
      byId('alerts-list').replaceChildren();
      byId('alerts-status').textContent = error.message;
    }
  }

  void load();
  setInterval(() => { if (!document.hidden) void load(); }, REFRESH_MS);
})();
