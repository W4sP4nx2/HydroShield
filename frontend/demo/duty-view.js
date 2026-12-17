'use strict';

// One view of a case for the person on duty: the reading, the rule and the human decision. Each place that shows a case mounts it once.
window.HydroShieldDuty = (() => {
  const QUALITY = {VALID: ['Valid', 'teal'], MISSING: ['Missing', 'amber'], FAILED_CHECK: ['Failed its check', 'amber'], RESEARCH_ONLY: ['Research only', 'neutral']};
  const DIGITS = {m: 2, 'mg/L': 2, denied: 0};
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
  function reading(row) {
    const value = row.value === null ? part('No value', 'duty-value') : part(`${row.value.toFixed(DIGITS[row.unit] ?? 1)} ${row.unit}`, 'duty-value');
    return make('li', {}, make('b', {textContent: row.id}), part(row.measure), row.place.startsWith('SYN-') ? make('code', {className: 'muted', textContent: row.place}) : part(row.place, 'muted'), part(time(row.at), 'muted'), value,
      part(QUALITY[row.quality][0], `pill ${QUALITY[row.quality][1]}`));
  }

  function passage({heading, text, cited_by: by}) {
    return make('details', {className: 'duty-passage'},
      make('summary', {}, part(by === 'RULE' ? 'Procedure behind the rule' : 'Procedure the AI cited'), ': ', part(heading)),
      make('p', {textContent: text ?? 'This passage has changed since the run.'}));
  }

  // `prefix` starts the ids of the elements to fill. `act` records a choice, and `after` runs when that has worked or was refused.
  function mount(prefix, act, after) {
    const at = (name) => byId(`${prefix}-${name}`);
    let shown = null;  // The case on the page, once its run has finished.

    const may = ({action, open, roles}) => open && window.HydroShieldRoles.can(ACTIONS[action].right) && roles.includes(window.HydroShieldRoles.current());

    // Exactly three choices. A role sees a button only for what it may do now. The server checks the role again.
    function choice(item) {
      const {action, open, done_at: done} = item;
      const {name, done: finished, right} = ACTIONS[action];
      if (may(item)) {
        const button = make('button', {type: 'button', className: `button ${action === 'FLAG_GAP' ? 'subtle' : 'primary'}`, textContent: name});
        button.addEventListener('click', () => { void decide(action); });
        return make('li', {}, button);
      }
      if (done) return make('li', {}, part(finished, 'pill teal'), part(time(done), 'muted'));
      const why = open ? `Only this role: ${window.HydroShieldRoles.who(right)}` : action === 'ACKNOWLEDGE' && shown.view.met === false ? 'The rule is not met' : 'Closed';
      return make('li', {className: 'muted'}, part(name), ': ', part(why));
    }

    function choices() {
      const all = shown?.view.choices ?? [];
      at('choices').replaceChildren(...all.map(choice));
      at('fields').hidden = !all.some(may);
      at('gap-label').hidden = !all.some((item) => item.action === 'FLAG_GAP' && may(item));
      at('gap').value = '';
    }

    function say(text, failed = false) {
      at('status').textContent = text;
      at('status').classList.toggle('byok-error', failed);
    }

    async function decide(action) {
      const reviewer = at('alias').value.trim();
      if (!reviewer) {
        say('Enter an alias first.', true);
        at('alias').focus();
        return;
      }
      const gap = action === 'FLAG_GAP' ? at('gap').value : null;
      if (gap === '') {
        say('Choose what is missing first.', true);
        at('gap').focus();
        return;
      }
      const {case_id: caseId} = shown;
      try {
        await act(shown, action, gap, reviewer);
        say(`${ACTIONS[action].done}: ${caseId}. This is a simulation, so nothing was sent.`);
      } catch (error) {
        say(error.message, true);
      }
      await after();  // A refused attempt shows up there too.
      at('person').focus();
    }

    // `found` is null while a run or a replay goes on, so no line claims more than the messages above it.
    function show(found) {
      if (found && shown?.run_id !== found.run_id) say('');
      shown = found;
      const view = found?.view;
      for (const name of ['reading', 'rule', 'person']) at(`${name}-line`).textContent = view?.[name] ?? '';
      at('readings').replaceChildren(...(view?.readings.map(reading) ?? []));
      at('passages').replaceChildren(...(view?.passages.map(passage) ?? []));
      at('source').hidden = !view?.passages.length;
      choices();
    }

    window.HydroShieldRoles.watch(() => { choices(); });
    return {show};
  }

  // Record a choice about a review on the server. Forwarding is the supervisor's approval.
  async function record({run_id: run}, action, gap, reviewer) {
    const {call} = window.HydroShieldAgentReview;
    const receipt = action === 'FORWARD' ? await call('decision', 'POST', {review_id: run, decision: 'APPROVE', reviewer})
      : (await call('duty', 'POST', {review_id: run, action, ...(gap ? {gap} : {}), reviewer})).receipt;
    if (receipt) window.HydroShieldAgentActivity.decided(receipt);
    void window.HydroShieldRuns.load();
    window.HydroShieldCards.load();
  }

  return {...mount('duty', record, () => window.HydroShieldTeam.refresh()), mount, record};
})();
