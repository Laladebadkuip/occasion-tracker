"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { webcrypto, randomBytes, createECDH } = require("node:crypto");
const vm = require("node:vm");
const { run, readPairing, notify } = require("../notifications/send.mjs");
const { generateRequestDetails } = require("../notifications/node_modules/web-push");

function device() {
  let subscription, copied, status;
  const seen = new Map();
  const scope = "https://example.github.io/occasion-tracker/";
  const registration = { scope, pushManager: {
    getSubscription: async () => subscription,
    async subscribe({ userVisibleOnly, applicationServerKey }) {
      assert.equal(userVisibleOnly, true);
      assert.equal(applicationServerKey.length, 65);
      const endpoint = "https://web.push.apple.com/test";
      const keys = { p256dh: createECDH("prime256v1").generateKeys().toString("base64url"), auth: randomBytes(16).toString("base64url") };
      subscription = { endpoint, toJSON: () => ({ endpoint, keys }), unsubscribe: async () => { subscription = null; return true; } };
      return subscription;
    },
  }};
  const context = {
    URL, btoa, TextEncoder, crypto: webcrypto, location: { href: scope }, modeReady: Promise.resolve(),
    GH: { on: true, owner: "example", repo: "occasion-tracker" },
    ghRead: async (name) => { assert.equal(name, "push-status.json"); return status; },
    localStorage: { getItem: k => seen.get(k), setItem: (k, v) => seen.set(k, v), removeItem: k => seen.delete(k) },
    navigator: {
      userAgent: "iPhone", standalone: true, clipboard: { writeText: async v => { copied = v; } },
      serviceWorker: {
        getRegistration: async () => registration, ready: Promise.resolve(registration),
        register: async (name) => { assert.equal(name, "./push-sw.js"); return registration; },
      },
    },
    Notification: { permission: "default", async requestPermission() { return this.permission = "granted"; } },
    matchMedia: () => ({ matches: false }), PushManager: class {}, isSecureContext: true,
  };
  context.window = context;
  vm.runInNewContext(readFileSync(require.resolve("../static/push-client.js"), "utf8"), context);
  return { push: context.occasionPush, context, seen, copy: () => copied, confirm: v => { status = v; } };
}

async function setup() {
  const d = device();
  const permission = d.push.enable();
  assert.equal(d.context.Notification.permission, "granted", "permission is requested within the tap");
  assert.equal(await permission, "pending");
  await d.push.copy();
  return { ...d, pair: readPairing(d.copy()) };
}

const sample = (generated, times) => ({
  generated, cars: [{ id: 1, created: 1 }], listings: { 1: times.map(first_seen => ({
    first_seen, id: "ad-" + first_seen, active: 1, title: "Lotus Elise", url: "https://example.com/" + first_seen,
  })) },
});

test("local, iPhone browser, blocked and unsupported modes never ask for permission", async () => {
  const { context: c, push } = device();
  c.GH.on = false;
  assert.equal(await push.status(), "hidden");
  c.GH.on = true;
  c.navigator.standalone = false;
  assert.equal(await push.status(), "install");
  c.navigator.standalone = true;
  assert.equal(await push.status(), "off");
  c.Notification.permission = "denied";
  assert.equal(await push.status(), "denied");
  c.Notification = undefined;
  assert.equal(await push.status(), "unsupported");
});

test("the browser bundle produces a signed encrypted request and only a public checkpoint", async () => {
  const d = await setup();
  const { pair, push } = d;
  assert.deepEqual([...d.seen.values()], [pair.id]);
  assert.equal(await push.status(), "pending");
  const env = { WEB_PUSH: d.copy(), GH_TOKEN: "mock", GITHUB_REPOSITORY: "example/occasion-tracker" };
  let saved;
  const request = async (url, opts) => {
    if (url.endsWith("push-status.json?ref=data")) return saved
      ? Response.json({ content: saved.content, sha: "status-version" }) : new Response(null, { status: 404 });
    if (url.endsWith("state.json?ref=data")) return Response.json(sample(pair.since - 10, [pair.since - 11]));
    if (url.endsWith("config.json?ref=data")) return new Response(null, { status: 404 });
    assert.ok(url.endsWith("/push-status.json"));
    assert.equal(opts.method, "PUT");
    saved = JSON.parse(opts.body);
    assert.equal(saved.branch, "data");
    d.confirm(JSON.parse(Buffer.from(saved.content, "base64")));
    return Response.json({});
  };
  const sent = [];
  const send = async (sub, body, options) => {
    const details = generateRequestDetails(sub, body, options);
    assert.match(details.headers.Authorization, /^vapid /);
    assert.equal(details.headers["Content-Encoding"], "aes128gcm");
    assert.ok(!details.body.includes("Occasion Tracker"));
    sent.push(JSON.parse(body).tag);
  };
  await run(env, request, send);
  await run(env, request, send);
  assert.deepEqual(sent, ["occasion-welcome"]);
  assert.deepEqual(JSON.parse(Buffer.from(saved.content, "base64")), { id: pair.id, through: pair.since });
  assert.equal(await push.status(), "on");
  await assert.rejects(push.copy());
  assert.equal(await push.disable(), "off");
  assert.equal(await push.status(), "off");
});

test("a failed batch retries only the unaccepted listing and can advance on success", async () => {
  const { pair } = await setup();
  const state = sample(pair.since + 30, [pair.since - 1, pair.since + 1, pair.since + 2]);
  let previous;
  const messages = [];
  const attempt = () => notify({ pair, state, previous, save: async v => { previous = v; }, send: async (_, body) => {
    messages.push(JSON.parse(body).url);
    if (messages.length === 3) throw Object.assign(new Error(), { statusCode: 503 });
  }});
  await assert.rejects(attempt());
  assert.equal(previous.through, pair.since);
  await attempt();
  await attempt();
  assert.deepEqual(messages, ["./", "https://example.com/" + (pair.since + 2), "https://example.com/" + (pair.since + 1), "https://example.com/" + (pair.since + 1)]);
  assert.deepEqual(previous, { id: pair.id, through: state.generated });
});

test("muting everything advances the checkpoint, so unmuting does not replay", async () => {
  const { pair } = await setup();
  let previous = { id: pair.id, through: pair.since, sent: [] };
  const state = sample(pair.since + 30, [pair.since + 1]);
  const attempt = (alertsOff) => notify({ pair, state, previous, alertsOff,
    save: async v => { previous = v; }, send: async () => assert.fail("nothing to send") });
  await attempt([1]);
  assert.deepEqual(previous, { id: pair.id, through: state.generated });
  state.generated += 30;
  await attempt([]);
  assert.deepEqual(previous, { id: pair.id, through: state.generated });
});

test("run reads muted searches from config.json, and a missing file mutes nothing", async () => {
  const d = await setup();
  const { pair } = d;
  const env = { WEB_PUSH: d.copy(), GH_TOKEN: "mock", GITHUB_REPOSITORY: "example/occasion-tracker" };
  const checkpoint = Buffer.from(JSON.stringify({ id: pair.id, through: pair.since })).toString("base64");
  const count = async (config) => {
    let sent = 0;
    await run(env, async (url, opts) => {
      if (url.endsWith("push-status.json?ref=data")) return Response.json({ content: checkpoint });
      if (url.endsWith("state.json?ref=data")) return Response.json(sample(pair.since + 30, [pair.since + 1]));
      if (url.endsWith("config.json?ref=data")) {
        assert.equal(opts.headers.Accept, "application/vnd.github.raw+json");
        return config();
      }
      assert.equal(opts.method, "PUT");
      return Response.json({});
    }, async () => { sent++; });
    return sent;
  };
  assert.equal(await count(() => Response.json({ alerts_off: [1] })), 0);
  assert.equal(await count(() => Response.json({})), 1);
  assert.equal(await count(() => new Response(null, { status: 404 })), 1);
  await assert.rejects(count(() => new Response(null, { status: 500 })), /Could not read alert settings/);
});

test("expired phones stop retries, and a replacement gets its own welcome", async () => {
  const { pair } = await setup();
  let previous, attempts = 0;
  const attempt = () => notify({ pair, previous, state: sample(pair.since + 1, []),
    save: async v => { previous = v; }, send: async () => {
      if (++attempts === 1) throw Object.assign(new Error(), { statusCode: 410 });
    }});
  await attempt();
  await attempt();
  assert.equal(attempts, 1);
  assert.deepEqual(previous, { id: pair.id, expired: true });
  pair.id = randomBytes(16).toString("base64url");
  await attempt();
  assert.equal(attempts, 2);
});

test("no secret means no requests, and a non-push destination is rejected", async () => {
  await run({}, () => assert.fail());
  const { pair } = await setup();
  pair.subscription.endpoint = "https://push.apple.com.example.org/test";
  assert.throws(() => readPairing(Buffer.from(JSON.stringify(pair)).toString("base64url")));
});
