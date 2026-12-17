'use strict';

// The settings of the signed-in demo account: a display name, a language and the number on the bell. Nothing is kept in the page's storage.
(() => {
  const byId = (id) => document.getElementById(id);
  const online = ['http:', 'https:'].includes(location.protocol);
  const form = byId('account-form');  // Only the dashboard has the page. The intake page has just the menu.
  let role = null;  // The role whose settings are loaded.
  let asked = 0;

  async function call(method = 'GET', settings) {
    const response = await fetch('/demo/account', {method, cache: 'no-store',
      ...(settings ? {headers: {'Content-Type': 'application/json'}, body: JSON.stringify(settings)} : {})});
    const reply = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof reply.detail === 'string' ? reply.detail : 'Your settings could not be reached. Try again.');
    return reply;
  }

  function apply({display_name: name, notifications}) {
    window.HydroShieldRoles.called(name);
    window.dispatchEvent(new CustomEvent('hydroshield-account', {detail: {notifications}}));
  }

  function fill({account, tenant, settings}) {
    if (!form) return;
    byId('account-id').textContent = account;
    byId('account-tenant').textContent = tenant;
    byId('account-name').value = settings.display_name;
    byId('account-language').value = window.HydroShieldLang.current();
    byId('account-notifications').checked = settings.notifications;
  }

  // Runs after each sign-in. A renewed sign-in keeps what the person is typing.
  async function changed(current) {
    if (form) {
      form.hidden = current.id === 'everyone';
      byId('account-signed-out').hidden = !form.hidden;
      byId('account-role').textContent = current.name;
    }
    if (role === current.id) return;
    const first = role === null;
    role = current.id;
    const turn = ++asked;
    apply({display_name: '', notifications: true});
    if (form) byId('account-status').textContent = '';
    if (role === 'everyone') return;
    try {
      const found = await call();
      if (turn !== asked) return;  // Another account was opened in the meantime.
      apply(found.settings);
      if (found.saved && !first) window.HydroShieldLang.set(found.settings.language);  // A reload keeps the language at the top.
      fill(found);
    } catch (error) {
      if (form && turn === asked) byId('account-status').textContent = error.message;
    }
  }

  async function send(method, settings, done) {
    const turn = asked;
    try {
      const found = await call(method, settings);
      if (turn !== asked) return;
      apply(found.settings);
      if (settings) window.HydroShieldLang.set(settings.language);
      else fill(found);
      byId('account-status').textContent = done;
    } catch (error) {
      byId('account-status').textContent = error.message;
    }
  }

  form?.addEventListener('submit', (event) => {
    event.preventDefault();
    void send('PUT', {display_name: byId('account-name').value, language: byId('account-language').value,
      notifications: byId('account-notifications').checked}, 'Settings saved.');
  });
  byId('account-reset')?.addEventListener('click', () => { void send('DELETE', null, 'Settings reset.'); });
  if (form) window.HydroShieldLang.watch((name) => { byId('account-language').value = name; });
  if (online) window.HydroShieldRoles.watch((current) => { void changed(current); });
})();
