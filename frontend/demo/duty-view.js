'use strict';

// One view of a case for the person on duty: the reading, the rule and the human decision. The server works out every line from the record.
window.HydroShieldDuty = (() => {
  const QUALITY = {VALID: ['Valid', 'teal'], MISSING: ['Missing', 'amber'], FAILED_CHECK: ['Failed its check', 'amber'], RESEARCH_ONLY: ['Research only', 'neutral']};
  const ACTIONS = {
    ACKNOWLEDGE: {name: 'Acknowledge', done: 'Acknowledged', right: 'acknowledge'},
    FORWARD: {name: 'Forward', done: 'Forwarded', right: 'approve'},
    FLAG_GAP: {name: 'Flag a gap', done: 'Gap flagged', right: 'flag_gap'},
  };
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const time = (at) => (at.length > 10 ? `${at.slice(0, 10)} ${at.slice(11, 16)} UTC` : at);
  const part = (textContent, className = '') => make('span', {className, textContent});
  let shown = null;  // The conversation on the page, once its run has finished.

  function reading(row) {
    const value = row.value === null ? part('No value', 'duty-value') : part(`${row.value.toFixed(row.unit === 'm' || row.unit === 'mg/L' ? 2 : 1)} ${row.unit}`, 'duty-value');
    return make('li', {}, make('b', {textContent: row.id}), part(row.measure), row.place.startsWith('SYN-') ? make('code', {className: 'muted', textContent: row.place}) : part(row.place, 'muted'), part(time(row.at), 'muted'), value,
      part(QUALITY[row.quality][0], `pill ${QUALITY[row.quality][1]}`));
  }

  function passage({heading, text, cited_by: by}) {
    return make('details', {className: 'duty-passage'},
      make('summary', {}, part(by === 'RULE' ? 'Procedure behind the rule' : 'Procedure the AI cited'), ': ', part(heading)),
      make('p', {textContent: text ?? 'This passage has changed since the run.'}));
  }

  const may = ({action, open, roles}) => open && window.HydroShieldRoles.can(ACTIONS[action].right) && roles.includes(window.HydroShieldRoles.current());

  // Exactly three choices. A role sees a button only for what it may do now. The server checks the role again.
  function choice(item) {
    const {action, open, done_at: done} = item;
    const {name, done: finished, right} = ACTIONS[action];
    if (may(item)) {
      const button = make('button', {type: 'button', className: `button ${action === 'FLAG_GAP' ? 'subtle' : 'primary'}`, textContent: name});
      button.addEventListener('click', () => { void act(action); });
      return make('li', {}, button);
    }
    if (done) return make('li', {}, part(finished, 'pill teal'), part(time(done), 'muted'));
    const why = open ? `Only this role: ${window.HydroShieldRoles.who(right)}` : action === 'ACKNOWLEDGE' && shown.view.met === false ? 'The rule is not met' : 'Closed';
    return make('li', {className: 'muted'}, part(name), ': ', part(why));
  }

  function choices() {
    const all = shown?.view.choices ?? [];
    byId('duty-choices').replaceChildren(...all.map(choice));
    byId('duty-fields').hidden = !all.some(may);
    byId('duty-gap-label').hidden = !all.some((item) => item.action === 'FLAG_GAP' && may(item));
    byId('duty-gap').value = '';
  }

  function say(text, failed = false) {
    byId('duty-status').textContent = text;
    byId('duty-status').classList.toggle('byok-error', failed);
  }

  async function act(action) {
    const reviewer = byId('duty-alias').value.trim();
    if (!reviewer) {
      say('Enter an alias first.', true);
      byId('duty-alias').focus();
      return;
    }
    const gap = action === 'FLAG_GAP' ? byId('duty-gap').value : null;
    if (gap === '') {
      say('Choose what is missing first.', true);
      byId('duty-gap').focus();
      return;
    }
    const {call} = window.HydroShieldAgentReview;
    const {run_id: run, case_id: caseId} = shown;
    try {
      const receipt = action === 'FORWARD' ? await call('decision', 'POST', {review_id: run, decision: 'APPROVE', reviewer})
        : (await call('duty', 'POST', {review_id: run, action, ...(gap ? {gap} : {}), reviewer})).receipt;
      if (receipt) window.HydroShieldAgentActivity.decided(receipt);
      say(`${ACTIONS[action].done}: ${caseId}. This is a simulation, so nothing was sent.`);
      void window.HydroShieldRuns.load();
      window.HydroShieldCards.load();
    } catch (error) {
      say(error.message, true);
    }
    await window.HydroShieldTeam.refresh();  // A refused attempt shows up there too.
    byId('duty-person').focus();
  }

  // `found` is null while a run or a replay goes on, so no line claims more than the messages above it.
  function show(found) {
    if (found && shown?.run_id !== found.run_id) say('');
    shown = found;
    const view = found?.view;
    for (const name of ['reading', 'rule', 'person']) byId(`duty-${name}-line`).textContent = view?.[name] ?? '';
    byId('duty-readings').replaceChildren(...(view?.readings.map(reading) ?? []));
    byId('duty-passages').replaceChildren(...(view?.passages.map(passage) ?? []));
    byId('duty-source').hidden = !view?.passages.length;
    choices();
  }

  window.HydroShieldRoles.watch(() => { choices(); });
  return {show};
})();
