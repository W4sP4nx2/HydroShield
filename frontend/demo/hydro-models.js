'use strict';

// The model switcher and the context meter beside the chat box. The server checks each choice against its own list.
window.HydroShieldModels = (() => {
  const SAVED = 'hydroshield_model';
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const kept = (tag, textContent) => { // A model's name is the same in every language.
    const node = make(tag, {textContent});
    node.dataset.keep = '';
    return node;
  };
  const POPS = [['hydro-model', 'hydro-models'], ['hydro-context', 'hydro-context-info']];
  let list = [];
  let answered = false; // The first request for the list has ended.
  let provider = null; // The company that issued the active key.
  let usual = null; // The model that answers when nobody picks one.
  let wanted = saved(); // The person's choice. It waits here until a key for it is active.
  let tokens = null; // Used by the last answer. Zero when an earlier answer was reused.
  let restart = () => {};

  function saved() {
    try {
      return localStorage.getItem(SAVED) ?? '';
    } catch {
      return '';
    }
  }

  function remember() {
    try {
      localStorage.setItem(SAVED, wanted); // Only the model's name. Never a key.
    } catch {
      // Private windows may refuse. The choice then lasts until the page closes.
    }
  }

  const picked = () => list.find((item) => item.id === wanted && item.provider === provider);
  const active = () => picked() ?? list.find((item) => item.id === usual && item.provider === provider);
  const short = (count) => (count >= 1e6 ? `${+(count / 1e6).toFixed(2)}M` : `${Math.round(count / 1000)}K`);

  function askForKey(model) {
    byId('hydro-key-form').hidden = byId('hydro-key-note').hidden = false;
    byId('hydro-key-status').textContent = `${model.name} needs a key from ${model.provider}.`;
    byId('hydro-key').focus();
  }

  function choose(model) {
    wanted = model.id;
    remember();
    close();
    tokens = null;
    show();
    if (model.provider === provider) {
      byId('hydro-key-form').hidden = byId('hydro-key-note').hidden = true;
      byId('hydro-key-status').textContent = '';
      byId('hydro-input').focus();
    } else askForKey(model);
  }

  function showList() {
    const groups = [...new Set(list.map((item) => item.provider))].map((name) => {
      const heading = make('p', {className: 'hydro-pop-title'}, kept('span', name));
      if (name !== provider) heading.append(make('span', {textContent: 'Needs a key'}));
      return [heading, ...list.filter((item) => item.provider === name).map((item) => {
        const button = make('button', {type: 'button'}, kept('span', item.name), kept('small', short(item.context)));
        button.setAttribute('aria-pressed', String(item === active()));
        button.addEventListener('click', () => choose(item));
        return button;
      })];
    });
    byId('hydro-models').replaceChildren(...groups.flat());
    if (!list.length) byId('hydro-models').append(make('p', {textContent: answered ? 'The agent service is not available.' : 'Checking'}));
  }

  function showContext() {
    const model = active();
    const share = model && tokens ? tokens / model.context : 0;
    byId('hydro-context-ring').setAttribute('stroke-dasharray', `${share ? Math.max(3, share * 100) : 0} 100`);
    const lines = [make('p', {className: 'hydro-pop-title', textContent: 'Context window'})];
    if (share) {
      lines.push(make('p', {}, make('span', {textContent: 'Last answer'}), ' · ',
        kept('span', `${tokens.toLocaleString('en')} / ${short(model.context)} · ${share < 0.001 ? '<0.1' : (share * 100).toFixed(1)}%`)));
    } else lines.push(make('p', {textContent: tokens === 0 ? 'The last answer was reused, so it used no tokens.' : 'No AI model has answered in this chat yet.'}));
    lines.push(make('p', {className: 'muted', textContent: 'Hydro reads your last 6 messages again with each question. Older ones drop out.'}));
    const again = make('button', {type: 'button', textContent: 'New chat'});
    again.addEventListener('click', () => { close(); restart(); });
    byId('hydro-context-info').replaceChildren(...lines, again);
  }

  function show() {
    const model = active();
    const label = byId('hydro-model-name');
    if (model || (provider && usual)) label.dataset.keep = '';
    else delete label.dataset.keep;
    label.textContent = model?.name ?? (provider && usual ? usual.split('/').pop() : 'Choose a model');
    showList();
    showContext();
  }

  function close() {
    for (const [button, pop] of POPS) {
      byId(pop).hidden = true;
      byId(button).setAttribute('aria-expanded', 'false');
    }
  }

  async function keyChanged(name) {
    provider = name;
    usual = null;
    show();
    try {
      const {call} = window.HydroShieldAgentReview;
      const [status, state] = await Promise.all([list.length ? {models: list} : call('hydro/status'), name ? call('state') : {model: null}]);
      list = status.models ?? [];
      if (provider === name) usual = state.model;
    } catch {
      // The menu says that the service did not answer.
    }
    answered = true;
    show();
  }

  for (const [button, pop] of POPS) {
    byId(button).addEventListener('click', () => {
      const open = byId(pop).hidden;
      close();
      byId(pop).hidden = !open;
      byId(button).setAttribute('aria-expanded', String(open));
      if (open) byId(pop).querySelector('[aria-pressed="true"], button')?.focus();
    });
    byId(pop).addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation(); // Closes the menu, not the chat.
      close();
      byId(button).focus();
    });
  }
  document.addEventListener('click', (event) => {
    if (event.target.isConnected && !event.target.closest('.hydro-pop, .hydro-tools')) close();
  });
  if (window.HydroShieldSupport) byId('hydro-model').hidden = byId('hydro-context').hidden = true; // The local operator mode never calls an AI.
  show();

  return {
    keyChanged, close,
    current: () => picked()?.id ?? '',
    used(usage) {
      if (usage) tokens = usage.cached ? 0 : usage.tokens;
      showContext();
    },
    reset() { tokens = null; showContext(); },
    onRestart: (listener) => { restart = listener; },
  };
})();
