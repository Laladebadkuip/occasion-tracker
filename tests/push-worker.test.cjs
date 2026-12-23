const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(require('node:path').join(__dirname, '../static/push-sw.js'), 'utf8');
const scope = 'https://laladebadkuip.github.io/occasion-tracker/';

function worker() {
  const listeners = {};
  const shown = [];
  const opened = [];
  const clients = [];
  const context = {
    URL,
    self: {
      registration: {
        scope,
        showNotification: async (title, options) => { shown.push({ title, options }); },
      },
      clients: {
        matchAll: async () => clients,
        openWindow: async (url) => { opened.push(url); },
      },
      addEventListener: (name, callback) => { listeners[name] = callback; },
    },
  };
  vm.runInNewContext(source, context);
  return { listeners, shown, opened, clients };
}

function pushEvent(data) {
  let promise;
  return {
    data,
    waitUntil(value) { promise = value; },
    async done() { assert.ok(promise); await promise; },
  };
}

test('push displays supplied content and a safe HTTPS destination', async () => {
  const w = worker();
  const event = pushEvent({ json: () => ({ title: 'Sale', body: 'Today', tag: 'deal', url: 'https://example.com/ad' }) });
  w.listeners.push(event);
  await event.done();
  assert.equal(w.shown.length, 1);
  assert.equal(w.shown[0].title, 'Sale');
  assert.equal(w.shown[0].options.body, 'Today');
  assert.equal(w.shown[0].options.tag, 'deal');
  assert.equal(w.shown[0].options.icon, 'icon.svg');
  assert.equal(w.shown[0].options.data.url, 'https://example.com/ad');
});

test('empty or malformed push still displays a dashboard fallback notification', async () => {
  for (const data of [null, { json() { throw new Error('bad json'); } }, { json: () => null }]) {
    const w = worker();
    const event = pushEvent(data);
    w.listeners.push(event);
    await event.done();
    assert.equal(w.shown.length, 1);
    assert.equal(w.shown[0].title, 'Occasion Tracker');
    assert.equal(w.shown[0].options.data.url, scope);
  }
});

test('rejects unsafe URLs and accepts ./ as the dashboard', async () => {
  for (const url of ['javascript:alert(1)', '//evil.example/x', '/relative', 'http://example.com', 'https://user:pass@example.com/', '../outside', './../outside', './example']) {
    const w = worker();
    const event = pushEvent({ json: () => ({ url }) });
    w.listeners.push(event);
    await event.done();
    assert.equal(w.shown[0].options.data.url, scope, url);
  }
  const w = worker();
  const event = pushEvent({ json: () => ({ url: './' }) });
  w.listeners.push(event);
  await event.done();
  assert.equal(w.shown[0].options.data.url, scope);
});

test('clicking an ad closes it and opens the HTTPS destination', async () => {
  const w = worker();
  let closed = false;
  let promise;
  w.listeners.notificationclick({
    notification: { data: { url: 'https://example.com/ad' }, close() { closed = true; } },
    waitUntil(value) { promise = value; },
  });
  await promise;
  assert.equal(closed, true);
  assert.deepEqual(w.opened, ['https://example.com/ad']);
});

test('dashboard click focuses a matching window or opens the dashboard', async () => {
  const w = worker();
  let focused = false;
  w.clients.push({ url: `${scope}index.html`, focus: async () => { focused = true; } });
  let promise;
  w.listeners.notificationclick({
    notification: { data: { url: scope }, close() {}, },
    waitUntil(value) { promise = value; },
  });
  await promise;
  assert.equal(focused, true);
  assert.deepEqual(w.opened, []);

  const empty = worker();
  empty.listeners.notificationclick({
    notification: { data: { url: scope }, close() {} },
    waitUntil(value) { promise = value; },
  });
  await promise;
  assert.deepEqual(empty.opened, [scope]);
});
