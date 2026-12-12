// Run the same entry point as the app. Only timers, the local HTTP bridge and
// SSE are simulated. Layout, WebKit and graphics are checked separately.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { setImmediate as settle } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
import { JSDOM } from 'jsdom';

const root = fileURLToPath(new URL('../frontend/src/', import.meta.url));
const html = await readFile(root + 'index.html', 'utf8');
const bundle = await build({
  entryPoints: [root + 'colony.js'], bundle: true, format: 'iife', target: 'safari16', write: false,
});
const agents = ['workbuddy', 'claude', 'codex', 'antigravity'];
function snapshot(installed = false) {
  const state = { _meta: { bundle_stable: true, home: '/example', revision: 'test-rev' } };
  for (const agent of agents) {
    state[agent] = {
      configured: { installed, any_installed: installed, detected: true, path: '/example/.' + agent + '/settings.json' },
      events_received: 0, last_event_age_ms: null,
    };
  }
  return state;
}

function panel(t, prefs) {
  const { window } = new JSDOM(html, { url: 'http://127.0.0.1:12345/', runScripts: 'outside-only' });
  t.after(() => window.close());
  const requests = [];
  const polls = new Map();
  const timers = new Map();
  let stream;
  window.__SAVED_PREFS__ = prefs;
  window.requestAnimationFrame = () => 1;
  window.HTMLCanvasElement.prototype.getContext = () => null;
  window.EventSource = class { constructor() { stream = this; } };
  window.setInterval = (fn, ms) => { polls.set(fn, ms); return fn; };
  window.clearInterval = (id) => polls.delete(id);
  window.setTimeout = (fn, ms) => { timers.set(fn, ms); return fn; };
  window.clearTimeout = (id) => timers.delete(id);
  window.fetch = (url, { signal, body } = {}) => new Promise((resolve, reject) => {
    requests.push({
      url, body: body && JSON.parse(body), signal, reject,
      reply: (result, status = 200) => resolve({ ok: status === 200, status, json: async () => result }),
    });
  });
  window.eval(bundle.outputFiles[0].text);
  const find = (selector) => window.document.querySelector(selector);
  const primary = () => find('.conn-btn:not(.conn-btn-ghost)');
  const click = (selector) => find(selector).click();
  const poll = () => { for (const [fn, ms] of polls) if (ms === 2000) fn(); };
  const expire = () => { for (const [fn, ms] of [...timers]) if (ms >= 3000) { timers.delete(fn); fn(); } };
  const reply = async (...args) => { requests.at(-1).reply(...args); await settle(); };
  click('#toggle-conn');
  return { window, requests, stream, find, primary, click, poll, expire, reply };
}

test('loading, inaccessible and malformed status cannot authorize configuration changes', async (t) => {
  const p = panel(t);
  assert.ok(p.find('#conn-uninstall').disabled);
  await p.reply({}, 500);
  assert.ok(p.primary().disabled);
  assert.ok(p.find('#conn-uninstall').disabled);
  p.poll();
  await p.reply({ _meta: { bundle_stable: true } });
  assert.ok(p.primary().disabled);
  p.poll();
  await p.reply(snapshot());
  assert.ok(!p.primary().disabled);
  p.poll();
  p.requests.at(-1).reject(new Error('network down'));
  await settle();
  assert.ok(p.primary().disabled);
  assert.doesNotMatch(p.find('#conn-list').textContent, /未配置|已配置/);
  assert.match(p.find('#conn-note').textContent, /重试/);
});

test('a double click cannot uninstall, explicit confirmation sends a single request', async (t) => {
  const p = panel(t);
  await p.reply(snapshot(true));
  p.click('#conn-uninstall');
  p.click('#conn-uninstall');
  assert.equal(p.requests.length, 1);
  p.click('#conn-cancel');
  p.click('#conn-uninstall');
  p.click('#conn-confirm');
  p.click('#conn-confirm');
  assert.equal(p.requests.length, 2);
  assert.equal(p.requests[1].url, '/admin/uninstall');
  assert.deepEqual(p.requests[1].body, { confirm: true, revision: 'test-rev' });
  await p.reply({});
  assert.ok(p.primary().disabled);
  await p.reply(snapshot());
  assert.match(p.find('#conn-note').textContent, /已卸载/);
});

test('creating a missing directory needs consent and expires when closing or timing out', async (t) => {
  const p = panel(t);
  const data = snapshot();
  data.workbuddy.configured.detected = false;
  await p.reply(data);
  p.primary().click();
  assert.equal(p.requests.length, 1);
  assert.match(p.find('#conn-note').textContent, /~\/\.workbuddy/);
  p.expire();
  assert.ok(p.find('#conn-confirm').hidden);
  p.primary().click();
  p.click('#close-conn');
  p.click('#toggle-conn');
  await p.reply(data);
  assert.ok(p.find('#conn-confirm').hidden);
  p.primary().click();
  p.click('#conn-confirm');
  assert.equal(p.requests.length, 3);
  assert.equal(p.requests.at(-1).url, '/admin/connect');
  assert.deepEqual(p.requests.at(-1).body, { revision: 'test-rev', agent: 'workbuddy', confirm_missing: true });
});

test('preview from a DMG is read-only for existing and new connections', async (t) => {
  const p = panel(t);
  const data = snapshot(true);
  data._meta = { revision: 'test-rev', bundle_stable: false, bundle_warning: 'DMG' };
  data.claude.configured = snapshot().claude.configured;
  await p.reply(data);
  assert.ok(p.primary().disabled);
  assert.ok(p.find('#conn-uninstall').disabled);
  assert.ok(!p.find('.conn-btn:enabled'));
});

test('a late poll cannot overwrite a successful change or a reopened panel', async (t) => {
  const p = panel(t);
  await p.reply(snapshot());
  p.poll();
  const stale = p.requests.at(-1);
  p.poll();
  assert.equal(p.requests.length, 2);
  p.primary().click();
  assert.equal(p.requests.at(-1).url, '/admin/connect');
  assert.deepEqual(p.requests.at(-1).body, { revision: 'test-rev', agent: 'workbuddy' });
  p.poll();
  assert.equal(p.requests.length, 3);
  await p.reply({ changed: true });
  await p.reply(snapshot(true));
  stale.reply(snapshot());
  await settle();
  assert.equal(p.primary().textContent, '断开');
  p.poll();
  const oldPanel = p.requests.at(-1);
  p.click('#close-conn');
  p.click('#toggle-conn');
  await p.reply(snapshot());
  oldPanel.reply(snapshot(true));
  await settle();
  assert.equal(p.primary().textContent, '连接');
});

test('a stalled request must time out and refresh status before enabling another action', async (t) => {
  const p = panel(t);
  const stalled = p.requests[0];
  stalled.signal.addEventListener('abort', () => stalled.reject(new Error('aborted')));
  p.expire();
  await settle();
  assert.ok(p.primary().disabled);
  p.poll();
  await p.reply(snapshot(true));
  p.primary().click();
  const write = p.requests.at(-1);
  write.signal.addEventListener('abort', () => write.reject(new Error('aborted')));
  p.expire();
  await settle();
  assert.equal(p.requests.at(-1).url, '/admin/status');
  assert.ok(p.primary().disabled);
  await p.reply(snapshot());
  assert.ok(!p.primary().disabled);
  assert.match(p.find('#conn-note').textContent, /超时/);
});

test('Ask needs an answer, a disconnected stream cannot keep showing stale requests', (t) => {
  const p = panel(t);
  p.stream.onmessage({ data: JSON.stringify({ agents: { workbuddy: { state: 'waiting', tool: 'Ask' } } }) });
  assert.match(p.find('.bubble').textContent, /等你回答/);
  p.stream.onerror();
  assert.equal(p.find('.pet').dataset.state, 'idle');
  assert.doesNotMatch(p.find('.bubble').textContent, /等你/);
  assert.doesNotThrow(() => p.stream.onmessage({ data: 'not json' }));
});

test('malformed preferences cannot crash startup or stack pets on one fallback point', (t) => {
  const invalid = { color: ['#bbbbbb'], mat: 'constructor', defId: '__proto__', x: null, y: 'bad' };
  const p = panel(t, { agents: Object.fromEntries(agents.map((id) => [id, invalid])) });
  const pets = [...p.window.document.querySelectorAll('.pet')];
  assert.equal(pets.length, 4);
  assert.equal(new Set(pets.map((item) => item.style.transform)).size, 4);
  assert.equal(p.find('.figure').getAttribute('aria-label'), 'Cat');
});

test('a changed target, loss of focus or Escape cancels pending confirmation', async (t) => {
  const p = panel(t);
  await p.reply(snapshot(true));
  p.click('#conn-uninstall');
  p.window.dispatchEvent(new p.window.Event('blur'));
  assert.ok(p.find('#conn-confirm').hidden);
  p.click('#conn-uninstall');
  p.window.dispatchEvent(new p.window.KeyboardEvent('keydown', { key: 'Escape' }));
  assert.ok(p.find('#conn-confirm').hidden);
  p.click('#conn-uninstall');
  p.poll();
  const data = snapshot(true);
  data.codex.configured.path = '/different/hooks.json';
  await p.reply(data);
  p.click('#conn-confirm');
  assert.equal(p.requests.length, 2);
  assert.ok(p.find('#conn-confirm').hidden);
  assert.match(p.find('#conn-note').textContent, /已取消/);
});

test('a disabled or malformed config does not hide the recoverable ones', async (t) => {
  const p = panel(t);
  const data = snapshot();
  Object.assign(data.workbuddy.configured, { disabled_by_config: true, warnings: ['disableAllHooks'] });
  Object.assign(data.claude.configured, { error: '无法读取', detected: false, path: '' });
  Object.assign(data.antigravity.configured, { any_installed: true, partial: true, error: '入口不可用', repairable: true });
  await p.reply(data);
  assert.ok(p.primary().disabled);
  assert.match(p.find('.conn-row').textContent, /disableAllHooks/);
  const claude = p.find('[data-agent=claude].conn-row');
  assert.ok(claude.querySelector('button').disabled);
  assert.match(claude.textContent, /无法读取/);
  assert.ok(!p.find('[data-agent=codex].conn-row button').disabled);
  const repair = p.find('[data-agent=antigravity].conn-row .conn-btn:not(.conn-btn-ghost)');
  assert.equal(repair.textContent, '修复接入');
  repair.click();
  assert.equal(p.requests.at(-1).url, '/admin/connect');
  await p.reply({ changed: false });
  await p.reply(data);
  assert.equal(p.find('#conn-note').dataset.kind, 'warn');
});

test('an unchanged poll preserves keyboard focus and zero events tell the user how to test', async (t) => {
  const p = panel(t);
  await p.reply(snapshot(true));
  const btn = p.primary();
  btn.focus();
  p.poll();
  await p.reply(snapshot(true));
  assert.equal(p.window.document.activeElement, btn);
  assert.match(p.find('[data-agent=codex].conn-row .conn-age').textContent, /\/hooks/);
  assert.match(p.find('.conn-age').textContent, /新开会话/);
});

test('disconnect leaves historical counts distinguishable from a working connection', async (t) => {
  const p = panel(t);
  await p.reply(snapshot(true));
  p.primary().click();
  assert.equal(p.requests.at(-1).url, '/admin/disconnect');
  await p.reply({ changed: true });
  const data = snapshot();
  data.workbuddy.events_received = 7;
  await p.reply(data);
  const badge = p.find('.conn-row .conn-badge:last-child');
  assert.match(badge.textContent, /历史 7 次/);
  assert.equal(badge.dataset.on, 'false');
});

test('reopening during a write must not race a status read against it', async (t) => {
  const p = panel(t);
  await p.reply(snapshot());
  p.primary().click();
  p.click('#close-conn');
  p.click('#toggle-conn');
  p.poll();
  assert.equal(p.requests.length, 2);
  assert.ok(p.primary().disabled);
  await p.reply({ error: '配置已被外部修改' }, 409);
  await p.reply(snapshot());
  assert.match(p.find('#conn-note').textContent, /外部修改/);
  assert.equal(p.primary().textContent, '连接');
});

test('a fast second pointer click cannot reverse a completed connection', async (t) => {
  const p = panel(t);
  await p.reply(snapshot());
  const press = () => p.primary().dispatchEvent(new p.window.MouseEvent('click', { bubbles: true, detail: 1 }));
  press();
  await p.reply({ changed: true });
  await p.reply(snapshot(true));
  assert.equal(p.primary().textContent, '断开');
  press(); // A replacement button can start a new click count even at the same coordinates.
  assert.equal(p.requests.length, 3);
  p.primary().click(); // A separate keyboard activation should still work.
  assert.equal(p.requests.at(-1).url, '/admin/disconnect');
});

test('an external configuration change removes a superseded success message', async (t) => {
  const p = panel(t);
  await p.reply(snapshot());
  p.primary().click();
  await p.reply({ changed: true });
  await p.reply(snapshot(true));
  assert.equal(p.find('#conn-note').dataset.kind, 'ok');
  p.poll();
  await p.reply(snapshot());
  assert.notEqual(p.find('#conn-note').dataset.kind, 'ok');
});

test('a reconnect needs fresh events before the previous count lights up again', async (t) => {
  const p = panel(t);
  const data = snapshot();
  data.workbuddy.events_received = 11;
  await p.reply(data);
  p.primary().click();
  await p.reply({ changed: true });
  data.workbuddy.configured = snapshot(true).workbuddy.configured;
  await p.reply(data);
  assert.match(p.find('.conn-badge:last-child').textContent, /历史/);
  assert.match(p.find('.conn-age').textContent, /新开会话/);
  p.poll();
  await p.reply({ ...data, workbuddy: { ...data.workbuddy, events_received: 12 } });
  assert.equal(p.find('.conn-badge:last-child').dataset.on, 'true');
});

test('a detected secondary target does not waive primary directory confirmation', async (t) => {
  const p = panel(t);
  const state = snapshot();
  state.antigravity.configured.needs_directory = true;
  await p.reply(state);
  p.click('.conn-row[data-agent="antigravity"] .conn-btn');
  assert.equal(p.requests.length, 1);
  assert.equal(p.find('#conn-confirm').hidden, false);
  state._meta.revision = 'paths-changed';
  p.poll();
  await p.reply(state);
  assert.equal(p.find('#conn-confirm').hidden, true);
  assert.match(p.find('#conn-note').textContent, /变化/);
});
