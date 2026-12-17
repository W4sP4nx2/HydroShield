'use strict';

// The support desk team, grouped by pattern. The service reads it from the graph that runs, so the page can't show an old team.
window.HydroShieldRoster = (() => {
  const GROUPS = {SPECIALIST: 'Specialists', HANDOFF: 'Handoffs', STATE: 'Shared state', CRITIC: 'Reviewers and critics', GUARDRAIL: 'Guardrails', PERSON: 'People'};
  const STATUS = {BUILT: ['Built', 'teal'], PLANNED: ['Planned', 'neutral']};
  const {NAMES, SETTLES, head, instruct} = window.HydroShieldTeam;
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const chip = ([textContent, tone]) => make('span', {className: `pill ${tone}`, textContent});
  const said = (textContent) => make('p', {className: 'muted', textContent});

  function face(name) {
    if (name === 'person' || name === 'receiver') return window.HydroShieldRoles.icon(name === 'person' ? 'supervisor' : 'everyone', 'line', 24, NAMES[name]);
    const button = make('button', {type: 'button', className: 'team-agent', title: NAMES[name]}, head(name));
    button.setAttribute('aria-label', `Instructions: ${NAMES[name]}`);
    button.addEventListener('click', () => { void instruct(name); });
    return button;
  }

  const fields = (label, names) => make('p', {className: 'roster-fields muted'}, make('span', {textContent: label}), ' ',
    names.length ? make('code', {textContent: names.join(', ')}) : make('span', {textContent: 'nothing'}));

  function entry({name, job_title: title, settled_by: settles, reads, writes, status}) {
    return make('li', {}, face(name), make('div', {}, make('p', {className: 'roster-name'}, make('b', {textContent: title}), ' ', make('span', {className: 'muted', textContent: NAMES[name]}),
      ' ', chip(SETTLES[settles]), ' ', chip(STATUS[status])), fields('Reads:', reads), fields('Writes:', writes)));
  }

  function shared({fields: count, core_characters: core, recall_characters: recall, saved_days: days, status}) {
    return make('div', {}, make('p', {className: 'roster-name'}, chip(STATUS[status])),
      ...[`One run shares ${count} typed fields. Each step reads and writes only its own.`, `Core memory: ${core} characters, always read. Recall memory: ${recall} characters, read on request.`,
        `LangGraph saves each step for ${days} days.`, "The public site keeps a visitor's records for 6 hours."].map(said));
  }

  function draw({team, shared: state, message_types: types}) {
    byId('roster-groups').replaceChildren(...Object.entries(GROUPS).map(([pattern, title]) => {
      const list = make('ul', {className: 'roster-list'}, ...team.filter((item) => item.pattern === pattern).map(entry));
      const more = pattern === 'HANDOFF' ? [said(`${types.length} typed messages. Review a case to read them.`)]
        : pattern === 'GUARDRAIL' ? [said('Choose its head to read every limit.')] : [];
      return make('section', {}, make('h4', {textContent: title}), ...(pattern === 'STATE' ? [shared(state)] : [list, ...more]));
    }));
  }

  const panel = byId('team-roster');
  panel.addEventListener('toggle', async () => {
    if (!panel.open || byId('roster-groups').childElementCount) return;
    byId('roster-status').textContent = 'Loading';
    try {
      draw(await window.HydroShieldAgentReview.call('roster'));
      byId('roster-status').textContent = '';
    } catch (error) {
      byId('roster-status').textContent = error.message;
    }
  });
})();
