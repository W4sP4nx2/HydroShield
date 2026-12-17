'use strict';

// The bell: one item for each case, grouped by what the current role must do with it.
window.HydroShieldCards = (() => {
  const REFRESH_MS = 60000;
  const GROUPS = [['DECIDE', 'Decide now'], ['REVIEW', 'Review'], ['FYI', 'For information']];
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

  // One pop-up for each case, and only for the role that decides. The server marks the card. It never takes the focus.
  const POPPED = 'hydroshield_popups';
  function popped(id) {
    try {
      const before = JSON.parse(sessionStorage.getItem(POPPED) ?? '[]');
      if (before.includes(id)) return true;
      sessionStorage.setItem(POPPED, JSON.stringify([...before, id].slice(-50)));  // Card numbers only.
    } catch {
      // Private windows may refuse. The pop-up may then show again after a reload.
    }
    return false;
  }

  function popup(cards) {
    const place = byId('case-popup');
    const card = cards.find((item) => item.popup && !popped(item.id));
    if (!card) {
      if (!cards.some((item) => item.id === place.dataset.card)) place.replaceChildren();  // Decided, or another role.
      return;
    }
    place.dataset.card = card.id;
    const hide = () => { place.replaceChildren(); };
    place.replaceChildren(make('div', {className: 'case-popup'}, make('strong', {textContent: card.title}), make('p', {className: 'muted', textContent: card.detail}),
      make('div', {className: 'card-actions'}, button('button primary', 'Open case', `Open case ${card.case_id}`, () => { hide(); return open(card); }),
        button('button subtle', 'Close', 'Close this message', hide))));
  }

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
    if (card.review_id) {
      if (card.group === 'DECIDE') {  // Puts the case in the table where it can be decided.
        window.HydroShieldAgentActivity.record(await window.HydroShieldAgentReview.call(`runs/${card.review_id}/resume`, 'POST', {question: ''}));
      }
      await window.HydroShieldTeam.open(card.review_id);
      byId(card.group === 'DECIDE' ? 'duty-person' : 'team-title').focus();
    } else byId('agent-case').focus();
  }

  async function seen(...cards) {
    try {
      let feed;
      for (const card of cards) feed = await window.HydroShieldAgentReview.call('cards/ack', 'POST', {card_id: card.id});
      show(follow(feed));
      window.HydroShieldTeam.refresh();
      byId('bell-live').textContent = cards[0].group === 'FYI' ? 'Marked as read.'
        : `${cards[0].case_id ?? 'Alert'} marked as reviewed.${cards[0].hold ? ' The case stays on hold.' : ''}`;
    } catch (error) {
      byId('bell-live').textContent = error.message;
      await load();
    }
    byId('bell-title').focus();
  }

  function button(className, textContent, label, act) {
    const node = make('button', {type: 'button', className, textContent});
    if (label) node.setAttribute('aria-label', label);
    node.addEventListener('click', () => { void act(); });
    return node;
  }

  function item(card) {
    const actions = make('div', {className: 'card-actions'});
    if (card.hold) actions.append(make('span', {className: 'pill amber', textContent: 'On hold'}));
    if (card.updates > 1) actions.append(make('span', {className: 'pill neutral', textContent: `${card.updates} updates`}));
    if (card.case_id) actions.append(button(`button ${card.group === 'DECIDE' ? 'primary' : 'subtle'}`, 'Open case', `Open case ${card.case_id}`, () => open(card)));
    const handed = card.kind === 'HANDED_OFF';
    if (card.group === 'REVIEW') actions.append(button('button subtle', handed ? 'Mark as received' : 'Mark as reviewed', `${handed ? 'Mark as received' : 'Mark as reviewed'}: ${card.title}`, () => seen(card)));
    const node = make('li', {tabIndex: -1}, make('strong', {textContent: card.title}),
      make('p', {className: 'muted', textContent: card.detail}),
      ...(actions.childNodes.length ? [actions] : []));
    node.dataset.card = card.id;
    return node;
  }

  function section([group, name], cards) {
    const list = make('ul', {className: 'cards-list'}, ...cards.map(item));
    list.setAttribute('role', 'list');
    const title = [name, make('span', {className: 'pill neutral', textContent: String(cards.length)})];
    const node = group === 'FYI' ? make('details', {open: Boolean(document.querySelector('[data-group-name="FYI"][open]'))}, make('summary', {}, ...title))
      : make('section', {}, make('h3', {}, ...title));
    if (group === 'FYI' && role !== 'everyone') node.append(button('button subtle', 'Mark all as read', '', () => seen(...cards)));
    node.append(list);
    node.dataset.groupName = group;
    return node;
  }

  function show({cards, unread}) {
    const text = unread ? `${unread} ${unread === 1 ? 'task' : 'tasks'} for you` : 'No tasks for you';
    byId('bell-count').textContent = unread > 99 ? '99+' : String(unread);
    unseen = unread;
    count();
    byId('bell-label').textContent = `Notifications: ${text}`;
    const place = document.activeElement?.closest?.('[data-card]')?.dataset.card;
    const groups = GROUPS.map((group) => [group, cards.filter((card) => card.group === group[0])]).filter(([, found]) => found.length);
    const none = role === 'everyone' ? 'Sign in with a demo account to see your tasks.' : 'You have no open tasks.';
    byId('bell-list').replaceChildren(...(unread ? [] : [make('p', {className: 'muted', textContent: none})]), ...groups.map(([group, found]) => section(group, found)));
    if (place) document.querySelector(`[data-card="${place}"]`)?.focus();  // A refresh keeps your place.
    const work = cards.filter((card) => card.group !== 'FYI');
    const fresh = known && work.some((card) => !known.has(card.id));
    if (fresh && counted) byId('bell-live').textContent = byId('bell-label').textContent;
    known = new Set(work.map((card) => card.id));
    popup(cards);
  }

  // A hosted site runs several copies of the agent service, and a new copy may not know the last step yet.
  // The intake page's own record decides which of its referral cards still wait. A hold card always stays.
  function follow(feed) {
    const {acknowledgements = {}, handoffs = {}} = intake;
    const cards = feed.cards.filter((card) => card.kind !== 'HANDOFF_WAITING'
        || !(handoffs[card.case_id] || (acknowledgements[card.case_id] && role === 'operator')));
    return {cards, unread: cards.filter((card) => card.group !== 'FYI').length};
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
      byId('bell-list').replaceChildren(make('p', {textContent: 'The agent service is not available.'}));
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

  let watched = null;
  window.HydroShieldRoles.watch((current) => {
    if (watched === current.id) return;  // A renewed sign-in has the same tasks.
    watched = role = current.id;
    known = null;  // Another role has other cards, so none of them is news.
    void load();
  });
  window.addEventListener('hydroshield-account', (event) => {
    counted = event.detail.notifications;
    count();
  });
  setInterval(() => { if (!document.hidden && !document.activeElement?.closest('.cards-list')) void load(); }, REFRESH_MS);
  return {load: () => { void load(); }};
})();
