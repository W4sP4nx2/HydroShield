'use strict';

window.HydroShieldConnections = (() => {
  const roles = window.HydroShieldRoles;
  const local = !document.querySelector('meta[name="hs-hosted"]') &&
    (['127.0.0.1', 'localhost'].includes(location.hostname)
    || Boolean(document.querySelector('meta[name="hs-cluster"][content="staging"]')));
  const messages = {
    busy: 'Request in progress. Try again.',
    unavailable: 'Provider unavailable. Try again.',
    invalid: 'Unexpected provider response.',
    limit: 'Provider limit reached. Try later.',
    expired: 'Session expired. Connect again.',
    denied: 'The provider refused access.',
    unsupported: 'Required MCP tool unavailable.',
    sample: 'The sample query failed. Try again.',
    timeout: 'Request timed out. Try again.',
    unknown: 'Check the local server and refresh.',
    signedOut: 'Sign in again to connect.',
    close: 'Disconnected locally. Remote closure unconfirmed.',
    wait: 'Reconnect paused for a minute after a failed try.',
  };
  const actions = {connect: 'Connecting…', reconnect: 'Reconnecting…', test: 'Testing…', disconnect: 'Disconnecting…'};
  const hint = document.getElementById('plugin-hint');
  const entries = window.HydroShieldRegistry.entries;
  const ids = Object.keys(entries);
  const states = new Map();
  let generation = 0;
  let account;
  let checking = 0;
  let resumePending = false;
  let refreshTimer;
  const make = (tag, className, textContent = '') => Object.assign(document.createElement(tag), {className, textContent});

  function result(key, sample) {
    if (key === 'earthdata') return 'GPM IMERG · ' + sample.count + ' collections';
    if (key === 'samples') return 'Turbidity · ' + sample.count + ' results';
    return 'Blumenau forecast · ' + sample.value + ' m³/s · ' + sample.date;
  }

  function paint(key, state) {
    const {connected, pending, sample, error, reconnect} = state;
    for (const node of document.querySelectorAll('[data-connection="' + key + '"]')) {
      const primary = node.querySelector('.plugin-main');
      const secondary = node.querySelector('.plugin-remove');
      const status = node.querySelector('.plugin-state');
      const note = node.querySelector('.plugin-result');
      const focused = secondary === document.activeElement;
      primary.textContent = connected ? 'Test' : reconnect ? 'Reconnect' : 'Connect';
      secondary.hidden = !connected && !reconnect;
      primary.disabled = secondary.disabled = Boolean(pending);
      status.textContent = pending ? actions[pending] : connected ? (sample ? 'Test passed' : 'Connected')
        : error === 'unknown' ? '' : reconnect ? 'Idle' : 'Disconnected';
      status.classList.toggle('online', Boolean(connected && !pending));
      note.textContent = error ? messages[error] : sample ? result(key, sample) : '';
      note.classList.toggle('error', Boolean(error));
      note.hidden = !note.textContent;
      if (focused && secondary.hidden) primary.focus();
    }
  }

  function set(key, state) {
    if (state.seconds) state.expiresAt = Date.now() + state.seconds * 1000;
    states.set(key, state);
    paint(key, state);
  }

  function change(key, event, remove = false) {
    const before = states.get(key) || {};
    if (before.pending) return;
    if (!roles.can('use_mcp') || before.error === 'signedOut') {
      event.stopPropagation();
      document.getElementById('plugin-dialog').close();
      const login = document.getElementById('role-button');
      if (login.getAttribute('aria-expanded') !== 'true') login.click();
      window.scrollTo(0, 0);
      return;
    }
    void run(key, remove ? 'disconnect' : before.connected ? 'test' : 'connect');
  }

  async function run(key, action) {
    const before = states.get(key) || {};
    if (before.pending) return;
    const current = generation;
    set(key, {connected: before.connected, reconnect: before.reconnect, pending: action});
    try {
      const response = await fetch('/demo/plugins/' + key + '/' + action, {
        method: 'POST', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(26000),
      });
      const data = await response.json();
      if (generation !== current) return;
      if (response.status === 401 || response.status === 403) {
        set(key, {error: 'signedOut'});
        return;
      }
      if (response.status === 409 && data.reconnect === false) {
        set(key, {connected: false});
        return;
      }
      if (typeof data.connected !== 'boolean' || (!response.ok && !Object.hasOwn(messages, data.error))) {
        throw new Error('Plugin state unavailable');
      }
      const reconnect = action === 'disconnect' ? false : before.reconnect || (action === 'connect' && response.ok);
      set(key, {...data, reconnect, error: data.closed === false ? 'close' : data.error});
      schedule();
    } catch {
      if (generation !== current) return;
      set(key, {...before, error: 'unknown'});
      void refresh();
    }
  }

  function controls(key) {
    const node = make('div', 'plugin-controls');
    if (!local) return node;
    node.dataset.connection = key;
    const primary = make('button', 'button subtle plugin-main');
    const secondary = make('button', 'plugin-remove', 'Disconnect');
    primary.type = secondary.type = 'button';
    primary.addEventListener('click', (event) => { void change(key, event); });
    secondary.addEventListener('click', (event) => { void change(key, event, true); });
    const status = make('span', 'plugin-state');
    const note = make('span', 'plugin-result');
    status.setAttribute('role', 'status');
    note.setAttribute('role', 'status');
    node.append(primary, secondary, status, note);
    return node;
  }

  function sync() {
    for (const key of ids) paint(key, states.get(key) || {});
  }

  function schedule() {
    clearTimeout(refreshTimer);
    const expiries = [...states.values()].filter((s) => s.connected && s.expiresAt).map((s) => s.expiresAt);
    if (expiries.length) refreshTimer = setTimeout(() => { void refresh(); }, Math.max(0, Math.min(...expiries) - Date.now() + 1000));
  }

  // Only a visible return or sign-in can resume a saved choice. Timer checks never open connections.
  async function refresh(reopen = false) {
    if (!local || document.hidden || !roles.can('use_mcp') || (!reopen && location.hash !== '#plugins')) return;
    if (resumePending && !reopen) return;
    resumePending = reopen;
    const check = ++checking;
    const current = generation;
    const previous = new Map(states);
    try {
      const response = await fetch('/demo/plugins', {cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(5000)});
      if (current !== generation || check !== checking) return;
      // A sleeping tab can wake with an expired access cookie. Wait for roles.watch to finish renewal.
      if (response.status === 401 && reopen) return;
      if (!response.ok) throw new Error('Unavailable');
      const data = await response.json();
      if (current !== generation || check !== checking) return;
      resumePending = false;
      for (const key of ids) {
        if (states.get(key) !== previous.get(key) || states.get(key)?.pending) continue;
        if (typeof data[key]?.connected !== 'boolean') throw new Error('Missing plugin state');
        const state = data[key];
        set(key, state);
        if (reopen && !document.hidden && state.reconnect && !state.connected) void run(key, 'reconnect');
      }
      schedule();
    } catch {
      if (current === generation && check === checking) {
        resumePending = false;
        for (const key of ids) {
          if (states.get(key) === previous.get(key) && !states.get(key)?.pending) set(key, {reconnect: previous.get(key)?.reconnect, error: 'unknown'});
        }
      }
    }
  }

  function reset() {
    const next = roles.current();
    if (account === next) {
      void refresh(resumePending);
      return;
    }
    account = next;
    resumePending = false;
    generation++;
    clearTimeout(refreshTimer);
    states.clear();
    hint.textContent = !local ? 'Open the local dashboard to connect.'
      : roles.can('use_mcp') ? 'After 5 idle minutes, plugins reconnect when you return. Disconnect to stop. Case data stays local.'
        : 'Sign in to connect. Tests use public examples only.';
    sync();
    void refresh(true);
  }

  reset();
  roles.watch(reset);
  window.addEventListener('hashchange', () => { if (location.hash === '#plugins') void refresh(true); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(true); });
  window.addEventListener('pageshow', (event) => { if (event.persisted) void refresh(true); });
  return {controls, sync};
})();
