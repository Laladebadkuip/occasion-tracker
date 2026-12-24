"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { buildNotifications } = require("../notifications/listings.cjs");

const SINCE = 10000;
const car = (id, fields = {}) => ({ id, created: 1000, ...fields });
const listing = (id, fields = {}) => ({
  id,
  active: 1,
  first_seen: SINCE + 1,
  last_seen: SINCE + 1,
  title: "Lotus Elise S2",
  price: 25000,
  currency: "GBP",
  mileage: 30314,
  country: "GB",
  source: "pistonheads",
  source_name: "PistonHeads",
  year: 2005,
  url: `https://example.com/ads/${id}`,
  ...fields,
});
const state = (listings, cars = [car(1)]) => ({
  listings,
  cars,
  countries: { GB: "United Kingdom" },
  generated: SINCE + 100,
});

test("formats a new listing with an HTTPS link and a stable tag", () => {
  const exported = state({ 1: [listing("a")] });
  const [message] = buildNotifications(exported, SINCE);
  assert.deepEqual(message, {
    title: "Lotus Elise S2",
    body: "£25,000 · 30,314 km · United Kingdom · PistonHeads",
    url: "https://example.com/ads/a",
    tag: message.tag,
  });
  assert.match(message.tag, /^listing-[0-9a-f]{24}$/);
  assert.deepEqual(buildNotifications(exported, SINCE), [message]);
});

test("replaces a messy headline with the car's short name in single and summary alerts", () => {
  const search = car(1, { make: "Lotus", model: "Elise" });
  const messy = (id, fields) => listing(id, { title: "*** STUNNING!! 2005 ELISE 111 R *** MUST SEE",
    series: "S2", group: "s2-toy-r", ...fields });
  const [message] = buildNotifications(state({ 1: [messy("a")] }, [search]), SINCE);
  assert.equal(message.title, "Lotus Elise S2 111R");
  assert.equal(message.tag, buildNotifications(state({ 1: [listing("a")] }, [search]), SINCE)[0].tag);
  const many = [1, 2, 3, 4].map((n) => messy(`a${n}`, { first_seen: SINCE + n, mileage: n * 10000 }));
  const [digest] = buildNotifications(state({ 1: many }, [search]), SINCE);
  assert.equal(digest.body, "Lotus Elise S2 111R · Lotus Elise S2 111R · +2 more");
});

test("ignores prior stock, price changes, sold cars, inactive ads and records newer than the export", () => {
  const old = listing("old", { first_seen: SINCE, first_price: 24000 });
  const sold = listing("sold", { sale_state: "sold" });
  const salePrice = listing("sale-price", { price_type: "sold" });
  const inactive = listing("inactive", { active: 0 });
  const invalidActive = listing("invalid-active", { active: "0" });
  const future = listing("future", { first_seen: SINCE + 101 });
  assert.deepEqual(buildNotifications(state({ 1: [old, sold, salePrice, inactive, invalidActive, future] }), SINCE), []);
});

test("follows the Elise preset's default exclusions", () => {
  const search = car(1, { make: "Lotus", model: "Elise" });
  const unrelated = listing("other", { title: "Lotus Exige" });
  const spares = listing("parts", { version: "S2 parts" });
  assert.deepEqual(buildNotifications(state({ 1: [unrelated, spares] }, [search]), SINCE), []);
});

test("skips the initial inventory of a newly added search", () => {
  const newSearch = car(2, { created: SINCE + 1 });
  const established = listing("established");
  const initialStock = listing("stock", { first_seen: SINCE + 2 });
  const messages = buildNotifications(state({ 1: [established], 2: [initialStock] }, [car(1), newSearch]), SINCE);
  assert.deepEqual(messages.map((message) => message.url), [established.url]);
});

test("uses a first-scan timestamp when available and creation time for older exports", () => {
  const firstScan = listing("first-scan", { first_seen: SINCE + 2 });
  const nextScan = listing("next-scan", { first_seen: SINCE + 3 });
  const exact = car(1, { created: SINCE + 1, first_scan: SINCE + 2 });
  assert.deepEqual(buildNotifications(state({ 1: [firstScan, nextScan] }, [exact]), SINCE).map((m) => m.url), [nextScan.url]);

  const olderExport = car(1, { created: SINCE - 3598 });
  assert.deepEqual(buildNotifications(state({ 1: [firstScan, nextScan] }, [olderExport]), SINCE).map((m) => m.url), [nextScan.url]);
});

test("groups new cross-posts and suppresses a new copy of an earlier active car", () => {
  const first = listing("a");
  const copy = listing("b", { source: "autoscout24" });
  assert.equal(buildNotifications(state({ 1: [first, copy] }), SINCE).length, 1);
  const previouslySeen = { ...first, first_seen: SINCE - 1 };
  assert.deepEqual(buildNotifications(state({ 1: [previouslySeen, copy] }), SINCE), []);
  assert.equal(buildNotifications(state({ 1: [{ ...previouslySeen, active: 0 }, copy] }), SINCE).length, 1);
});

test("deduplicates IDs across searches without forgetting prior sightings", () => {
  const a = listing("a");
  const cars = [car(1), car(2)];
  assert.equal(buildNotifications(state({ 1: [a], 2: [a] }, cars), SINCE).length, 1);
  assert.deepEqual(buildNotifications(state({ 1: [{ ...a, active: 0, first_seen: SINCE }], 2: [a] }, cars), SINCE), []);
  assert.equal(buildNotifications(state({ 1: [a], 2: [a] }, [car(1), car(2, { created: SINCE })]), SINCE).length, 1);
});

test("chooses a usable ad from a group when the preferred ad has an unsafe link", () => {
  const unsafe = listing("a", { image: "photo.jpg", url: "https://user:pass@example.com/" });
  const safe = listing("b", { source: "autoscout24" });
  const messages = buildNotifications(state({ 1: [unsafe, safe] }), SINCE);
  assert.deepEqual(messages.map((message) => message.url), [safe.url]);
  assert.deepEqual(buildNotifications(state({ 1: [unsafe] }), SINCE), []);
  assert.deepEqual(buildNotifications(state({ 1: [{ ...unsafe, url: "http://example.com/" }] }), SINCE), []);
});

test("uses bounded plain text and omits unavailable details", () => {
  const longTitle = "Lotus\nElise\u202e " + "🪷".repeat(75);
  const scarce = listing("a", { title: longTitle, price: null, mileage: 0, country: "NL", source_name: "" });
  const [message] = buildNotifications(state({ 1: [scarce] }), SINCE);
  assert.match(message.title, /^Lotus Elise .*…$/u);
  assert.equal(Array.from(message.title).length, 64);
  assert.equal(message.body, "0 km · NL · pistonheads");
});

test("sends a single dashboard digest for more than three unique cars", () => {
  const a = listing("a", { title: "Lotus Elise" });
  const b = listing("b", { title: "Lotus Exige", first_seen: SINCE + 2 });
  const c = listing("c", { title: "Lotus Evora", first_seen: SINCE + 3 });
  const d = listing("d", { title: "Lotus Emira", first_seen: SINCE + 4 });
  assert.equal(buildNotifications(state({ 1: [a, b, c] }), SINCE).length, 3);
  const messages = buildNotifications(state({ 1: [a, b, c, d], 2: [a] }, [car(1), car(2)]), SINCE);
  assert.equal(messages.length, 1);
  const [digest] = messages;
  assert.deepEqual(digest, {
    title: "4 new car listings",
    body: "Lotus Emira · Lotus Evora · +2 more",
    url: "./",
    tag: digest.tag,
  });
  assert.match(digest.tag, /^listings-[0-9a-f]{24}$/);
  assert.deepEqual(buildNotifications(state({ 1: [d, c, b, a], 2: [a] }, [car(2), car(1)]), SINCE), messages);
});

test("treats a muted search as not saved", () => {
  const a = listing("a", { title: "Lotus Elise" });
  const b = listing("b", { title: "Lotus Exige", first_seen: SINCE + 2 });
  const cars = [car(1), car("2")];
  const urls = (listings, off) => buildNotifications(state(listings, cars), SINCE, off).map((m) => m.url);
  assert.deepEqual(urls({ 1: [a], 2: [b] }, [1]), [b.url]);
  assert.deepEqual(urls({ 1: [a], 2: [b] }, [2]), [a.url]);
  assert.deepEqual(urls({ 1: [a], 2: [a] }, [1]), [a.url]);
  assert.deepEqual(urls({ 1: [a], 2: [b] }, [1, 2]), []);
  assert.equal(urls({ 1: [a], 2: [b] }, "1").length, 2);
});

test("leaves muted ads out of the digest and its number", () => {
  const ads = ["Elise", "Exige", "Evora", "Emira", "Esprit"].map((name, i) =>
    listing(name, { title: "Lotus " + name, first_seen: SINCE + i + 1 }));
  const exported = state({ 1: ads.slice(0, 4), 2: ads.slice(4) }, [car(1), car(2)]);
  const [digest] = buildNotifications(exported, SINCE, [2]);
  assert.equal(digest.title, "4 new car listings");
  assert.doesNotMatch(digest.body, /Esprit/);
});

test("rejects malformed state and cutoffs while skipping malformed rows", () => {
  assert.throws(() => buildNotifications(null, SINCE), TypeError);
  assert.throws(() => buildNotifications({ cars: [], listings: [] }, SINCE), TypeError);
  for (const cutoff of [0, -1, Infinity, NaN, String(SINCE)]) {
    assert.throws(() => buildNotifications(state({}), cutoff), TypeError);
  }
  assert.deepEqual(buildNotifications(state({ 1: [null, {}, listing("a", { first_seen: "10001" })] }), SINCE), []);
  assert.deepEqual(buildNotifications(state({}, []), SINCE), []);
});
