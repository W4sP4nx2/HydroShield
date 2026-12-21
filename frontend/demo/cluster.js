'use strict';

// Only the private gateway marks a page as replicated. Keep the standalone bundle offline.
(() => {
  if (!document.querySelector('meta[name="hs-cluster"][content="local"]')) return;
  const roles = window.HydroShieldRoles;
  const byId = (id) => document.getElementById(id);
  const panel = byId('cluster-panel');
  const buttons = [...panel.querySelectorAll('[data-job]')];
  const note = byId('cluster-result');
  let busy = false;
  let lastRole;
  let generation = 0;
  const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

  async function api(path, body) {
    const options = body ? {method: 'POST', body: JSON.stringify(body), headers: {'Content-Type': 'application/json'}} : {};
    if (path === '/jobs' && body) options.headers['Idempotency-Key'] = crypto.randomUUID();
    const response = await fetch('/demo/cluster' + path, {...options, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(9000)});
    if (!response.ok) {
      if (response.status === 429) throw new Error('Limit reached. Try again in ' + response.headers.get('Retry-After') + ' seconds.');
      throw new Error(response.status === 401 ? 'Sign in again.' : 'Service unavailable. Refresh to check again.');
    }
    return response.json();
  }

  function access() {
    const role = roles.current();
    if (lastRole !== role) {
      generation += 1;
      lastRole = role;
      note.textContent = '';
      byId('cluster-log').replaceChildren();
    }
    const allowed = roles.can('use_mcp');
    for (const button of buttons) button.disabled = busy || !allowed;
    byId('cluster-help').hidden = allowed;
    byId('cluster-events').hidden = !roles.can('view_logs');
  }

  async function refresh() {
    if (location.hash !== '#system' || document.hidden) return;
    panel.hidden = false;
    access();
    const version = generation;
    try {
      const {ready, workers, metrics, queue, pending_alerts: alerts} = await api('');
      const down = Object.keys(workers).filter((name) => workers[name] < 0);
      byId('cluster-ready').textContent = ready + ' of 2 replicas · ' + (3 - down.length) + ' of 3 workers';
      byId('cluster-ready').classList.toggle('degraded', ready < 2 || down.length > 0);
      byId('cluster-queue').textContent = [queue.waiting + ' queued', queue.running + ' running', queue.failed + ' failed',
        'Oldest wait ' + queue.oldest + 's', alerts + ' alerts pending', ...down.map((n) => n + ' offline')].join(' · ');
      byId('cluster-traffic').textContent = [metrics.rpm + ' requests/min', 'p95 ' + metrics.p95 + ' ms',
        metrics.errors + ' errors', metrics.limited + ' limited', metrics.retries + ' retries'].join(' · ');
      if (byId('cluster-events').open && roles.can('view_logs')) {
        const rows = await api('/events');
        if (version !== generation) return;
        byId('cluster-log').replaceChildren(...rows.slice(0, 8).map((row) => {
          const line = document.createElement('li');
          line.textContent = [row.service, row.status, row.route, row.ms + ' ms', row.trace.slice(0, 10)].join(' · ');
          return line;
        }));
      }
    } catch {
      byId('cluster-ready').textContent = 'Status unavailable';
      byId('cluster-traffic').textContent = byId('cluster-queue').textContent = '';
    }
  }

  async function run(mode) {
    if (busy || !roles.can('use_mcp')) return;
    busy = true;
    access();
    const version = generation;
    try {
      const body = mode === 'ml' ? {kind: 'ml', scene: 'SAT-01'} : {kind: 'rust'};
      if (mode === 'upload') {
        note.textContent = 'Uploading the registered 8 MiB sample…';
        const grant = await api('/uploads', {});
        if (!/^\/batch\/[a-f0-9]{64}$/.test(grant.path) || grant.size !== 8388608) throw new Error('Invalid upload grant.');
        const response = await fetch('http://' + location.hostname + ':8873' + grant.path, {
          method: 'PUT', headers: {'Content-Type': 'application/octet-stream'}, body: new Uint8Array(grant.size).fill(2),
          credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(50000)});
        if (!response.ok) throw new Error('Upload failed verification.');
        body.upload = grant.id;
      }
      if (version !== generation) return;
      let job = await api('/jobs', body);
      while (version === generation) {
        const trace = ' · Trace ' + job.trace.slice(0, 10);
        if (job.state === 'succeeded') {
          note.textContent = (job.kind === 'rust' ? job.result.windows.toLocaleString('en') + ' windows verified'
            : job.result.scene + ' processed in ' + job.result.ms + ' ms · Hold retained') + trace;
          break;
        }
        if (job.state === 'failed' || job.state === 'expired') throw new Error(job.error || 'Job expired.');
        note.textContent = (job.state === 'running' ? 'Running' : 'Queued') + trace;
        await wait(750);
        job = await api('/jobs/' + job.id);
      }
    } catch (error) {
      if (version === generation) note.textContent = error.message;
    } finally {
      busy = false;
      access();
      void refresh();
    }
  }

  for (const button of buttons) button.addEventListener('click', () => { void run(button.dataset.job); });
  for (const trigger of [byId('system-refresh'), byId('cluster-events')]) {
    trigger.addEventListener(trigger.tagName === 'DETAILS' ? 'toggle' : 'click', () => { void refresh(); });
  }
  roles.watch(access);
  window.addEventListener('hashchange', () => { void refresh(); });
  setInterval(() => { void refresh(); }, 5000);
  void refresh();
})();
