'use strict';

(() => {
  const catalog = window.HydroShieldPluginCatalog;
  const connections = window.HydroShieldConnections;
  const lang = window.HydroShieldLang;
  const byId = (id) => document.getElementById('plugin-' + id);
  const query = byId('query');
  const sort = byId('sort');
  const dialog = byId('dialog');
  const detail = byId('detail');
  let topic = 'all';
  let pending;

  function make(tag, className, ...children) {
    const node = document.createElement(tag);
    node.className = className;
    node.append(...children);
    return node;
  }

  function icon(item) {
    const paths = {
      flood: 'M2 9q2.5-3 5 0t5 0 5 0 5 0M2 14q2.5-3 5 0t5 0 5 0 5 0M2 19q2.5-3 5 0t5 0 5 0 5 0',
      water: 'M12 2C9 6 5 10 5 14a7 7 0 0 0 14 0c0-4-4-8-7-12ZM9 14q0 2 2 3',
      satellite: 'M8 10l5-5 6 6-5 5zM9 9 4 4 2 6l5 5m8 4 5 5 2-2-5-5M4 14a6 6 0 0 0 6 6M3 18l3 3M16 8l4-4',
      earthdata: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM2 12h20M12 2a16 16 0 0 0 0 20 16 16 0 0 0 0-20Z',
      discharge: 'M3 6h9a2 2 0 1 0-2-2M3 11h16a2 2 0 1 0-2-2M3 16h11a2 2 0 1 1-2 2M3 21h4',
      samples: 'M9 3h6M10 3v6l-6 10q-1 2 1 2h14q2 0 1-2L14 9V3M8 14h8',
    };
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', paths[item.key || item.topic]);
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.append(path);
    return make('span', 'plugin-icon plugin-' + item.topic, svg);
  }

  function open(title, ...content) {
    byId('title').textContent = title;
    byId('feedback').textContent = '';
    detail.replaceChildren(...content);
    dialog.showModal();
    dialog.scrollTop = 0;
  }

  function button(label, fn, style = 'subtle') {
    const node = make('button', 'button ' + style, label);
    node.type = 'button';
    node.addEventListener('click', fn);
    return node;
  }

  function copy(label, text) {
    return button(label, async () => {
      const feedback = byId('feedback');
      try {
        await navigator.clipboard.writeText(text);
        feedback.textContent = 'Copied to clipboard';
      } catch {
        feedback.textContent = 'Select the text above to copy it manually.';
      }
    }, 'primary');
  }

  function setup() {
    open('Set up HydroShield MCP',
      make('p', '', 'Keep the local demo running. Add this entry to your desktop MCP client, then restart the client and try list_cases.'),
      make('pre', 'plugin-code', catalog.config),
      make('p', 'muted', 'This uses the analyst demo account and the Desktop/HydroShield folder. The client can start a review. Only a person can decide.'),
      make('div', 'button-row', copy('Copy configuration', catalog.config)));
  }

  function source(label, href) {
    const a = make('a', '', label);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }

  function remote(item) {
    // HydroShield's own server has no registry listing or star count.
    const info = make('p', 'muted', [item.kind, 'v' + item.version, item.published, ...(item.own ? [] : ['★ ' + item.stars])].join(' · '));
    const probes = {
      earthdata: 'Test searches NASA for GPM IMERG rainfall collections.',
      discharge: 'Test requests a one-day river discharge forecast at Blumenau, Brazil.',
      samples: 'Test counts turbidity results in Maryland, USA, in January 2025.',
    };
    // Where the data comes from and its terms, as each provider states them.
    const terms = {
      earthdata: 'Source: NASA Earthdata catalogue search. Public, no sign-in. Credit NASA when you use its data.',
      discharge: 'HydroShield MCP server, data from Open-Meteo (CC BY 4.0, free API non-commercial).',
      samples: 'HydroShield MCP server, data from the US Water Quality Portal (USGS, EPA, NWQMC). US sites only.',
    };
    open(item.name, info, make('p', '', item.description),
      make('p', 'muted', probes[item.key]), make('p', 'muted', terms[item.key]),
      make('p', 'muted', 'External context only. A plugin result never decides a case, sets or clears a hold, or feeds a decision.'),
      connections.controls(item.key),
      make('pre', 'plugin-code', item.endpoint),
      make('div', 'button-row', copy('Copy MCP URL', item.endpoint), ...(item.own ? [] : [
        source('Registry listing ↗', 'https://registry.modelcontextprotocol.io/?q=' + encodeURIComponent(item.id)),
        source('Source code ↗', 'https://github.com/' + item.repo)])));
    connections.sync();
  }

  function teardown() {
    pending?.abort();
    pending = null;
  }

  function api(item) {
    const live = ['http:', 'https:'].includes(location.protocol);
    const url = live ? location.origin + item.path : item.path;
    const output = make('div', 'plugin-preview');
    output.setAttribute('role', 'status');
    const retry = button('Retry', () => { void load(); });
    const view = button(item.action, () => dialog.close());
    view.dataset.nav = item.view;
    const actions = make('div', 'button-row', view);
    if (live) actions.prepend(copy('Copy API URL', url), retry);
    open(item.name, make('p', 'muted', item.kind),
      make('pre', 'plugin-code', 'GET ', make('code', '', url)), output, actions);

    async function load() {
      teardown();
      const controller = new AbortController();
      pending = controller;
      const timer = setTimeout(() => controller.abort(), 8000);
      retry.hidden = true;
      output.textContent = 'Loading preview…';
      try {
        const response = await fetch(item.path, {signal: controller.signal, cache: 'no-store', redirect: 'error'});
        const rows = response.ok && catalog.preview(item.topic, await response.json());
        if (!rows) throw new Error('No preview');
        if (pending !== controller) return;
        const list = make('dl', '');
        for (const [key, value] of rows) list.append(make('div', '', make('dt', '', key), make('dd', '', value)));
        output.replaceChildren(list);
      } catch {
        if (pending !== controller) return;
        output.textContent = 'Preview unavailable. Check the local service and retry.';
        retry.hidden = false;
      } finally {
        clearTimeout(timer);
        if (pending === controller) pending = null;
      }
    }
    if (live) void load();
    else output.textContent = 'Open the local dashboard to preview this API.';
  }

  function card(item) {
    const action = make('span', 'plugin-action', item.path ? 'Preview API' : 'View plugin');
    const caption = make('span', 'plugin-caption', make('strong', '', item.name), make('span', 'muted', item.kind));
    const node = make('button', 'plugin-card', icon(item), caption, make('span', 'plugin-description', item.description), action);
    node.type = 'button';
    node.setAttribute('aria-haspopup', 'dialog');
    node.addEventListener('click', () => item.path ? api(item) : remote(item));
    if (!item.path && ['localhost', '127.0.0.1'].includes(location.hostname)) {
      action.remove();
      node.id = 'plugin-info-' + item.key;
      const wrapper = make('article', 'plugin-remote', node, connections.controls(item.key));
      wrapper.setAttribute('aria-label', item.name);
      return wrapper;
    }
    return node;
  }

  function render() {
    const {apis, directory} = catalog.filter(topic, query.value, sort.value, lang.t);
    const count = apis.length + directory.length;
    byId('count').textContent = 'Plugins · ' + count;
    byId('apis').replaceChildren(...apis.map(card));
    byId('list').replaceChildren(...directory.map(card));
    connections.sync();
    byId('local').hidden = !apis.length;
    byId('directory').hidden = !directory.length;
    byId('empty').hidden = count > 0;
    byId('order').textContent = sort.value === 'recent' ? 'By release date' : 'By GitHub stars';
    for (const button of byId('topics').children) button.setAttribute('aria-pressed', String(button.dataset.topic === topic));
  }

  byId('date').dateTime = byId('date').textContent = catalog.checked;
  byId('topics').addEventListener('click', (event) => {
    if (!event.target.dataset.topic) return;
    topic = event.target.dataset.topic;
    render();
  });
  query.addEventListener('input', render);
  sort.addEventListener('change', render);
  byId('clear').addEventListener('click', () => {
    topic = 'all';
    query.value = '';
    render();
    query.focus();
  });
  byId('setup').addEventListener('click', setup);
  byId('close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { if (!dialog.open) teardown(); });
  window.addEventListener('hashchange', () => { if (dialog.open) dialog.close(); });
  lang.watch(render);
  render();
})();
