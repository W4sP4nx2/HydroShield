'use strict';

// Five original role icons, the demo sign-in and the permission table. The server reads the role from a signed token
// in a cookie that no script can read, and checks every action again.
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
  const LINKS = [['/#indicators', 'Dashboard'], ['/#profile', 'Profile'], ['/#account', 'Account settings']];
  const listeners = [];
  const sent = new Map();
  const RENEW_EARLY = 120;  // Seconds before the access token ends.
  let table = null;
  let person = '';  // The display name from the Account page.
  let timer = null;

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
      make('span', {id: 'role-icon', className: 'role-slot'}), make('span', {id: 'role-name', textContent: 'Sign in'}));
    button.setAttribute('aria-haspopup', 'true');
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-controls', 'role-panel');
    const panel = make('section', {id: 'role-panel', className: 'bell-panel', hidden: true},
      make('h2', {id: 'role-title', textContent: 'Demo sign-in'}), make('p', {id: 'role-state', className: 'muted'}),
      make('nav', {id: 'account-links', className: 'account-links', hidden: true}, ...LINKS.map(([href, textContent]) => make('a', {href, textContent}))),
      make('button', {type: 'button', id: 'role-switch', className: 'button subtle', textContent: 'Switch demo account', hidden: true}),
      make('div', {id: 'role-options'}),
      make('button', {type: 'button', id: 'role-sign-out', className: 'button subtle', textContent: 'Sign out', hidden: true}),
      make('p', {id: 'role-note', className: 'muted'}));
    panel.setAttribute('aria-labelledby', 'role-title');
    panel.querySelector('nav').setAttribute('aria-label', 'Your account');
    panel.querySelector('#role-switch').setAttribute('aria-controls', 'role-options');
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

  // Initials for a person, the plain figure for a visitor.
  function head() {
    const {id, name} = card();
    const signedIn = id !== 'everyone';
    const shown = person || name;
    const initials = window.HydroShieldLang.t(shown).split(/\s+/).filter(Boolean).slice(0, 2).map((word) => [...word][0].toLocaleUpperCase()).join('');
    const avatar = signedIn ? make('span', {className: 'avatar', textContent: initials}) : icon(id, 'solid', 18);
    if (signedIn) {
      avatar.setAttribute('aria-hidden', 'true');
      avatar.dataset.keep = '';
    }
    byId('role-icon').replaceChildren(avatar);
    byId('role-name').textContent = signedIn ? `Welcome, ${shown}` : 'Sign in';
    byId('role-title').textContent = signedIn ? `Signed in as ${shown}` : 'Demo sign-in';
  }

  // The four demo accounts: in view to sign in, behind a button to switch.
  function offer(open) {
    byId('role-options').hidden = !open;
    byId('role-note').hidden = !open;
    byId('role-switch').setAttribute('aria-expanded', String(open));
  }

  function show(found) {
    table = found;
    const current = card();
    const signedIn = current.id !== 'everyone';
    if (!signedIn) person = '';
    head();
    offer(!signedIn);
    byId('role-switch').hidden = !signedIn;
    byId('account-links').hidden = !signedIn;
    byId('role-state').textContent = !table.sign_in ? 'Sign-in is off on this site. You can still look around.'
      : signedIn ? `Demo account: ${current.name}` : 'You are signed out and can only look around. Choose a demo account to do more.';
    byId('role-sign-out').hidden = !signedIn;
    byId('role-note').textContent = table.notice;
    byId('role-options').replaceChildren(...table.roles.filter((role) => role.id !== 'everyone').map((role) => {
      const choice = make('button', {type: 'button', className: 'role-option', disabled: !table.sign_in}, icon(role.id, 'duotone', 28),
        make('span', {}, make('b', {textContent: role.name}), make('small', {className: 'muted', textContent: role.does})));
      if (role.id === current.id) choice.setAttribute('aria-current', 'true');
      choice.dataset.account = `demo-${role.id}`;
      choice.addEventListener('click', () => { void signIn(role.id); });
      return choice;
    }));
    clearTimeout(timer);
    if (table.ends_at) timer = setTimeout(() => { void renew(); }, Math.max(5, table.ends_at - Date.now() / 1000 - RENEW_EARLY) * 1000);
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
      byId('sessions-end').hidden = !table.ends_others;
    }
    for (const listener of listeners) listener(current);
  }

  async function request(address, options) {
    const response = await fetch(address, {cache: 'no-store', ...options});
    const reply = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof reply.detail === 'string' ? reply.detail : 'Sign-in did not work. Try again.');
    return reply;
  }

  async function change(address, options, done) {
    try {
      show(await request(address, options));
      byId('role-live').textContent = done();
      close(true);
    } catch (error) {
      byId('role-state').textContent = error.message;
      byId('role-live').textContent = error.message;
    }
  }

  const signIn = (role) => change('/demo/session', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({account: `demo-${role}`})},
    () => `You are signed in with a demo account: ${card().name}.`);
  const signOut = () => change('/demo/session', {method: 'DELETE'}, () => 'You are signed out.');
  const endAll = () => change('/demo/session/end-all', {method: 'POST'}, () => 'Everyone is signed out. Access that is already open ends within ten minutes.');

  // Get the next ten minutes. The server may refuse, for example after everyone was signed out.
  async function renew() {
    try {
      show(await request('/demo/session/renew', {method: 'POST'}));
    } catch (error) {
      show(await request('/demo/roles'));
      if (card().id === 'everyone') {
        byId('role-state').textContent = error.message;
        byId('role-live').textContent = error.message;
      }
    }
  }

  // Tell the alerts where each intake case stands. If this fails, or the role may not, the alert stays as it is.
  async function syncIntake({cases = [], acknowledgements = {}, handoffs = {}}) {
    if (document.querySelector('meta[name="hs-cluster"]')) return;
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
    if (table) offer(card().id === 'everyone');
    ([...byId('role-panel').querySelectorAll('a, button:enabled')].find((item) => item.checkVisibility()) ?? byId('role-button')).focus();
  });
  byId('role-switch').addEventListener('click', () => offer(byId('role-options').hidden));
  byId('account-links').addEventListener('click', (event) => { if (event.target.closest('a')) close(false); });
  byId('role-sign-out').addEventListener('click', () => { void signOut(); });
  byId('sessions-end')?.addEventListener('click', () => { void endAll(); });
  document.addEventListener('visibilitychange', () => {  // A sleeping tab may have missed its renewal.
    if (!document.hidden && table?.ends_at && table.ends_at - Date.now() / 1000 < RENEW_EARLY) void renew();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !byId('role-panel').hidden) close(true);
  });
  document.addEventListener('click', (event) => {
    const route = event.composedPath();
    if (!route.includes(byId('role-panel')) && !route.includes(byId('role-button'))) close(false);
  });
  if (['http:', 'https:'].includes(location.protocol)) {
    request('/demo/roles').then((found) => {
      show(found);
      if (found.sign_in && found.current === 'everyone') return renew();  // The session may outlive the ten-minute token.
      return undefined;
    }).catch((error) => { byId('role-live').textContent = error.message; });
  } else {
    byId('role-button').hidden = true;
  }
  window.HydroShieldLang.watch(() => { if (table) head(); });

  function called(name) {
    person = name;
    if (table) head();
  }

  return {icon, can, who, current: () => card()?.id ?? 'everyone', watch, syncIntake, called};
})();
