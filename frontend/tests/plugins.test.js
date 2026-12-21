import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

const window = {};
for (const name of ['plugin-registry', 'plugin-catalog']) {
  runInNewContext(readFileSync(new URL('../demo/' + name + '.js', import.meta.url), 'utf8'), {window});
}
const {filter, preview, config} = window.HydroShieldPluginCatalog;
const plain = (value) => JSON.parse(JSON.stringify(value));

test('each topic has a distinct local GET and a sourced MCP listing', () => {
  const {apis, directory} = filter('all', '', 'popular');
  assert.equal(apis.length, 3);
  assert.equal(directory.length, 3);
  for (const topic of ['flood', 'water', 'satellite']) {
    const result = filter(topic, '', 'popular');
    assert.equal(result.apis.length, 1);
    assert.equal(result.directory.length, 1);
  }
  assert.deepEqual(plain(apis.map((a) => a.path)), [
    '/agents/api/duty/FLOOD-01', '/demo/intake/state', '/agents/api/state',
  ]);
  assert.equal(new Set(directory.map((a) => a.id)).size, 3);
  for (const {id, endpoint, stars, published, own} of directory) {
    if (own) { // HydroShield's own MCP server, on this computer only.
      assert.match(id, /^hydroshield\/agents-mcp#\w+$/);
      assert.equal(new URL(endpoint).origin, 'http://127.0.0.1:8791');
    } else {
      assert.match(id, /^io\.github\.[\w-]+\/[\w-]+$/);
      assert.equal(new URL(endpoint).protocol, 'https:');
    }
    assert.ok(Number.isSafeInteger(stars) && stars >= 0);
    assert.match(published, /^\d{4}-\d\d-\d\d$/);
  }
});

test('topic and multiword search intersect, including translations and API paths', () => {
  assert.equal(filter('satellite', '  NASA   dataset ', 'popular').directory.length, 1);
  assert.equal(filter('water', 'NASA', 'popular').directory.length, 0);
  assert.equal(filter('all', '/demo/intake', 'popular').apis.length, 1);
  assert.equal(filter('all', 'turbidez', 'recent', (s) => s === 'Intake turbidity' ? 'Turbidez' : s).apis.length, 1);
  assert.deepEqual(plain(filter('all', '[nothing]', 'popular')), {apis: [], directory: []});
});

test('popular and new rank by the stated fields without reordering the source', () => {
  for (const order of ['popular', 'recent', 'popular']) {
    const rows = filter('all', '', order).directory;
    const values = rows.map((r) => order === 'popular' ? r.stars : Date.parse(r.published));
    assert.deepEqual(plain(values), [...values].sort((a, b) => b - a));
  }
});

test('previews expose only the expected evidence, preserving holds and research limits', () => {
  const sensor = {record_id: 'R1', observed_at_utc: '10:00', source_kind: 'iot', measurement_name: 'turbidity',
    quality_status: 'valid', unit: 'NTU', value: 36};
  const cases = [{case_id: 'INTAKE-02', state: 'HELD', expected_times: ['10:00', '10:05'],
    missing_times: ['10:05'], usable_reading_ids_by_time: {'10:00': 'R1'}, records: [sensor],
    laboratory_result: {value: 18, unit: 'NTU'}}];
  assert.deepEqual(plain(preview('water', {mode: 'SYNTHETIC_REHEARSAL', cases, acknowledgements: {name: 'secret'}})),
    [['INTAKE-02', '36 NTU → Missing · Evidence hold']]);
  for (const records of [[sensor, sensor], [{...sensor, source_kind: 'lab'}], [{...sensor, unit: 'FNU'}]]) {
    assert.equal(preview('water', {mode: 'SYNTHETIC_REHEARSAL', cases: [{...cases[0], records}]}), null);
  }
  assert.equal(preview('water', {mode: 'LIVE', cases}), null);
  assert.equal(preview('water', {mode: 'SYNTHETIC_REHEARSAL', cases: [{...cases[0], state: 'RELEASED'}]}), null);
  const satellite = {status: 'RESEARCH_ONLY', scenes: ['SAT-02']};
  assert.deepEqual(plain(preview('satellite', {satellite})), [['SAT-02', 'Research only']]);
  assert.equal(preview('satellite', {satellite: {...satellite, status: 'UNAVAILABLE'}}), null);
  assert.equal(preview('satellite', {satellite: {...satellite, scenes: ['<img>']}}), null);
  const row = {at: '2026-12-07T02:20:00Z', value: 2.62, unit: 'm', quality: 'VALID', measure: 'River level'};
  const flood = (r) => preview('flood', {case_id: 'FLOOD-01', view: {readings: [r]}});
  assert.deepEqual(plain(flood(row)), [['2026-12-07 02:20:00 UTC', '2.62 m']]);
  for (const invalid of [{value: Infinity}, {unit: 'ft'}, {quality: 'MISSING'}, {at: null}]) {
    assert.equal(flood({...row, ...invalid}), null);
  }
  for (const topic of ['water', 'satellite', 'flood']) assert.equal(preview(topic, null), null);
});

test('desktop setup is a fixed local analyst configuration without a provider key', () => {
  assert.deepEqual(JSON.parse(config), {mcpServers: {hydroshield: {
    command: 'bash', args: ['-c', 'exec bash "$HOME/Desktop/HydroShield/scripts/run_mcp.sh"'],
    env: {HYDROSHIELD_MCP_ROLE: 'analyst'},
  }}});
});
