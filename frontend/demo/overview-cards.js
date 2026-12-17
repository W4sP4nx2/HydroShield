'use strict';

// The row of small cards on Overview. Each has a label, one value and one status. The figures come from the agent service or from a saved result file.
window.HydroShieldOverviewCards = (() => {
  const PROVIDERS = ['OpenRouter', 'Gemini', 'Groq'];
  const byId = (id) => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };

  function show(id, {value, status, tone, details}) {
    byId(`card-${id}`).textContent = value;
    const chip = byId(`card-${id}-status`);
    chip.textContent = status;
    chip.className = `pill ${tone}`;
    byId(`card-${id}-details`).replaceChildren(...details.map((textContent) => make('p', {textContent})));
  }

  const unknown = (id) => show(id, {value: '–', status: 'Not available', tone: 'neutral', details: ['The agent service did not answer.']});

  // How far the real AI test got for each provider. scripts/ai_matrix.py writes the file.
  function showTest() {
    const {cases, providers} = AI_TEST_RECEIPT;
    const best = [...providers].sort((a, b) => b.finished - a.finished)[0];
    const finished = best?.finished ?? 0;
    show('test', {
      value: `${finished} of ${cases}`,
      status: finished === cases ? 'Finished' : 'Not finished', tone: finished === cases ? 'teal' : 'amber',
      details: [...PROVIDERS.map((name) => {
        const found = providers.find((item) => item.provider === name);
        return found ? `${name}: ${found.finished} of ${cases} cases, ${found.date}.${found.limited ? ' It stopped at the provider’s limit.' : ''}` : `${name}: not tested yet.`;
      }), 'It shows that the path works with a real model. It does not measure how good the AI is.'],
    });
  }

  async function showService() {
    const {call} = window.HydroShieldAgentReview;
    try {
      const [state, info] = await Promise.all([call('state'), call('overview')]);
      const scenes = state.satellite.scenes.length;
      show('holds', {value: `${info.holds_open} of ${state.cases.length + scenes}`, status: info.holds_open ? 'On hold' : 'None on hold', tone: info.holds_open ? 'amber' : 'teal',
        details: [`Synthetic cases: ${state.cases.length}. Satellite scenes for research: ${scenes}.`, 'No role and no AI can release a hold.']});
      show('waiting', {value: String(info.decisions_waiting), status: info.decisions_waiting ? 'A person decides' : 'Nothing waiting', tone: info.decisions_waiting ? 'amber' : 'teal',
        details: ['Cases where the agents have finished and nobody has decided.', 'The bell shows one item for each case: Decide now, Review or For information.']});
      show('engine', {value: 'LangGraph', status: state.engines.langgraph ? 'Running' : 'Not available', tone: state.engines.langgraph ? 'teal' : 'amber',
        details: ['LangGraph, with LangChain tool-calling agents.', state.engines.adk ? 'Google ADK is the second engine. Switch under Agentic actions.' : 'Google ADK is not installed here.',
          info.key.set ? `AI key: ${state.provider ?? 'set'}.` : 'No AI key is set, so the fixed rules decide.', 'Bring your own key from OpenRouter, Gemini or Groq.',
          info.records ? 'Records: Redis, shared by this site.' : info.hosted ? 'Records: kept in memory.' : 'Records: SQLite on this computer.']});
    } catch {
      for (const id of ['holds', 'waiting', 'engine']) unknown(id);
    }
  }

  function showPilot() {
    const {baseline, pilot} = WATER_PILOT_SCENARIOS.matched.comparison;
    const rate = ({review_burden: {false_review_count: count, station_days: days}}) => count / days;
    const {acknowledgement: {median_acknowledgement_minutes: median, acknowledged_cases: inTime, mature_cases: all}, review_burden: burden} = pilot;
    show('time', {value: `${median} min`, status: `${inTime} of ${all} in time`, tone: inTime === all ? 'teal' : 'amber',
      details: ["Median from the first qualifying warning to an operator's acknowledgement.", `Baseline: ${baseline.acknowledgement.acknowledged_cases} of ${all} in time.`]});
    const worse = rate(pilot) > rate(baseline);
    show('false', {value: rate(pilot).toFixed(2), status: worse ? 'Above baseline' : 'Not above baseline', tone: worse ? 'amber' : 'teal',
      details: [`False reviews: ${burden.false_review_count} in ${burden.station_days} days. Baseline: ${rate(baseline).toFixed(2)}.`]});
  }

  function load() {
    showPilot();
    showTest();
    if (['http:', 'https:'].includes(location.protocol)) void showService();
    else for (const id of ['holds', 'waiting', 'engine']) unknown(id);
  }

  const view = byId('indicators');
  new MutationObserver(() => { if (!view.hidden) load(); }).observe(view, {attributes: true, attributeFilter: ['hidden']});
  window.HydroShieldRoles.watch(() => { if (!view.hidden) load(); });
  load();
  return {load};
})();
