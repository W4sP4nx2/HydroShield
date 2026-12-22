'use strict';

// The agents' conversation: one line for each typed message of a run. The server keeps the messages. This script only shows them.
window.HydroShieldTeam = (() => {
  const NAMES = {plan: 'Orchestrator', evidence: 'Evidence', vision: 'Camera', satellite: 'Satellite', brief: 'Brief', triage: 'Triage',
    research: 'Research team', challenger: 'Challenger', citations: 'Citation check', guardrail: 'Guardrail', review: 'Review coordinator', person: 'Person', receiver: 'Receiving team', monitor: 'Handover monitor'};
  const PEOPLE = ['person', 'receiver'];
  // One original robot head on a 24 by 24 grid. Each agent has one mark at the lower right, where a person's role icon has its own.
  const HEAD = 'M9 7V4M6 7h6a3 3 0 0 1 3 3v3.5a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V10a3 3 0 0 1 3-3Z';
  const EYES = 'M7 11v1.2M11 11v1.2';
  const MARKS = {
    plan: 'M17 15h5M17 18h5M17 21h3',
    evidence: 'M16 21.5v-2.5M19 21.5v-5M22 21.5v-7.5',
    vision: 'M19 15.2a3.1 3.1 0 1 0 0 6.2a3.1 3.1 0 0 0 0-6.2ZM19 18.2v.2',
    satellite: 'M16 22a6 6 0 0 1 6-6M19.2 22a2.8 2.8 0 0 1 2.8-2.8',
    brief: 'M19 15v7M15.5 18.5h7',
    triage: 'M19 22v-3l-3-3.5M19 19l3-3.5',
    research: 'M18 15a2.6 2.6 0 1 0 .01 0M20 19.4l2 2',
    challenger: 'M19 14.5v4M19 21.6v.1',
    citations: 'M17.5 15.5c-1.5.8-1.8 2-1.8 4h2.2M22 15.5c-1.5.8-1.8 2-1.8 4h2.2',
    guardrail: 'M19 14.4l3.4 1.3v2.7c0 1.9-1.4 3.2-3.4 4c-2-.8-3.4-2.1-3.4-4v-2.7Z',
    review: 'M15.8 18.8l2.2 2.4l4.2-5',
    monitor: 'M19 14.8a3.6 3.6 0 1 0 0 7.2a3.6 3.6 0 0 0 0-7.2ZM19 16.8v1.8l1.2.8',
  };
  const CHIPS = {HOLD: ['On hold', 'amber'], NO_HOLD: ['No hold', 'neutral'], AI_REVIEWED: ['AI reviewed', 'teal'], RULES_ONLY: ['Rules only', 'neutral'],
    NOT_CHECKED: ['AI check did not run', 'amber'], CLAIM_DROPPED: ['Claim dropped', 'amber'], WAITING: ['Waiting for a decision', 'amber'],
    APPROVED: ['Approved', 'teal'], REJECTED: ['Rejected', 'neutral'], HANDED_OFF: ['Handed off', 'neutral'], ACKNOWLEDGED: ['Handoff received', 'teal'],
    LATE: ['Waiting too long', 'amber'], SEEN: ['Acknowledged', 'teal'], GAP: ['Gap flagged', 'amber']};
  // AI only suggests. The rules set holds, and a person decides.
  const SETTLES = {RULES: ['Rules', 'neutral'], AI: ['AI suggests', 'teal'], PERSON: ['Person decides', 'amber']};
  const ENGINES = {langgraph: 'LangGraph', adk: 'Google ADK'};
  // Where each sender's messages go: what was read, what the rule and the agents made of it, and what people did.
  const STEPS = {reading: ['evidence', 'vision', 'satellite'], person: ['person', 'receiver', 'monitor']};
  const PLACES = ['team-reading', 'team-rule', 'team-person'];
  const LOOK_MS = 700;
  const STEP_MS = 350;
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
  const call = (...args) => window.HydroShieldAgentReview.call(...args);
  let shown = null;  // The conversation on the page.
  let turn = 0;  // A newer run stops an older replay.

  function head(name, size = 24) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const fixed = {viewBox: '0 0 24 24', width: size, height: size, class: 'robot-head', focusable: 'false', role: 'img', 'aria-label': NAMES[name],
      fill: 'none', stroke: 'currentColor', 'stroke-width': 1.75, 'stroke-linecap': 'round', 'stroke-linejoin': 'round'};
    for (const [key, value] of Object.entries(fixed)) svg.setAttribute(key, value);
    for (const d of [HEAD, EYES, MARKS[name]]) {
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', d);
      svg.append(path);
    }
    return svg;
  }

  // People keep their own role icons, so a robot head always means an agent.
  function face(name, payload) {
    const role = payload.reviewer_role ?? payload.approver_role ?? payload.role ?? 'everyone';
    return PEOPLE.includes(name) ? window.HydroShieldRoles.icon(name === 'receiver' && payload.approver_role ? 'everyone' : role, 'line', 24, NAMES[name]) : head(name);
  }

  function source({ai, from_agent: from}) {
    if (PEOPLE.includes(from)) return 'A person';
    if (!ai) return 'Rules, no AI';
    const used = ai.source === 'REUSED_AI' ? 'Earlier AI answer reused' : ai.source === 'FAILED_AI' ? 'AI did not finish' : 'Real AI';
    return [used, ai.provider, ai.model, `${ai.latency_ms} ms`, ai.tokens && `${ai.tokens} tokens`].filter(Boolean).join(' · ');
  }

  // Who settled this one message. When no AI answer came, the rules did.
  const settled = ({ai, from_agent: from}) => SETTLES[PEOPLE.includes(from) ? 'PERSON' : ai && ai.source !== 'FAILED_AI' ? 'AI' : 'RULES'];
  const settles = ([textContent, tone]) => make('span', {className: `pill ${tone}`, textContent});

  // A link from a reply to the message that asked for it.
  function answers(message, found) {
    const before = found.filter((other) => message.in_reply_to.includes(other.id));
    if (!before.length) return [];
    return [make('p', {className: 'muted'}, make('span', {textContent: 'In reply to'}), ' ', ...before.flatMap((other, number) => {
      const link = make('a', {href: '#agent-contract', textContent: NAMES[other.from_agent]});
      link.addEventListener('click', (event) => {
        event.preventDefault();
        byId(`message-${other.id}`)?.querySelector('summary').focus();
      });
      return number ? [', ', link] : [link];
    }))];
  }

  // The instructions come from the running agent, so the page can't show old ones.
  async function instruct(name) {
    const panel = byId('team-instructions');
    const body = byId('team-instructions-body');
    byId('team-instructions-title').replaceChildren(head(name, 28), make('span', {textContent: NAMES[name]}), make('span', {className: 'pill neutral', textContent: 'Instructions'}));
    body.replaceChildren();
    if (!panel.open) panel.showModal();
    try {
      const response = await fetch(`/agents/${name}/instructions`, {cache: 'no-store'});
      if (!response.ok) throw new Error('The instructions are not available.');
      const found = await response.json();
      const list = (items) => make('ul', {className: 'team-steps'}, ...items.map((item) => make('li', {}, ...[item].flat())));
      const lines = [['Reads', list(found.reads.map((textContent) => make('span', {textContent})))],
        ...(found.limits.length ? [['Limits', list(found.limits.map((textContent) => make('span', {textContent})))]] : []),
        ...(found.tools.length ? [['Tools', list(found.tools.map((tool) => [make('code', {textContent: tool.name}), ' ', make('span', {textContent: tool.does})]))]] : []),
        ...(found.may_propose.length ? [['May propose, if the case permits it', list(found.may_propose.map((textContent) => make('code', {textContent})))]] : []),
        ...(found.must_cite ? [['Must cite', make('span', {textContent: found.must_cite})]] : []),
        ['Replies with', make('code', {textContent: found.replies_with.join(', ')})],
        ['Hands to', list(found.hands_to.map((next) => make('span', {textContent: NAMES[next]})))],
        ['Can never', list(found.never.map((textContent) => make('span', {textContent})))]];
      const prompt = make('pre', {className: 'team-json', lang: 'en', tabIndex: 0, textContent: found.prompt ?? ''});
      prompt.setAttribute('role', 'region');
      prompt.setAttribute('aria-label', 'Prompt');
      body.replaceChildren(make('p', {}, make('b', {textContent: found.job_title}), ' ', settles(SETTLES[found.settled_by])), make('p', {textContent: found.job}), make('p', {className: 'muted', textContent: found.uses_ai ? 'This agent uses AI.' : 'This agent is plain code. It uses no AI.'}),
        make('dl', {className: 'setting-list team-facts'}, ...lines.map(([name_, value]) => make('div', {}, make('dt', {textContent: name_}), make('dd', {}, value)))),
        ...(found.prompt ? [make('h3', {textContent: 'Exact prompt (in English)'}), prompt] : []));
    } catch (error) {
      body.replaceChildren(make('p', {textContent: error.message}));
    }
  }

  function told(name) {
    if (PEOPLE.includes(name)) return [];
    const button = make('button', {type: 'button', className: 'button subtle', textContent: 'Instructions'});
    button.setAttribute('aria-label', `Instructions: ${NAMES[name]}`);
    button.addEventListener('click', () => { void instruct(name); });
    return [button];
  }

  // A button and the JSON that it opens. `read` may ask the service first.
  function shows(open, close, label, read) {
    const json = make('pre', {className: 'team-json', hidden: true, tabIndex: 0});
    json.setAttribute('role', 'region');
    json.setAttribute('aria-label', label);
    const button = make('button', {type: 'button', className: 'button subtle', textContent: open});
    button.setAttribute('aria-expanded', 'false');
    button.addEventListener('click', async () => {
      json.hidden = !json.hidden;
      button.setAttribute('aria-expanded', String(!json.hidden));
      button.textContent = json.hidden ? open : close;
      if (json.hidden || json.textContent) return;
      try {
        json.textContent = JSON.stringify(await read(), null, 2);
      } catch (error) {
        json.textContent = error.message;
      }
    });
    return [button, json];
  }

  // The same message as the A2A 1.0 format has it: in the history of its task, or as an artifact when it is a result.
  async function inA2a({id, run_id: runId}) {
    const task = await call(`runs/${runId}/a2a`);
    return task.history.find((item) => item.messageId === id) ?? task.artifacts.find((item) => item.artifactId === id) ?? {};
  }

  function bubble(message, found) {
    const [button, json] = shows('Show JSON', 'Hide JSON', `JSON of ${message.kind}`, () => message.payload);
    const [a2aButton, a2aJson] = shows('Show A2A JSON', 'Hide A2A JSON', `A2A JSON of ${message.kind}`, () => inA2a(message));
    const names = make('span', {className: 'team-names'}, make('span', {className: 'team-from', textContent: 'from'}), ' ', make('b', {textContent: NAMES[message.from_agent]}),
      ' ', make('span', {className: 'muted', textContent: 'to'}), ' ', ...message.to_agents.flatMap((name, number) => [...(number ? [', '] : []), make('b', {textContent: NAMES[name]})]));
    const kind = make('code', {className: 'team-kind', textContent: message.kind});
    const line = make('summary', {}, face(message.from_agent, message.payload),
      make('span', {className: 'team-line'}, names, kind, settles(settled(message)), make('span', {className: 'team-said', textContent: message.summary})));
    const asks = message.asks.map((ask) => make('li', {}, make('b', {textContent: NAMES[ask.to_agent]}), ': ', make('span', {textContent: ask.intent}),
      ...(ask.expects ? [' ', make('span', {className: 'muted', textContent: 'Expected reply'}), ': ', make('code', {textContent: ask.expects})] : [])));
    const steps = message.steps.length ? [make('ol', {className: 'team-steps'}, ...message.steps.map((textContent) => make('li', {textContent})))] : [];
    const node = make('li', {className: 'team-message'}, make('details', {}, line,
      make('div', {className: 'team-more'}, ...answers(message, found), ...steps, make('h5', {textContent: 'Asks'}), make('ul', {className: 'team-steps'}, ...asks),
        make('p', {className: 'muted'}, make('span', {textContent: source(message)}), ' · ', make('span', {textContent: `${message.created_at.slice(11, 19)} UTC`})), make('div', {className: 'button-row'}, button, ...(message.from_agent === 'monitor' ? [] : [a2aButton]), ...told(message.from_agent)), json, a2aJson)));
    node.id = `message-${message.id}`;
    node.classList.toggle('refused', message.kind === 'Refusal');
    return node;
  }

  function frame({case_id: caseId, engine, chips}) {
    byId('team-panel').hidden = false;
    byId('team-case').textContent = `${caseId} · ${ENGINES[engine]}`;
    byId('team-chips').replaceChildren(...chips.map((chip) => make('li', {className: `pill ${CHIPS[chip][1]}`, textContent: CHIPS[chip][0]})));
  }

  function clear() {
    for (const id of PLACES) byId(id).replaceChildren();
    window.HydroShieldDuty.show(null);
  }

  // Show a conversation. With `from`, the first lines are already there and the others follow one at a time.
  async function show(found, from = 0, paced = false) {
    const mine = ++turn;
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    shown = found;
    frame({...found, chips: paced ? [] : found.chips});
    window.HydroShieldDuty.show(null);
    if (!from) clear();
    const repeats = new Map();
    for (const message of found.messages.slice(from)) {
      const same = message.kind === 'Refusal' ? message.summary : message.id;
      const before = repeats.get(same);
      if (before) {  // The same refusal again: one line with a count.
        before.count += 1;
        before.badge.textContent = `× ${before.count}`;
        before.badge.hidden = false;
        continue;
      }
      const {from_agent: sender, kind} = message;
      const step = kind === 'Refusal' ? 'person' : Object.keys(STEPS).find((name) => STEPS[name].includes(sender)) ?? 'rule';
      const node = bubble(message, found.messages);
      const badge = make('span', {className: 'pill neutral', hidden: true});
      node.querySelector('.team-line').append(badge);
      repeats.set(same, {count: 1, badge});
      byId(`team-${step}`).append(node);
      if (paced && !still) await wait(STEP_MS);
      if (mine !== turn) return;
    }
    frame(found);
    if (found.messages.some((message) => message.kind === 'ReviewResult')) window.HydroShieldDuty.show(found);
    byId('team-replay').hidden = false;
  }

  async function open(runId, paced = false) {
    try {
      await show(await call(`runs/${runId}/conversation`), 0, paced);
    } catch (error) {
      byId('team-panel').hidden = false;
      byId('team-chips').replaceChildren();
      byId('team-case').textContent = '';
      clear();
      byId('team-reading').replaceChildren(make('li', {className: 'muted', textContent: error.message}));
    }
  }

  // Follow a run. Where the service saves each step at once, a line appears when its event lands. Elsewhere the run is shown when it ends.
  async function follow(caseId, live, work) {
    let count = 0;
    let runId = null;
    let busy = true;
    turn += 1;  // Stops a replay of the run before.
    clear();
    byId('team-chips').replaceChildren();
    byId('team-case').textContent = caseId;
    const look = async () => {
      const {cursor} = await call('case-events');
      while (busy) {
        await wait(LOOK_MS);
        if (!runId) {
          const feed = await call(`case-events?case_id=${caseId}&since=${cursor}`);
          runId = feed.events.find((event) => event.kind === 'started')?.run_id ?? null;
        }
        const found = busy && runId ? await call(`runs/${runId}/conversation`) : null;
        if (busy && found && found.messages.length > count) {
          await show(found, count);
          count = found.messages.length;
        }
      }
    };
    const looking = live ? look().catch(() => {}) : Promise.resolve();  // The run itself reports any problem.
    try {
      const result = await work();
      busy = false;
      await looking;
      const found = await call(`runs/${result.review_id}/conversation`);
      void show(found, runId === result.review_id ? count : 0, true);
      return result;
    } finally {
      busy = false;
    }
  }

  byId('team-instructions-close').addEventListener('click', () => byId('team-instructions').close());
  byId('team-replay').addEventListener('click', () => { if (shown) void show(shown, 0, true); });
  return {NAMES, SETTLES, head, instruct, open, follow, refresh: async () => { if (shown) await open(shown.run_id); }};
})();
