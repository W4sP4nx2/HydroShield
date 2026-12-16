'use strict';

(() => {
  const REFRESH_MS = 60000;
  const byId = (id) => document.getElementById(id);

  async function read(path) {
    const response = await fetch(path, {cache: 'no-store', signal: AbortSignal.timeout(15000)});
    if (!response.ok) throw new Error('Alerts are not available. The agent service may be stopped.');
    return response.json();
  }

  // Anything that needs a person is a card under the bell, so this list shows only service notices.
  function row(alert) {
    const item = document.createElement('li');
    const name = Object.assign(document.createElement('strong'), {textContent: alert.source});
    const text = Object.assign(document.createElement('span'), {textContent: alert.message});
    item.append(name, text);
    return item;
  }

  async function load() {
    if (!['http:', 'https:'].includes(location.protocol)) {
      byId('alerts-count').textContent = 'Offline';
      return;
    }
    try {
      const feed = await read('/agents/api/alerts');
      const alerts = feed.alerts.filter((alert) => alert.kind === 'SERVICE');
      byId('alerts-count').textContent = `${alerts.length} open`;
      byId('alerts-list').replaceChildren(...alerts.map(row));
      byId('alerts-status').textContent = alerts.length ? '' : 'Every service is answering. Cases that need you are under the bell.';
    } catch (error) {
      byId('alerts-count').textContent = 'Unavailable';
      byId('alerts-list').replaceChildren();
      byId('alerts-status').textContent = error.message;
    }
  }

  void load();
  setInterval(() => { if (!document.hidden) void load(); }, REFRESH_MS);
})();
