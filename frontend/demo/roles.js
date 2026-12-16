'use strict';

// Five original role icons, the role switcher and the permission table. The server checks every action again.
window.HydroShieldRoles = (() => {
  // Each person is the same figure on a 24 by 24 grid, with one mark at the lower right. Everyone is the plain figure.
  const HEAD = 'M10 10.5a3.75 3.75 0 1 0 0-7.5a3.75 3.75 0 0 0 0 7.5Z';
  const BODY = 'M3 20.5v-1A6 6 0 0 1 9 13.5h2.2';
  const BODY_SOLID = 'M3 21v-1.5a6 6 0 0 1 6-6h2.6A7 7 0 0 0 11 21Z';
  const MARKS = {
    everyone: ['M4.5 20.5V20A6.5 6.5 0 0 1 11 13.5h2A6.5 6.5 0 0 1 19.5 20v.5', 'M4 21v-1a7 7 0 0 1 7-7h2a7 7 0 0 1 7 7v1Z'],
    energy: ['M18 12l-4 5.5h3l-1 4l5-6h-3Z', 'M18.5 11l-5.5 7.5h3.3l-1.3 5l7-8.5h-4Z'],
    operator: ['M14 18.5v-1a3.75 3.75 0 0 1 7.5 0v1M14 18h1.3v2.8H14ZM20.2 18h1.3v2.8h-1.3Z', 'M13 18.5v-1a4.75 4.75 0 0 1 9.5 0v4H19v-4h1.5a2.75 2.75 0 0 0-5.5 0h1.5v4H13Z'],
    analyst: ['M17.75 12.5c2 2.5 3.5 4 3.5 5.75a3.5 3.5 0 0 1-7 0c0-1.75 1.5-3.25 3.5-5.75ZM15.8 18.6c1.3-1 2.6 1 3.9 0', 'M17.75 11.5c2.5 3 4.25 4.75 4.25 6.75a4.25 4.25 0 0 1-8.5 0c0-2 1.75-3.75 4.25-6.75Z'],
    supervisor: ['M17.75 12.5l3.75 1.5v3c0 2.4-1.7 3.9-3.75 4.7c-2.05-.8-3.75-2.3-3.75-4.7v-3ZM16 17l1.3 1.3l2.3-2.6', 'M17.75 11.5l4.75 1.9V17c0 3-2.1 4.9-4.75 5.8C15.1 21.9 13 20 13 17v-3.6Z'],
  };
  const CUTS = {analyst: 'M15.6 18.6c1.4-1.2 2.9 1.2 4.3 0', supervisor: 'M15.6 17l1.5 1.5l2.7-3'};  // Drawn over the solid mark.
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const listeners = [];
  const sent = new Map();
  let table = null;

  function path(d, attributes) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    for (const [name, value] of Object.entries({d, ...attributes})) node.setAttribute(name, value);
    return node;
  }

  // style: line, duotone or solid. Pass a name only when no text beside the icon says it.
  function icon(role, style = 'line', size = 20, name = '') {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const [mark, markSolid] = MARKS[role] ?? MARKS.everyone;
    const stroke = {fill: 'none', stroke: 'currentColor', 'stroke-width': 1.75, 'stroke-linecap': 'round', 'stroke-linejoin': 'round'};
    const fill = {fill: 'currentColor'};
    for (const [key, value] of Object.entries({viewBox: '0 0 24 24', width: size, height: size, class: `role-icon ${style}`, focusable: 'false',
      ...(name ? {role: 'img', 'aria-label': name} : {'aria-hidden': 'true'})})) svg.setAttribute(key, value);
    if (role === 'everyone') {
      const head = path(HEAD, style === 'solid' ? fill : stroke);
      head.setAttribute('transform', 'translate(2 0)');
      const tint = head.cloneNode();
      tint.setAttribute('fill', 'currentColor');
      tint.setAttribute('opacity', '0.3');
      if (style === 'duotone') svg.append(tint, path(markSolid, {...fill, opacity: 0.3}));
      svg.append(head, style === 'solid' ? path(markSolid, fill) : path(mark, stroke));
    } else if (style === 'solid') {
      svg.append(path(HEAD, fill), path(BODY_SOLID, fill), path(markSolid, fill));
      if (CUTS[role]) svg.append(path(CUTS[role], {...stroke, stroke: 'var(--icon-cut, var(--page))'}));
    } else {
      if (style === 'duotone') svg.append(path(HEAD, {...fill, opacity: 0.3}), path(BODY_SOLID, {...fill, opacity: 0.3}), path(mark, {...fill, opacity: 0.3}));
      svg.append(path(HEAD, stroke), path(BODY, stroke), path(mark, stroke));
    }
    return svg;
  }

  // The same switcher is used on the dashboard and on the intake page.
  function build() {
    const button = make('button', {type: 'button', id: 'role-button', className: 'role-button'},
      make('span', {id: 'role-icon', className: 'role-slot'}), make('span', {className: 'sr-only', textContent: 'Your role: '}), make('span', {id: 'role-name', textContent: 'Role'}));
    button.setAttribute('aria-haspopup', 'true');
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-controls', 'role-panel');
    const panel = make('section', {id: 'role-panel', className: 'bell-panel', hidden: true},
      make('fieldset', {className: 'role-choices'}, make('legend', {textContent: 'Your role in this demo'}), make('div', {id: 'role-options'})),
      make('p', {id: 'role-note', className: 'muted'}));
    panel.setAttribute('aria-label', 'Choose your role');
    const live = make('span', {id: 'role-live', className: 'sr-only'});
    live.setAttribute('role', 'status');
    byId('role-switcher').append(button, panel, live);
  }

  const card = (id = table?.current) => table?.roles.find((role) => role.id === id);
  const can = (permission) => Boolean(card()?.may.includes(permission));
  const who = (permission) => table?.roles.filter((role) => role.may.includes(permission)).map((role) => role.name).join(' or ') || 'no role';

  function close(returnFocus) {
    byId('role-panel').hidden = true;
    byId('role-button').setAttribute('aria-expanded', 'false');
    if (returnFocus) byId('role-button').focus();
  }

  function show(found) {
    table = found;
    const current = card();
    byId('role-icon').replaceChildren(icon(current.id, 'solid', 18));
    byId('role-name').textContent = current.name;
    byId('role-note').textContent = table.notice;
    byId('role-options').replaceChildren(...table.roles.map((role) => {
      const input = make('input', {type: 'radio', name: 'role', value: role.id, checked: role.id === current.id});
      input.addEventListener('change', () => { void choose(role.id); });
      return make('label', {className: 'role-option'}, input, icon(role.id, 'duotone', 28),
        make('span', {}, make('b', {textContent: role.name}), make('small', {className: 'muted', textContent: role.does})));
    }));
    const body = byId('role-matrix');
    if (body) {
      byId('role-matrix-head').replaceChildren(make('th', {scope: 'col', textContent: 'Action'}), ...table.roles.map((role) => {
        const head = make('th', {scope: 'col'}, make('span', {className: 'role-head'}, icon(role.id, 'line', 16), role.name));
        if (role.id === current.id) head.setAttribute('aria-current', 'true');
        return head;
      }));
      body.replaceChildren(...table.permissions.map(({id, name}) => make('tr', {}, make('th', {scope: 'row', textContent: name}),
        ...table.roles.map((role) => make('td', {className: role.may.includes(id) ? 'role-yes' : 'muted', textContent: role.may.includes(id) ? 'Yes' : 'No'})))));
      byId('role-tenant').textContent = table.tenant;
    }
    for (const listener of listeners) listener(current);
  }

  async function request(address, options) {
    const response = await fetch(address, {cache: 'no-store', ...options});
    const reply = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof reply.detail === 'string' ? reply.detail : 'The role could not be changed. Try again.');
    return reply;
  }

  async function choose(role) {
    try {
      show(await request('/demo/role', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({role})}));
      byId('role-live').textContent = `Your role is now ${card().name}. ${card().does}`;
      byId('role-options').querySelector('input:checked').focus();
    } catch (error) {
      byId('role-live').textContent = error.message;
      if (table) show(table);
    }
  }

  // Tell the alerts where each intake case stands. If this fails, or the role may not, the alert stays as it is.
  async function syncIntake({cases = [], acknowledgements = {}, handoffs = {}}) {
    for (const {case_id: id} of cases) {
      const step = handoffs[id] ? 'REFERRED' : acknowledgements[id] ? 'ACKNOWLEDGED' : 'OPEN';
      if (sent.get(id) === step || !(step === 'REFERRED' ? can('refer') : can('acknowledge') || (step === 'OPEN' && can('refer')))) continue;
      const reply = await fetch('/agents/api/intake', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({case_id: id, step})}).catch(() => null);
      if (reply?.ok) sent.set(id, step);
    }
  }

  // Call the listener now, if the role is known, and after each change.
  function watch(listener) {
    listeners.push(listener);
    if (table) listener(card());
  }

  build();
  byId('role-button').addEventListener('click', () => {
    if (!byId('role-panel').hidden) {
      close(true);
      return;
    }
    byId('role-panel').hidden = false;
    byId('role-button').setAttribute('aria-expanded', 'true');
    (byId('role-options').querySelector('input:checked') ?? byId('role-button')).focus();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !byId('role-panel').hidden) close(true);
  });
  document.addEventListener('click', (event) => {
    const route = event.composedPath();
    if (!route.includes(byId('role-panel')) && !route.includes(byId('role-button'))) close(false);
  });
  if (['http:', 'https:'].includes(location.protocol)) {
    request('/demo/roles').then(show).catch((error) => { byId('role-live').textContent = error.message; });
  } else {
    byId('role-button').hidden = true;
  }
  return {icon, can, who, watch, syncIntake};
})();
