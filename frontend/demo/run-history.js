'use strict';

// Earlier runs: the steps each one took, its sources and tokens, and a person's good or bad label.
window.HydroShieldRuns = (() => {
  const BLOCKS = {plan: 'Plan', evidence: 'Evidence', satellite: 'Satellite', vision: 'Vision', scenarios: 'Scenario search',
    brief: 'Brief', research: 'Research team', triage: 'Triage', lookup: 'Extra lookup', challenger: 'Challenger', citations: 'Citation check', guardrail: 'Guardrail',
    review: 'Review coordinator', person: 'Person'};
  const EFFORT = {RULES: 'Rules only', TRIAGE: 'One AI agent', FULL: 'AI with second check'};
  const TOOLS = {get_case_facts: 'case facts', get_camera_status: 'camera status', get_satellite_result: 'satellite result',
    search_scenarios: 'scenario search', search_background: 'background reports', get_recall_memory: 'earlier decisions', propose_action: 'propose a step',
    raise_concern: 'answer the second check', SEARCH_SCENARIOS: 'scenario search', READ_HISTORY: 'earlier decisions'};
  const REASONS = {WRONG_STEP: 'Wrong next step', WRONG_FACT: 'Wrong fact', BAD_CITATION: 'Source does not support it',
    INCOMPLETE: 'Something is missing', HOLD_PROBLEM: 'Problem with the hold', UNCLEAR: 'Hard to understand', OTHER: 'Other'};
  const DECISIONS = {APPROVE: 'Approved', REJECT: 'Rejected'};
  // Each handover check: its chip, its colour and its short name beside the count. The most pressing comes first.
  const CHECKS = {STALE_HANDOVER: ['Waiting for a decision', 'amber', 'Waiting'], MISSING_RECORD: ['Record missing', 'amber', 'Missing record'],
    LIKELY_FALSE_ALARM: ['Possible false alarm', 'neutral', 'False alarm'], PERSON_DISAGREED: ['People disagreed', 'neutral', 'Disagreed']};
  const CHECK_ORDER = Object.keys(CHECKS);
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const call = (...args) => window.HydroShieldAgentReview.call(...args);
  const at = (time) => time.slice(0, 16).replace('T', ' ');
  const {can, who} = window.HydroShieldRoles;
  let shown = null;
  let detail = null;

  function say(text, failed = false) {
    byId('runs-status').textContent = text;
    byId('runs-status').classList.toggle('byok-error', failed);
  }

  function row(run) {
    const button = make('button', {type: 'button', className: 'button subtle', textContent: 'Show steps'});
    button.setAttribute('aria-label', `Show steps of ${run.case_id}, ${at(run.finished_at)}`);
    button.addEventListener('click', () => { void open(run.trace_id); });
    const talk = make('button', {type: 'button', className: 'button subtle', textContent: 'Conversation'});
    talk.setAttribute('aria-label', `Agent conversation of ${run.case_id}, ${at(run.finished_at)}`);
    talk.addEventListener('click', async () => {
      await window.HydroShieldTeam.open(run.trace_id);
      byId('team-title').focus();
    });
    const label = run.label === 'BAD' ? `Bad: ${REASONS[run.reason]}` : run.label === 'GOOD' ? 'Good' : 'Not labelled';
    return make('tr', {}, make('th', {scope: 'row', textContent: run.case_id}), make('td', {textContent: `${at(run.finished_at)} UTC`}),
      make('td', {textContent: EFFORT[run.effort]}), make('td', {textContent: String(run.tokens)}),
      make('td', {textContent: DECISIONS[run.decision] ?? 'Waiting for a person'}), make('td', {textContent: label}), make('td', {className: 'run-actions'}, button, talk));
  }

  const FAILURES = {QUOTA: 'quota used up', RATE_LIMIT: 'too many calls', OVERLOADED: 'model overloaded', INVALID_KEY: 'key not accepted',
    TIMEOUT: 'no answer in time', CONNECTION: 'provider not reached', BAD_ANSWER: 'answer discarded', TOKEN_LIMIT: 'token limit reached', OTHER: 'provider error'};
  const failed = ({category, provider_status}) => FAILURES[category] + (provider_status ? ` (status ${provider_status})` : '');

  // Runs from before the agents had tools hold one `tool` at most.
  const used = ({tools = [], tool}) => {
    const names = [...new Set(tool ? [tool] : tools)].map((name) => TOOLS[name]);
    return names.length > 0 && `tools: ${names.join(', ')}`;
  };

  function step(item) {
    const parts = [used(item), item.model && `${item.model}, ${item.cached ? 'earlier answer reused' : `${item.tokens ?? '?'} tokens`}`,
      item.outcome === 'FAILED' && `did not finish${item.failure ? `: ${failed(item.failure)}` : ''}`, item.outcome === 'TIMED_OUT' && 'timed out', `${item.latency_ms} ms`].filter(Boolean);
    const next = item.hands_to.map((name) => BLOCKS[name]).join(', ');
    return make('li', {}, make('b', {textContent: BLOCKS[item.block]}), ` ${parts.join(', ')}. Hands to: ${next}.`);
  }

  function labelForm(run) {
    const reason = make('select', {name: 'reason'}, ...Object.entries(REASONS).map(([id, text]) => new Option(text, id)));
    const note = make('input', {name: 'note', maxLength: 300, autocomplete: 'off'});
    const send = async (body) => {
      try {
        render(await call(`runs/${run.trace_id}/label`, 'POST', {...body, note: note.value.trim()}));
        await load();
        say(`Label saved for ${run.case_id}. The case and its hold did not change.`);
        byId('run-detail-title').focus();
      } catch (error) {
        say(error.message, true);
      }
    };
    const good = make('button', {type: 'button', className: 'button subtle', textContent: 'Good run'});
    const bad = make('button', {type: 'button', className: 'button subtle', textContent: 'Bad run'});
    good.addEventListener('click', () => { void send({label: 'GOOD'}); });
    bad.addEventListener('click', () => { void send({label: 'BAD', reason: reason.value}); });
    return make('form', {className: 'records-form', onsubmit: (event) => event.preventDefault()},
      make('label', {}, 'What was wrong (bad runs) ', reason), make('label', {}, 'Note (optional) ', note), good, bad);
  }

  // A run started earlier, or by an MCP client, opens here so that a person can decide it.
  function openForDecision(run) {
    const button = make('button', {type: 'button', className: 'button subtle', textContent: 'Open for a decision'});
    button.addEventListener('click', async () => {
      try {
        window.HydroShieldAgentActivity.record(await call(`runs/${run.trace_id}/resume`, 'POST', {question: ''}));
        await window.HydroShieldTeam.open(run.trace_id);
        byId('duty-person').focus();
      } catch (error) {
        say(error.message, true);
      }
    });
    return make('div', {className: 'button-row'}, button);
  }

  function render(found) {
    const {run, decision, label} = found;
    shown = run.trace_id;
    detail = found;
    const memory = run.memory.map((tier) => `${tier.tier} ${tier.chars} of ${tier.budget}`).join(', ');
    const facts = [['Plan', `${EFFORT[run.plan.effort]}. ${run.plan.effort_reason}${run.effort === run.plan.effort ? '' : ` Raised to: ${EFFORT[run.effort]}.`}`],
      ['Sources cited', run.sources.filter((item) => item.kind !== 'background').map((item) => `${item.id}: ${item.source}`).join(' ')],
      ...(run.sources.some((item) => item.kind === 'background')
        ? [['Background read, not cited', run.sources.filter((item) => item.kind === 'background').map((item) => item.source).join('. ')]] : []),
      ['Claims', `${run.claims_kept} kept, ${run.claims_dropped} dropped by the citation check`],
      ['AI tokens', `${run.tokens} of ${run.token_cap}`], ['Memory used (characters)', memory || 'None. No AI was used.'],
      ['Decision', decision ? `${DECISIONS[decision]} by a person` : 'Waiting for a person'],
      ['Label', label ? `${label.label === 'GOOD' ? 'Good' : `Bad: ${REASONS[label.reason]}`}${label.note ? `. ${label.note}` : ''}` : 'Not labelled'],
      ['Trace ID', run.trace_id]];
    byId('run-detail').replaceChildren(
      make('h4', {id: 'run-detail-title', tabIndex: -1, textContent: `Steps of ${run.case_id}, ${at(run.finished_at)} UTC`}),
      make('ol', {className: 'run-steps'}, ...run.steps.map(step)),
      make('dl', {className: 'setting-list'}, ...facts.map(([name, text]) => make('div', {}, make('dt', {textContent: name}), make('dd', {textContent: text})))),
      ...(decision || !can('approve') ? [] : [openForDecision(run)]),
      can('label_runs') ? labelForm(run) : make('p', {className: 'muted', textContent: `To label this run, sign in with this demo account: ${who('label_runs')}.`}));
    byId('run-detail').hidden = false;
  }

  async function open(traceId) {
    try {
      render(await call(`runs/${traceId}`));
      byId('run-detail-title').focus();
    } catch (error) {
      say(error.message, true);
    }
  }

  // The monitor only tells. Opening a run is the one thing to do here.
  async function handovers() {
    const feed = await call('handovers');
    byId('handover-count').textContent = feed.decisions ? `People agreed with the agents in ${feed.agreed} of ${feed.decisions} decisions.` : 'No decision yet, so there is nothing to compare.';
    byId('handover-older').textContent = feed.older ? `Decisions from before runs were kept: ${feed.older}. They have no steps to open, so they get no note.` : '';
    const cases = new Map();
    for (const note of feed.notes) cases.set(note.case_id, [...(cases.get(note.case_id) ?? []), note]);
    const rank = (notes) => Math.min(...notes.map((note) => CHECK_ORDER.indexOf(note.kind)));
    const found = [...cases].sort(([a, first], [b, second]) => rank(first) - rank(second) || a.localeCompare(b));
    byId('handover-notes').replaceChildren(...(found.length ? found.map(checksOf) : [make('li', {className: 'muted', textContent: 'Every handover is in order.'})]));
  }

  // One closed row for each case: its most pressing check, a count for each check, and the details inside.
  function checksOf([caseId, notes]) {
    const kinds = CHECK_ORDER.map((kind) => [kind, notes.filter((note) => note.kind === kind)]).filter(([, same]) => same.length);
    const total = (same) => same.reduce((sum, note) => sum + note.seen, 0);
    const lines = kinds.map(([, same]) => {
      const last = same.reduce((newest, note) => (note.at > newest.at ? note : newest));
      const button = make('button', {type: 'button', className: 'button subtle', textContent: 'Show steps'});
      button.setAttribute('aria-label', `Show steps of ${caseId}, ${at(last.at)}`);
      button.addEventListener('click', () => { void open(last.review_id); });
      return make('li', {}, make('span', {}, make('span', {textContent: last.text}), ' ',
        make('span', {className: 'muted', textContent: `Runs: ${total(same)}. Latest: ${at(last.at)} UTC.`})), button);
    });
    const [name, tone] = CHECKS[kinds[0][0]];
    const id = `checks-${caseId}`;
    return make('li', {}, make('details', {id, open: byId(id)?.open ?? false},
      make('summary', {}, make('b', {textContent: caseId}), ' ', make('span', {className: `pill ${tone}`, textContent: name}), ' ',
        ...kinds.flatMap(([kind, same]) => [make('span', {className: 'muted check-count', textContent: `${CHECKS[kind][2]}: ${total(same)}`}), ' '])),
      make('ul', {className: 'check-lines'}, ...lines)));
  }

  async function load() {
    try {
      await handovers();
      const feed = await call('runs');
      byId('runs-count').textContent = String(feed.runs.length);
      byId('runs-list').replaceChildren(...(feed.runs.length ? feed.runs.map(row)
        : [make('tr', {}, make('td', {colSpan: 7, textContent: 'No run yet. Review a case first.'}))]));
      byId('runs-failures').textContent = feed.failures.length
        ? `Most common problems: ${feed.failures.map((item) => `${REASONS[item.reason]} (${item.runs})`).join(', ')}.`
        : feed.labelled ? `${feed.labelled} labelled, no bad runs.` : 'Label a few runs to see which problems come up most.';
      if (shown && !feed.runs.some((run) => run.trace_id === shown)) byId('run-detail').hidden = true;
    } catch (error) {
      say(error.message, true);
    }
  }

  window.HydroShieldRoles.watch(() => { if (detail) render(detail); });
  return {load, open};
})();
