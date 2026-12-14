import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Script} from 'node:vm';

const root = new URL('../demo/', import.meta.url);
const page = readFileSync(new URL('index.html', root), 'utf8');

test('each static script is present and parses', () => {
  const scripts = [...page.matchAll(/<script\b[^>]* src="([^"]+)"/g)];
  assert.ok(scripts.length > 0);
  for (const [,src] of scripts) {
    const url = new URL(src,root);
    assert.ok(url.href.startsWith(root.href));
    new Script(readFileSync(url,'utf8'), {filename:src});
  }
});

test('the built-in navigation has local destinations', () => {
  const views = new Set([...page.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]));
  const targets = [...page.matchAll(/data-nav="([^"]+)"/g)];
  assert.ok(targets.length > 5);
  for(const [,id] of targets) assert.ok(views.has(id),id);
});
