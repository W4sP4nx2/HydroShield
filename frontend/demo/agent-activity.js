'use strict';

// Agentic actions dashboard: what each agent did last, who it handed to, and who decided. Kept in this tab only.
window.HydroShieldAgentActivity = (() => {
  const CASES = ['INTAKE-01', 'INTAKE-02', 'SAT-01', 'SAT-02'];
  const AGENTS = {evidence: 'Evidence', vision: 'Vision', satellite: 'Satellite', triage: 'Triage',
    challenger: 'Challenger', review: 'Review coordinator', person: 'Person'};
  const OUTCOMES = {DONE: ['Done', 'teal'], RULES: ['Fixed rules', 'neutral'], SKIPPED: ['Skipped', 'neutral'],
    FAILED: ['Failed', 'amber'], WAITING: ['Waiting', 'amber']};
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const reviews = new Map();
  const lastStep = new Map();
  let running = false;

  const pill = ([text, tone]) => make('span', {className: `pill ${tone}`, textContent: text});
  const rowHeader = (...content) => make('th', {scope: 'row'}, ...content);

  function agentRow(agent) {
    const step = lastStep.get(agent);
    const link = make('a', {className: 'external', href: `/agents/${agent}/.well-known/agent-card.json`,
      target: '_blank', rel: 'noopener', textContent: AGENTS[agent]});
    link.setAttribute('aria-label', `${AGENTS[agent]} agent card, opens in a new tab`);
    return make('tr', {}, rowHeader(link), make('td', {textContent: step ? step.caseId : 'Not run yet'}),
      make('td', {textContent: step ? step.detail : ''}), make('td', {}, ...(step ? [pill(OUTCOMES[step.outcome])] : [])),
      make('td', {textContent: step ? AGENTS[step.hands_to] : ''}));
  }

  function decisionCell(review) {
    const {record} = review;
    if (record) {
      const verb = record.decision === 'APPROVE' ? 'Approved' : 'Rejected';
      const next = record.handoff_to ? ` Handed to: ${record.handoff_to}.` : ' No handoff.';
      return make('td', {}, `${verb} by ${record.reviewer}${record.reviewer_role ? ` (${record.reviewer_role})` : ''}.${next} `,
        make('code', {textContent: `Receipt ${record.record_sha256.slice(0, 12)}`}));
    }
    const {can, who} = window.HydroShieldRoles;
    const choices = [['APPROVE', 'Approve'], ['REJECT', 'Reject']].filter(([decision]) => can(decision.toLowerCase()));
    if (!choices.length) return make('td', {className: 'muted', textContent: `Waiting for: ${who('approve')}`});
    const buttons = choices.map(([decision, text]) => {
      const button = make('button', {type: 'button', className: 'button subtle', textContent: text, disabled: running});
      button.setAttribute('aria-label', `${text} the next step for ${review.case_id}`);
      button.addEventListener('click', () => { void decide(review, decision); });
      return button;
    });
    return make('td', {}, make('div', {className: 'button-row'}, ...buttons));
  }

  function caseRow(review) {
    const chain = review.trace.map((step) => AGENTS[step.agent]);
    const source = review.mode === 'AI_ASSISTED' ? `AI: ${review.usage.map((item) => item.model)[0]}` : 'Fixed rules';
    return make('tr', {}, rowHeader(review.case_id),
      make('td', {}, review.action_text, make('small', {className: 'muted activity-source', textContent: source})),
      make('td', {textContent: [...chain, 'Person'].join(' → ')}),
      make('td', {}, pill(review.hold ? ['On hold', 'amber'] : ['No hold', 'teal'])), decisionCell(review));
  }

  // One expandable view for each case: what every block read, which model it used and what it suggested.
  function decisionPath(review) {
    const {record} = review;
    const human = record ? `${record.decision === 'APPROVE' ? 'Approved' : 'Rejected'} by ${record.reviewer}. Receipt ${record.record_sha256.slice(0, 12)}.`
      : 'No decision yet. Only a person can approve or reject.';
    const rows = [...review.trace.map((step) => [AGENTS[step.agent], step.read, step.engine, step.detail]),
      ['Hydro chat', 'The demo scenarios, when you ask', 'Scenario search, plus your AI key if you add one', 'Explains a case or policy. It does not feed this decision.'],
      ['Person', 'The suggested step, the facts and any hold', 'Human judgement', human]];
    const head = make('tr', {}, ...['Block', 'What it read', 'Model or rule', 'What it suggested'].map(
      (text) => make('th', {scope: 'col', textContent: text})));
    const body = rows.map(([name, ...cells]) => make('tr', {}, rowHeader(name), ...cells.map((text) => make('td', {textContent: text}))));
    const wrap = make('div', {className: 'table-wrap', tabIndex: 0},
      make('table', {className: 'activity-table'}, make('thead', {}, head), make('tbody', {}, ...body)));
    wrap.setAttribute('role', 'region');
    wrap.setAttribute('aria-label', `How ${review.case_id} is decided`);
    const open = document.getElementById(`path-${review.case_id}`)?.open ?? false;
    return make('details', {id: `path-${review.case_id}`, open}, make('summary', {textContent: `How ${review.case_id} is decided`}), wrap);
  }

  function render() {
    const paths = CASES.filter((id) => reviews.has(id)).map((id) => decisionPath(reviews.get(id)));
    byId('activity-paths').replaceChildren(...(paths.length ? paths
      : [make('p', {className: 'muted', textContent: 'Run the cases to see each step, the model it used and what it suggested.'})]));
    byId('activity-agents').replaceChildren(...Object.keys(AGENTS).filter((id) => id !== 'person').map(agentRow));
    const found = CASES.filter((id) => reviews.has(id)).map((id) => caseRow(reviews.get(id)));
    byId('activity-cases').replaceChildren(...(found.length ? found
      : [make('tr', {}, make('td', {colSpan: 5, textContent: 'No case has been reviewed in this tab yet.'}))]));
  }

  function say(text, failed = false) {
    byId('activity-status').textContent = text;
    byId('activity-status').classList.toggle('byok-error', failed);
  }

  function record(review) {
    reviews.set(review.case_id, review);
    for (const step of review.trace) lastStep.set(step.agent, {...step, caseId: review.case_id});
    render();
  }

  function decided(receipt) {
    const review = reviews.get(receipt.case_id);
    if (review?.review_id === receipt.review_id) review.record = receipt;
    render();
  }

  async function decide(review, decision) {
    const reviewer = byId('activity-reviewer').value.trim();
    if (!reviewer) {
      say('Enter your name or alias before you decide.', true);
      byId('activity-reviewer').focus();
      return;
    }
    try {
      const receipt = await window.HydroShieldAgentReview.call('decision', 'POST',
        {review_id: review.review_id, decision, reviewer});
      decided(receipt);
      say(`Decision recorded for ${receipt.case_id}. Simulation only: nothing was sent.`);
      void window.HydroShieldRuns.load();
      window.HydroShieldCards.load();
      byId('activity-title').focus();
    } catch (error) {
      say(error.message, true);
    }
  }

  async function runAll() {
    if (running) return;
    running = true;
    byId('activity-run').disabled = true;
    const failed = [];
    for (const [index, caseId] of CASES.entries()) {
      say(`Reviewing ${caseId}, case ${index + 1} of ${CASES.length}…`);
      try {
        record(await window.HydroShieldAgentReview.call('review', 'POST', {case_id: caseId, question: ''}));
      } catch (error) {
        failed.push(`${caseId}: ${error.message}`);
      }
    }
    running = false;
    byId('activity-run').disabled = false;
    render();
    void window.HydroShieldRuns.load();
    window.HydroShieldCards.load();
    say(failed.length ? failed.join(' ') : 'All four cases are reviewed. Each one waits for your decision.', failed.length > 0);
  }

  async function intake() {
    const list = byId('activity-intake');
    try {
      const response = await fetch('/demo/intake/state', {cache: 'no-store'});
      if (!response.ok) throw new Error('unavailable');
      const {acknowledgements, handoffs} = await response.json();
      const rows = [
        ...Object.values(acknowledgements).map((item) => `${item.case_id}: acknowledged by ${item.reviewer}.`),
        ...Object.values(handoffs).map((item) => `${item.case_id}: ${item.approver_role} approved the handoff to the ${item.recipient_role}.`)];
      list.replaceChildren(...(rows.length ? rows : ['No handoff has been recorded in this browser yet.'])
        .map((text) => make('li', {textContent: text})));
    } catch {
      list.replaceChildren(make('li', {textContent: 'Intake handoffs are not available here.'}));
    }
  }

  // Every message type, its rule and its JSON Schema, read from the agent service.
  async function contracts() {
    const body = byId('activity-contracts');
    try {
      const response = await fetch('/agents/api/contracts', {cache: 'no-store'});
      if (!response.ok) throw new Error('unavailable');
      const list = (await response.json()).contracts;
      body.replaceChildren(...list.map((item) => {
        const link = make('a', {className: 'external', href: `/agents/api/contracts/${item.name}`, target: '_blank',
          rel: 'noopener', textContent: item.model});
        link.setAttribute('aria-label', `${item.model} JSON Schema, opens in a new tab`);
        return make('tr', {}, rowHeader(link), make('td', {textContent: item.sent_by}),
          make('td', {textContent: item.received_by}), make('td', {textContent: item.rule || 'Fixed fields only.'}));
      }));
    } catch {
      body.replaceChildren(make('tr', {}, make('td', {colSpan: 4, textContent: 'The message types are not available here.'})));
    }
  }

  function load() {
    render();
    void contracts();
    void window.HydroShieldRuns.load();
    window.HydroShieldCards.load();
    void window.HydroShieldAgentReview.load();
    void intake();
  }

  window.HydroShieldRoles.watch((role) => {
    const decides = window.HydroShieldRoles.can('approve');
    byId('activity-name').hidden = !decides;
    byId('activity-role').textContent = decides ? '' : `Your role is ${role.name}. Only this role can decide: ${window.HydroShieldRoles.who('approve')}. Change your role at the top of the page.`;
    render();
  });
  byId('activity-run').addEventListener('click', () => { void runAll(); });
  return {load, record, decided};
})();
