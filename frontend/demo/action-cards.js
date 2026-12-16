'use strict';

// Cards that need a person, shown under the bell and on the Agentic actions page.
window.HydroShieldCards = (() => {
  const REFRESH_MS = 60000;
  const KINDS = {HOLD_REVIEW: 'On hold', HANDOFF_WAITING: 'Referral waiting', CHALLENGER_CONCERN: 'Second check', ALERT: 'Alert'};
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  let known = null;
  let role = 'everyone';

  function close(returnFocus) {
    byId('bell-panel').hidden = true;
    byId('bell').setAttribute('aria-expanded', 'false');
    if (returnFocus) byId('bell').focus();
  }

  async function open(card) {
    close(false);
    window.navigate('agent-contract');
    history.replaceState(null, '', '#agent-contract');
    await window.HydroShieldAgentReview.load();
    if (card.case_id) window.HydroShieldAgentReview.choose(card.case_id);
    const target = document.querySelector(`#cards-list [data-card="${card.id}"]`) ?? byId('cards-title');
    target.focus();
    target.scrollIntoView({block: 'center'});
  }

  async function seen(card, list) {
    try {
      show(await window.HydroShieldAgentReview.call('cards/ack', 'POST', {card_id: card.id}));
      byId('bell-live').textContent = `${card.case_id ?? 'Alert'} marked as seen.${card.hold ? ' The case stays on hold.' : ''}`;
    } catch (error) {
      byId('bell-live').textContent = error.message;
      await load();
    }
    (list === 'bell' ? byId('bell-title') : byId('cards-title')).focus();
  }

  function item(card, list) {
    const actions = make('div', {className: 'button-row'});
    if (card.case_id) {
      const view = make('button', {type: 'button', className: 'button primary', textContent: 'Open case'});
      view.setAttribute('aria-label', `Open case ${card.case_id}`);
      view.addEventListener('click', () => {
        if (list === 'bell') void open(card);
        else {
          window.HydroShieldAgentReview.choose(card.case_id);
          byId('agent-case').focus();
        }
      });
      actions.append(view);
    }
    if (card.roles.includes(role)) {
      const mark = make('button', {type: 'button', className: 'button subtle', textContent: 'Mark as seen'});
      mark.setAttribute('aria-label', `Mark as seen: ${card.title}`);
      mark.addEventListener('click', () => { void seen(card, list); });
      actions.append(mark);
    }
    const node = make('li', {tabIndex: -1},
      make('span', {className: `pill ${card.hold ? 'amber' : 'neutral'}`, textContent: KINDS[card.kind]}),
      make('strong', {textContent: card.title}), make('p', {className: 'muted', textContent: card.detail}), actions);
    node.dataset.card = card.id;
    return node;
  }

  function show({cards, unread}) {
    const text = unread ? `${unread} ${unread === 1 ? 'item needs' : 'items need'} a person` : 'Nothing is waiting';
    byId('bell-count').textContent = unread > 99 ? '99+' : String(unread);
    byId('bell-count').hidden = !unread;
    byId('bell-label').textContent = `Notifications: ${text.toLowerCase()}`;
    byId('cards-count').textContent = `${unread} open`;
    byId('cards-status').textContent = unread ? '' : 'Nothing is waiting for this role.';
    const focused = document.activeElement?.closest?.('[data-card]');
    const place = focused && [focused.parentElement.id, focused.dataset.card];
    for (const list of ['bell', 'cards']) {
      byId(`${list}-list`).replaceChildren(...(cards.length ? cards.map((card) => item(card, list))
        : list === 'bell' ? [make('li', {textContent: 'Nothing is waiting for this role.'})] : []));
    }
    if (place) document.querySelector(`#${place[0]} [data-card="${place[1]}"]`)?.focus();  // A refresh keeps your place.
    const fresh = known && cards.some((card) => !known.has(card.id));
    if (fresh) byId('bell-live').textContent = text;
    known = new Set(cards.map((card) => card.id));
  }

  async function load() {
    if (!['http:', 'https:'].includes(location.protocol)) return;
    try {
      const [feed, intake] = await Promise.all([window.HydroShieldAgentReview.call('cards'),
        fetch('/demo/intake/state', {cache: 'no-store'}).then((reply) => (reply.ok ? reply.json() : {})).catch(() => ({}))]);
      // The intake rehearsal keeps its own record, so a case referred there is no longer waiting.
      const cards = feed.cards.filter((card) => card.kind !== 'HANDOFF_WAITING' || !intake.handoffs?.[card.case_id]);
      show({cards, unread: cards.length});
    } catch {
      byId('bell-count').hidden = true;
      byId('bell-label').textContent = 'Notifications are not available';
      byId('cards-count').textContent = 'Unavailable';
      byId('cards-status').textContent = 'The agent service is not available.';
      byId('cards-list').replaceChildren();
      byId('bell-list').replaceChildren(make('li', {textContent: 'The agent service is not available.'}));
    }
  }

  byId('bell').addEventListener('click', () => {
    if (!byId('bell-panel').hidden) {
      close(true);
      return;
    }
    byId('bell-panel').hidden = false;
    byId('bell').setAttribute('aria-expanded', 'true');
    byId('bell-title').focus();
    void load();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !byId('bell-panel').hidden) close(true);
  });
  document.addEventListener('click', (event) => {
    // composedPath still holds a button that its own click has just replaced.
    const path = event.composedPath();
    if (!path.includes(byId('bell-panel')) && !path.includes(byId('bell'))) close(false);
  });

  window.HydroShieldRoles.watch((current) => {
    role = current.id;
    known = null;  // Another role has other cards, so none of them is news.
    void load();
  });
  void load();
  setInterval(() => { if (!document.hidden && !document.activeElement?.closest('.cards-list')) void load(); }, REFRESH_MS);
  return {load: () => { void load(); }};
})();
