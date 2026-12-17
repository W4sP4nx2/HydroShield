'use strict';

// Cards that need a person, shown under the bell.
window.HydroShieldCards = (() => {
  const REFRESH_MS = 60000;
  const KINDS = {HOLD_REVIEW: 'On hold', HANDOFF_WAITING: 'Referral waiting', CHALLENGER_CONCERN: 'Second check', HANDOVER_CHECK: 'Handover check', ALERT: 'Alert'};
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  let known = null;
  let role = 'everyone';
  let intake = {};
  let unseen = 0;
  let counted = true;  // A person can turn the number off. The list always stays complete.

  const count = () => { byId('bell-count').hidden = !unseen || !counted; };

  function close(returnFocus) {
    byId('bell-panel').hidden = true;
    byId('bell').setAttribute('aria-expanded', 'false');
    if (returnFocus) byId('bell').focus();
  }

  async function open(card) {
    close(false);
    if (card.kind === 'HANDOFF_WAITING') {  // Acknowledging and referring happen on the intake page only.
      location.assign(`/intake-rehearsal#intake-case-${card.case_id}`);
      return;
    }
    window.navigate('agent-contract');
    history.replaceState(null, '', '#agent-contract');
    await window.HydroShieldAgentReview.load();
    window.HydroShieldAgentReview.choose(card.case_id);
    byId('agent-case').focus();
  }

  async function seen(card) {
    try {
      show(follow(await window.HydroShieldAgentReview.call('cards/ack', 'POST', {card_id: card.id})));
      byId('bell-live').textContent = `${card.case_id ?? 'Alert'} marked as seen.${card.hold ? ' The case stays on hold.' : ''}`;
    } catch (error) {
      byId('bell-live').textContent = error.message;
      await load();
    }
    byId('bell-title').focus();
  }

  function item(card) {
    const actions = make('div', {className: 'button-row'});
    if (card.case_id) {
      const view = make('button', {type: 'button', className: 'button primary', textContent: 'Open case'});
      view.setAttribute('aria-label', `Open case ${card.case_id}`);
      view.addEventListener('click', () => { void open(card); });
      actions.append(view);
    }
    if (card.roles.includes(role)) {
      const mark = make('button', {type: 'button', className: 'button subtle', textContent: 'Mark as seen'});
      mark.setAttribute('aria-label', `Mark as seen: ${card.title}`);
      mark.addEventListener('click', () => { void seen(card); });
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
    unseen = unread;
    count();
    byId('bell-label').textContent = `Notifications: ${text.toLowerCase()}`;
    const place = document.activeElement?.closest?.('[data-card]')?.dataset.card;
    byId('bell-list').replaceChildren(...(cards.length ? cards.map(item) : [make('li', {textContent: 'Nothing is waiting for this role.'})]));
    if (place) document.querySelector(`[data-card="${place}"]`)?.focus();  // A refresh keeps your place.
    const fresh = known && cards.some((card) => !known.has(card.id));
    if (fresh && counted) byId('bell-live').textContent = byId('bell-label').textContent;
    known = new Set(cards.map((card) => card.id));
  }

  // A hosted site runs several copies of the agent service, and a new copy may not know the last step yet.
  // The intake page's own record decides which of its referral cards still wait. A hold card always stays.
  function follow(feed) {
    const {acknowledgements = {}, handoffs = {}} = intake;
    const cards = feed.cards.filter((card) => card.kind !== 'HANDOFF_WAITING'
        || !(handoffs[card.case_id] || (acknowledgements[card.case_id] && role === 'operator')))
      .map((card) => (card.kind === 'HANDOFF_WAITING' && acknowledgements[card.case_id]
        ? {...card, title: `${card.case_id} was acknowledged. Approve the referral?`} : card));
    return {cards, unread: cards.length};
  }

  let queue = Promise.resolve();
  const load = () => (queue = queue.then(refresh));  // One at a time, so that a first visit gets one session.

  async function refresh() {
    if (!['http:', 'https:'].includes(location.protocol)) return;
    try {
      intake = await fetch('/demo/intake/state', {cache: 'no-store'}).then((reply) => reply.json()).catch(() => ({}));
      await window.HydroShieldRoles.syncIntake(intake);
      show(follow(await window.HydroShieldAgentReview.call('cards')));
    } catch {
      byId('bell-count').hidden = true;
      byId('bell-label').textContent = 'Notifications are not available';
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
  window.addEventListener('hydroshield-account', (event) => {
    counted = event.detail.notifications;
    count();
  });
  void load();
  setInterval(() => { if (!document.hidden && !document.activeElement?.closest('.cards-list')) void load(); }, REFRESH_MS);
  return {load: () => { void load(); }};
})();
