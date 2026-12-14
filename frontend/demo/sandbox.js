function createDemoSandbox() {
  const evidence = HYDROSHIELD_DEMO_EVIDENCE;
  const {sentinel_1: radar, sentinel_2: optical, imerg} = evidence;
  const layers = [
    {id: 'sentinel-1', name: 'Sentinel-1 RTC', ...radar},
    {id: 'sentinel-2', name: 'Sentinel-2 L2A', ...optical,
      excluded_pixels: optical.input_pixels - optical.valid_pixels},
  ];
  if (imerg) layers.push({id: 'gpm-imerg', name: 'GPM IMERG V07', ...imerg});
  const scopes = new Set(['evidence:read', 'system:read']);
  const keys = new Map();
  const recent = [];
  const byStatus = new Map();
  let total = 0;

  const routes = new Map([
    ['/demo/v1/evidence', {
      scope: 'evidence:read',
      body: {
        mode: 'LOCAL_REPLAY',
        case_id: evidence.case_id,
        area: {
          id: evidence.case_id.split('.')[0], label: 'Itajaí / Blumenau',
          jurisdiction: evidence.jurisdiction, basin_id: evidence.basin_id,
          bounds_wgs84: evidence.bounds_wgs84, study_window_utc: evidence.observation_window_utc,
        },
        coverage: {present_layers: layers.length, required_layers: 3,
          missing_layers: imerg ? [] : ['NASA_GPM_IMERG_PIXELS']},
        layers,
        review: {
          walkthrough: 'NON_STATISTICAL_WALKTHROUGH',
          disposition: evidence.next_decision, human_review: evidence.human_review,
          operator_outcomes_measured: evidence.operator_outcomes_measured,
          co_temporal_event_validation: evidence.event_validated,
          external_state_changed: false,
        },
        receipt: evidence,
      },
    }],
    ['/demo/v1/provenance', {
      scope: 'evidence:read',
      body: {
        mode: 'LOCAL_REPLAY',
        case_id: evidence.case_id,
        manifest_sha256: evidence.manifest_sha256,
        sources: [
          {layer: 'sentinel-1', provider: 'Copernicus', item: radar.item},
          {layer: 'sentinel-2', provider: 'Copernicus', item: optical.item},
          ...(imerg ? [{layer: 'gpm-imerg', provider: 'NASA GES DISC', doi: imerg.source_doi}] : []),
        ],
        claim_ceiling: evidence.claim_ceiling,
        cleaning_receipt_sha256: evidence.cleaning_receipt_sha256,
        unverified: ['Independent scene review', 'Co-temporal event validation', 'Operational outcomes'],
      },
    }],
    ['/v1/system/status', {
      scope: 'system:read',
      body: {
        mode: 'LOCAL_REPLAY',
        service_status: 'NOT_READY',
        analysis_enabled: false,
        release_id: null,
        authorization_configured: false,
        governed_writes_enabled: false,
        blockers: ['TRAINING_HOLD', 'AUTHORIZED_PILOT_REQUIRED'],
        release_scope: 'PUBLIC_RESEARCH_DEMO',
      },
    }],
  ]);

  function hex(bytes) {
    return Array.from(globalThis.crypto.getRandomValues(new Uint8Array(bytes)),
      (byte) => byte.toString(16).padStart(2, '0')).join('');
  }

  function createKey(name, scope) {
    const label = typeof name === 'string' ? name.trim() : '';
    if (!label || label.length > 60) {
      throw new RangeError('Enter a key name of 1–60 characters.');
    }
    if (!scopes.has(scope)) {
      throw new RangeError('Select a supported read-only scope.');
    }
    const id = hex(16);
    const token = `hsh_demo_${hex(24)}`;
    const metadata = {id, prefix: token.slice(0, 17), name: label, scope, revoked: false};
    keys.set(id, metadata);
    return {...metadata, token};
  }

  function revokeKey(id) {
    const key = keys.get(id);
    if (!key) return false;
    key.revoked = true;
    return true;
  }

  function listKeys() {
    return Array.from(keys.values(), (key) => ({...key})).reverse();
  }

  function execute(endpoint, keyId) {
    const started = performance.now();
    const path = typeof endpoint === 'string' ? endpoint.trim().replace(/^GET\s+/, '') : '';
    const route = routes.get(path);
    const key = keys.get(keyId);
    let status;
    let body;

    if (!route) {
      status = 404;
      body = {error: 'route_not_found', message: 'Choose a route from the read-only demo allowlist.'};
    } else if (!key || key.revoked) {
      status = 401;
      body = {error: 'credential_required', message: 'Select an active demo key.'};
    } else if (key.scope !== route.scope) {
      status = 403;
      body = {error: 'scope_denied', required_scope: route.scope};
    } else {
      status = 200;
      body = JSON.parse(JSON.stringify(route.body));
    }

    const record = {
      method: 'GET', endpoint: route ? path : '(unknown route)', status,
      durationMs: Number((performance.now() - started).toFixed(2)),
    };
    total += 1;
    byStatus.set(status, (byStatus.get(status) || 0) + 1);
    recent.unshift(record);
    if (recent.length > 25) recent.pop();
    return {...record, body};
  }

  function getUsage() {
    return {total, byStatus: Object.fromEntries(byStatus), recent: recent.map((record) => ({...record}))};
  }

  return {createKey, revokeKey, listKeys, execute, getUsage};
}
