'use strict';

window.HydroShieldPluginCatalog = (() => {
  const {entries, checked} = window.HydroShieldRegistry;
  const apis = [
    {
      topic: 'flood', name: 'River levels', kind: 'Synthetic case',
      description: 'Read the river gauge history behind a flood review.',
      path: '/agents/api/duty/FLOOD-01', view: 'flood', action: 'Open flood review',
      keywords: 'river gauge flood stage flood-01',
    },
    {
      topic: 'water', name: 'Intake turbidity', kind: 'Synthetic cases',
      description: 'Compare a turbidity spike with a missing sensor reading.',
      path: '/demo/intake/state', view: 'indicators', action: 'Open intake cases',
      keywords: 'drinking water quality raw intake turbidity lab sensor ntu',
    },
    {
      topic: 'satellite', name: 'Satellite scenes', kind: 'Research only',
      description: 'List the sample scenes available for water mapping.',
      path: '/agents/api/state', view: 'evidence', action: 'Open satellite research',
      keywords: 'earth observation imagery remote sensing satellite segformer',
    },
  ];
  const directory = [
    {
      ...entries.earthdata, topic: 'satellite', key: 'earthdata', name: 'Earthdata', kind: 'NASA',
      description: 'Find Earth science datasets and satellite observations.',
      keywords: 'imagery cmr earth observation',
    },
    {
      ...entries.discharge, topic: 'flood', key: 'discharge', name: 'Open-Meteo Flood', kind: 'HydroShield',
      description: 'Read a river discharge forecast from Open-Meteo.',
      keywords: 'climate river flow forecast',
    },
    {
      ...entries.samples, topic: 'water', key: 'samples', name: 'Water Quality Portal', kind: 'HydroShield',
      description: 'Count US turbidity results in the Water Quality Portal.',
      keywords: 'water quality chemistry monitoring samples wqp',
    },
  ];

  function filter(topic, query, order, translate = (value) => value) {
    const terms = query.toLowerCase().trim().split(/\s+/);
    const matches = (item) => {
      if (topic !== 'all' && topic !== item.topic) return false;
      const fields = [item.name, item.kind, item.description, item.topic, item.keywords,
        item.id || item.path, item.path ? 'HydroShield API' : 'MCP'];
      const text = fields.concat(fields.map(translate)).join(' ').toLowerCase();
      return terms.every((word) => text.includes(word));
    };
    const newest = (a, b) => b.published.localeCompare(a.published);
    return {
      apis: apis.filter(matches),
      directory: directory.filter(matches).sort(order === 'recent' ? newest : (a, b) => b.stars - a.stars || newest(a, b)),
    };
  }

  function intakeRow(item) {
    const states = {HELD: 'Evidence hold', QUALIFIED: 'Review required'};
    if (typeof item?.case_id !== 'string' || !/^INTAKE-\d\d$/.test(item.case_id) ||
        typeof item.state !== 'string' || !Object.hasOwn(states, item.state)) return null;
    const slots = item.expected_times;
    if (!Array.isArray(slots) || slots.length !== 2 || !slots.every((s) => typeof s === 'string') ||
        slots[0] >= slots[1] || !Array.isArray(item.records) || !Array.isArray(item.missing_times)) return null;
    const values = slots.map((time) => {
      const id = item.usable_reading_ids_by_time?.[time];
      const matches = item.records.filter((r) => r?.observed_at_utc === time && r.record_id === id);
      if (item.missing_times.includes(time)) return !id && item.state === 'HELD' ? 'Missing' : null;
      const [row] = matches;
      if (id && matches.length === 1 && row.source_kind === 'iot' && row.measurement_name === 'turbidity' &&
          row.quality_status === 'valid' && row.unit === 'NTU' && Number.isFinite(row.value)) return row.value + ' NTU';
      return null;
    });
    if (values.includes(null)) return null;
    return [item.case_id, values.join(' → ') + ' · ' + states[item.state]];
  }

  // Only display expected demo fields. Never echo a whole response, receipt or provider setting.
  function preview(topic, data) {
    if (topic === 'flood' && data?.case_id === 'FLOOD-01') {
      const rows = data.view?.readings;
      if (Array.isArray(rows) && rows.length && rows.every((r) =>
        r?.unit === 'm' && r.measure === 'River level' && Number.isFinite(r.value) &&
        r.quality === 'VALID' && typeof r.at === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(r.at))) {
        return rows.map((r) => [r.at.replace('T', ' ').replace('Z', ' UTC'), r.value.toFixed(2) + ' m']);
      }
    }
    if (topic === 'water' && data?.mode === 'SYNTHETIC_REHEARSAL' && Array.isArray(data.cases)) {
      const rows = data.cases.map(intakeRow);
      return rows.length && rows.every(Boolean) ? rows : null;
    }
    if (topic === 'satellite' && data?.satellite?.status === 'RESEARCH_ONLY') {
      const {scenes} = data.satellite;
      if (Array.isArray(scenes) && scenes.length && scenes.every((id) => typeof id === 'string' && /^SAT-\d\d$/.test(id))) {
        return scenes.map((id) => [id, 'Research only']);
      }
    }
    return null;
  }

  // Fixed local command, no provider credentials or values from the catalog.
  const config = JSON.stringify({mcpServers: {hydroshield: {
    command: 'bash', args: ['-c', 'exec bash "$HOME/Desktop/HydroShield/scripts/run_mcp.sh"'],
    env: {HYDROSHIELD_MCP_ROLE: 'analyst'},
  }}}, null, 2);

  return {checked, config, filter, preview};
})();
