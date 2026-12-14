(() => {
  const byId = (id) => document.getElementById(id);
  const cards = [
    {
      prefix: 'agent-contract',
      title: 'Research evidence service',
      path: '/.well-known/agent-card.json',
      unavailable: 'Start the integrated HydroShield server with --edge-api to check this card.',
    },
    {
      prefix: 'routing-contract',
      title: 'Synthetic routing reviewer',
      path: '/demo/routing-review/a2a/.well-known/agent-card.json',
      unavailable: 'Open the local HydroShield demo to check this card.',
    },
  ];
  let loading = false;

  function fields(prefix) {
    return Object.fromEntries(['name', 'description', 'state', 'interface', 'skills', 'json', 'checked'].map(
      (name) => [name, byId(prefix + '-' + name)],
    ));
  }

  function clear(panel, title, message, label, tone) {
    panel.name.textContent = title;
    panel.description.textContent = message;
    panel.state.textContent = label;
    panel.state.className = 'pill ' + tone;
    panel.interface.replaceChildren();
    panel.skills.replaceChildren();
    panel.checked.textContent = '';
    panel.checked.removeAttribute('datetime');
    panel.interface.hidden = panel.skills.hidden = panel.checked.hidden = panel.json.hidden = true;
  }

  function authentication(card) {
    if (!card.securityRequirements?.length) return 'Local access';
    return Object.entries(card.securitySchemes || {}).map(([name, scheme]) => {
      if (scheme.httpAuthSecurityScheme?.scheme?.toLowerCase() === 'bearer') return 'Bearer token';
      if (scheme.apiKeySecurityScheme?.location === 'cookie') return 'Demo browser session';
      return name;
    }).join(', ') || 'See card';
  }

  function render(panel, card) {
    const endpoint = card?.supportedInterfaces?.find((entry) => entry.protocolBinding === 'HTTP+JSON');
    const modesAreValid = ['defaultInputModes', 'defaultOutputModes'].every((key) =>
      Array.isArray(card?.[key]) && card[key].length && card[key].every((value) => typeof value === 'string')
    );
    if (typeof card?.name !== 'string' ||
        typeof card.description !== 'string' ||
        typeof endpoint?.url !== 'string' ||
        endpoint.protocolVersion !== '1.0' ||
        new URL(endpoint.url).origin !== location.origin ||
        !modesAreValid ||
        !Array.isArray(card.skills) || card.skills.length === 0 ||
        !card.skills.every((skill) => typeof skill.id === 'string' && typeof skill.name === 'string' &&
          typeof skill.description === 'string')) {
      throw new Error('Invalid local agent card');
    }

    panel.name.textContent = card.name;
    panel.description.textContent = card.description;
    const rows = [
      ['Protocol', 'A2A ' + endpoint.protocolVersion + ' · ' + endpoint.protocolBinding],
      ['Endpoint', endpoint.url],
      ['Input and output', card.defaultInputModes.join(', ') + ' → ' + card.defaultOutputModes.join(', ')],
      ['Authentication', authentication(card)],
    ];
    panel.interface.replaceChildren(...rows.map(([label, value]) => {
      const row = document.createElement('div');
      const term = document.createElement('dt');
      const detail = document.createElement('dd');
      term.textContent = label;
      detail.textContent = value;
      row.append(term, detail);
      return row;
    }));

    panel.skills.replaceChildren(...card.skills.map((skill) => {
      const item = document.createElement('li');
      const title = document.createElement('strong');
      const id = document.createElement('code');
      const description = document.createElement('p');
      title.textContent = skill.name;
      id.textContent = skill.id;
      description.textContent = skill.description;
      item.append(title, id, description);
      return item;
    }));

    const now = new Date();
    panel.checked.dateTime = now.toISOString();
    panel.checked.textContent = 'Checked ' + panel.checked.dateTime.slice(0, 16).replace('T', ' ') + ' UTC';
    panel.state.textContent = 'Published';
    panel.state.className = 'pill teal';
    panel.interface.hidden = panel.skills.hidden = panel.checked.hidden = panel.json.hidden = false;
  }

  async function loadCard({prefix, title, path, unavailable}) {
    const panel = fields(prefix);
    clear(panel, title, 'Checking the local agent card.', 'Checking', 'neutral');
    try {
      if (!['http:', 'https:'].includes(location.protocol)) {
        throw new Error('Local HTTP server required');
      }
      const response = await fetch(path, {
        cache: 'no-store', signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error('Agent card unavailable');
      render(panel, await response.json());
    } catch {
      clear(panel, title, unavailable, 'Unavailable', 'amber');
    }
  }

  async function load() {
    if (loading) return;
    loading = true;
    const refresh = byId('agent-contract-refresh');
    refresh.disabled = true;
    try {
      await Promise.all(cards.map(loadCard));
    } finally {
      refresh.disabled = loading = false;
    }
  }

  byId('agent-contract-refresh').addEventListener('click', load);
  window.HydroShieldAgentContract = {load};
})();
