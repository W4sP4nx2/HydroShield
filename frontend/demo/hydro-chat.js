'use strict';

(() => {
  const support = window.HydroShieldSupport;
  let roleQuestions = {everyone: ['Why is INTAKE-02 on hold?', 'What is the turbidity policy?', 'Who can approve a referral?']};
  const MAX_TURNS = 6;
  const MAX_TURN = 600;
  const byId = (id) => document.getElementById(id);
  const turns = []; // This tab only. Reloading the page clears it.
  let waiting = false;
  let role = 'everyone';
  let docked = false; // True on the Get started page, where the same chat fills the page instead of floating.
  const models = window.HydroShieldModels;

  function bubble(role, text) {
    const item = document.createElement('div');
    item.className = `hydro-message ${role}`;
    item.append(Object.assign(document.createElement('p'), {textContent: text}));
    byId('hydro-log').append(item);
    item.scrollIntoView({block: 'nearest'});
    return item;
  }

  function showSources(item, sources) {
    if (!sources.length) return;
    const list = document.createElement('ul');
    list.setAttribute('aria-label', 'Sources');
    for (const {source, heading} of sources) {
      list.append(Object.assign(document.createElement('li'), {
        textContent: heading.split(' > ').pop(), title: source,
      }));
    }
    item.append(list);
  }

  function madeBy(reply) {
    if (reply.scope === 'INTRO') return 'About Hydro';
    if (reply.scope !== 'ANSWERED') return 'Out of scope';
    const background = reply.label.startsWith('Background');
    if (reply.mode !== 'AI_ASSISTED') return `${background ? 'From background reports' : 'From scenarios'} · ${reply.label}`;
    const count = reply.sources.length;
    return `AI answer · ${reply.usage.model.split('/').pop()} · ${(reply.usage.latency_ms / 1000).toFixed(1)} s · ${count} ${count === 1 ? 'source' : 'sources'} · ${reply.label}`;
  }

  const TEAM = {rules: 'Rules specialist', cases: 'Case specialist', operations: 'Operations specialist', background: 'Background specialist',
    records: 'Records specialist', gauges: 'Public data specialist', papers: 'Paper specialist', writer: 'Writer', critic: 'Critic'};

  // Which agents worked on the answer. Counts only: the server never sends what they asked for.
  function showTeam(item, team = []) {
    if (!team.length) return;
    const list = document.createElement('ol');
    for (const {agent, searches, kept} of team) {
      const line = document.createElement('li');
      line.append(Object.assign(document.createElement('span'), {textContent: TEAM[agent]}));
      for (const [name, count] of [['searches:', searches], ['sections:', kept]]) {
        if (count || name === 'sections:') line.append(' · ', Object.assign(document.createElement('span'), {textContent: name}), ` ${count}`);
      }
      list.append(line);
    }
    const box = Object.assign(document.createElement('details'), {className: 'hydro-team'});
    box.append(Object.assign(document.createElement('summary'), {textContent: 'Agents that worked on this'}), list);
    item.append(box);
  }

  function showQuestions(questions) {
    byId('hydro-starters')?.remove();
    const list = Object.assign(document.createElement('div'), {id: 'hydro-starters', className: 'hydro-starters'});
    const fresh = docked && !byId('hydro-log').childElementCount;
    for (const text of fresh ? questions.slice(0, 4) : questions) {
      const button = Object.assign(document.createElement('button'), {type: 'button', textContent: text});
      button.addEventListener('click', () => { void ask(text); byId('hydro-input').focus(); });
      list.append(button);
    }
    byId(fresh ? 'start-questions' : 'hydro-log').append(list);
  }

  function showKeyState({active, own, provider}) {
    if (support) {
      byId('hydro-key-form').hidden = byId('hydro-key-note').hidden = true;
      byId('hydro-forget').hidden = !own;
      return;
    }
    byId('hydro-mode').textContent = !active ? 'No AI key' : !own && provider === 'Own server' ? 'AI on our own server' : 'AI with your key';
    if (active) byId('hydro-key-form').hidden = byId('hydro-key-note').hidden = true;
    void models.keyChanged(active ? provider : null);
    byId('hydro-forget').hidden = !own;
  }

  async function ask(message) {
    if (waiting) return;
    waiting = true;
    const send = byId('hydro-form').querySelector('button');
    send.disabled = true;
    byId('hydro-starters')?.remove();
    byId('hydro-key-status').textContent = '';
    bubble('user', message).dataset.keep = ''; // Never translate what a person typed.
    const item = bubble('hydro', 'Searching the scenarios…');
    if (support) byId('support-engine').disabled = true;
    try {
      const payload = {message, history: turns.slice(-MAX_TURNS), language: window.HydroShieldLang.current()};
      if (!support && models.current()) payload.model = models.current();
      const local = support && await support.ask(payload, item);
      const reply = local ? local.reply : await window.HydroShieldAgentReview.call('hydro/chat', 'POST', payload);
      item.firstChild.textContent = reply.notice ? `${reply.notice}\n\n${reply.answer}` : reply.answer;
      showSources(item, reply.sources);
      item.append(Object.assign(document.createElement('small'), {textContent: madeBy(reply)}));
      models.used(reply.usage);
      showTeam(item, reply.team);
      if (local) await local.render();
      if (reply.suggestions.length) showQuestions(reply.suggestions);
      turns.push({role: 'user', text: message}, {role: 'hydro', text: reply.answer.slice(0, MAX_TURN)});
    } catch (error) {
      item.firstChild.textContent = error.message;
    } finally {
      waiting = false;
      send.disabled = false;
      if (support) {
        byId('support-engine').disabled = false;
        byId('hydro-log').scrollTop = byId('hydro-log').scrollHeight;
      }
      else item.scrollIntoView({block: 'nearest'});
    }
  }

  function welcome() {
    if (!docked) bubble('hydro', support ? 'Ask about a demo signal or policy. Choose LangGraph or Google ADK to preview a case with the support team.' : 'Ask me about the water scenarios: the demo policies, the water-quality readings and the cases. I answer from them and show which one I used. I can also quote UN background, public readings or your earlier decisions. Those are always labelled.');
    showQuestions(support ? ['River rising fast', 'Suspected contamination', 'Pollution at outfall', 'What is the alert escalation policy?'] :
      roleQuestions[role] ?? roleQuestions.everyone);
    void window.HydroShieldAgentReview.load();
    if (!support) void loadRoles();
  }

  async function loadRoles() {
    try {
      const status = await window.HydroShieldAgentReview.call('hydro/status');
      roleQuestions = {...roleQuestions, ...status.role_questions};
      if (byId('hydro-starters')) showQuestions(roleQuestions[role]);
    } catch {
      // The starter questions stay. Sending a question shows the service error.
    }
  }

  // The chat moves into the Get started page and back out, so there is one conversation and one key.
  function dock() {
    const here = !byId('start').hidden;
    if (here === docked) return;
    docked = here;
    const panel = byId('hydro-panel');
    panel.classList.toggle('docked', docked);
    panel.setAttribute('role', docked ? 'region' : 'dialog');
    if (docked) byId('start-chat').append(panel);
    else document.body.append(panel);
    panel.hidden = !docked;
    byId('hydro-bubble').hidden = docked;
    byId('hydro-bubble').setAttribute('aria-expanded', String(docked));
    models.close();
    if (byId('hydro-log').childElementCount) return;
    byId('hydro-starters')?.remove();
    if (docked) welcome();
  }

  function restart() {
    if (waiting) return;
    turns.length = 0;
    byId('hydro-log').replaceChildren();
    byId('hydro-starters')?.remove();
    models.reset();
    welcome();
    byId('hydro-input').focus();
  }

  function toggle(open) {
    if (docked) {
      if (open) byId('hydro-input').focus();
      return;
    }
    byId('hydro-panel').hidden = !open;
    byId('hydro-bubble').hidden = open;
    byId('hydro-bubble').setAttribute('aria-expanded', String(open));
    if (open && !byId('hydro-log').childElementCount) welcome();
    byId(open ? 'hydro-input' : 'hydro-bubble').focus();
  }

  window.HydroShieldRoles.watch((current) => {
    role = current.id;
    if (byId('hydro-starters') && roleQuestions[role]) showQuestions(roleQuestions[role]);
  });
  byId('hydro-bubble').addEventListener('click', () => toggle(true));
  byId('hydro-close').addEventListener('click', () => toggle(false));
  byId('hydro-panel').addEventListener('keydown', (event) => {
    if (event.key === 'Escape') toggle(false);
  });
  byId('hydro-input').addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    byId('hydro-form').requestSubmit();
  });
  byId('hydro-new').addEventListener('click', restart);
  models.onRestart(restart);
  new MutationObserver(dock).observe(byId('start'), {attributes: true, attributeFilter: ['hidden']});
  support?.bind((message) => {
    toggle(true);
    if (!waiting) void ask(message);
  });
  window.HydroShieldAgentReview.watchKey(showKeyState);
  byId('hydro-key-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const key = byId('hydro-key').value.trim();
    const button = event.currentTarget.querySelector('button');
    byId('hydro-key').value = '';
    byId('hydro-key-status').textContent = 'Checking the key…';
    button.disabled = true;
    try {
      const provider = await window.HydroShieldAgentReview.useKey(key);
      byId('hydro-key-status').textContent = `${provider} key accepted. Ask a question.`;
      byId('hydro-input').focus();
    } catch (error) {
      byId('hydro-key-status').textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  byId('hydro-forget').addEventListener('click', () => {
    window.HydroShieldAgentReview.forgetKey()
      .then(() => { byId('hydro-key-status').textContent = 'Key removed.'; })
      .catch((error) => { byId('hydro-key-status').textContent = error.message; });
  });
  byId('hydro-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const message = byId('hydro-input').value.trim();
    if (!message || waiting) return;
    byId('hydro-input').value = '';
    void ask(message);
  });
})();
