const test = require("node:test");
const assert = require("node:assert");
const { groupListings } = require("../static/grouping.js");

let n = 0;
const ad = (source, year, mileage, price, more) => ({ id: `${source}:${++n}`, source, year, mileage, price,
  country: "GB", currency: "GBP", active: true, color: "", drive: "", series: "", ...more });
// Groups of two or more, as sorted id lists, so results compare regardless of order.
const grouped = (rows) => groupListings(rows).filter((c) => c.matches)
  .map((c) => [c, ...c.matches].map((a) => a.id).sort()).sort();
const joins = (a, b) => grouped([a, b]).length === 1;
const blue = { color: "Blue" }, red = { color: "Red" };

test("same car advertised slightly differently", () => {
  assert(joins(ad("autowereld", 2016, 55260, 42395), ad("autouncle", 2016, 55260, 41900)));
  assert(joins(ad("largus", 2003, 89000, 24990, { color: "Gray" }), ad("autoscout24", 2003, 89000, 25000, { color: "Gray" })));
  assert(joins(ad("pistonheads", 2004, 85429, 14450, blue), ad("autouncle", 2004, 85429, 13450, blue)));
  assert(joins(ad("pistonheads", 2000, 57520, 28995), ad("carandclassic", 2000, 57454, 28995)));
  assert(joins(ad("pistonheads", 1998, 3590, 27999), ad("carandclassic", 1998, 3600, 27999)));
  assert(joins(ad("carandclassic", null, 60420, 28995), ad("pistonheads", 2003, 60420, 28995)));
  assert(joins(ad("ebay", 2004, 85429, 13950), ad("pistonheads", 2004, 85429, 14450)));
});

test("different cars stay apart", () => {
  assert(!joins(ad("a", 1998, 43452, 27995, { color: "Yellow" }), ad("b", 1999, 43452, 24999, red)));
  assert(!joins(ad("a", 2020, 29900, 59999, { color: "Orange" }), ad("b", 2020, 29900, 61999, { color: "Black" })));
  assert(!joins(ad("a", 2002, 66047, 18750, blue), ad("b", 2002, 66305, 18995, red)));
  assert(!joins(ad("a", 2000, 43325, 25950, { series: "S1" }), ad("b", 2001, 43452, 24995, { series: "S2" })));
  for (const [x, y] of [[{ drive: "LHD" }, { drive: "RHD" }], [{ country: "GB" }, { country: "DE" }],
    [{ currency: "GBP" }, { currency: "EUR" }], [{ series: "S1" }, { series: "S2" }], [{ auction: true }, {}], [{ active: false }, {}]]) {
    assert(!joins(ad("a", 2004, 85429, 14450, x), ad("b", 2004, 85429, 14000, y)));
  }
});

test("limits of each rule", () => {
  assert(joins(ad("a", 2004, 85429, 10000), ad("b", 2004, 85429, 9300)));
  assert(!joins(ad("a", 2004, 85429, 10000), ad("b", 2004, 85429, 9299)));
  assert(!joins(ad("a", 2004, 10000, 9000), ad("b", 2004, 10051, 9000)));
  assert(!joins(ad("a", 2004, 400, 9000), ad("b", 2004, 401, 9000)));
  assert(!joins(ad("a", null, 60420, 28995), ad("b", null, 60420, 28995)));
  assert(!joins(ad("a", null, 60420, 28995), ad("b", 2003, 60420, 28000)));
});

test("exact ads group despite a colour difference", () => {
  assert(joins(ad("a", 1998, 43452, 27995, blue), ad("b", 1998, 43452, 27995, red)));
});

test("only advertised paint counts", () => {
  const guess = { ...red, color_estimated: true };
  assert(joins(ad("a", 2004, 85429, 14450, blue), ad("b", 2004, 85429, 13450, guess)));
  assert(joins(ad("a", 2004, 85429, 14450, blue), ad("b", 2004, 85429, 13450, { color: "Unknown" })));
  assert(!joins(ad("a", 2004, 85429, 14450, blue), ad("b", 2004, 85429, 13450, red)));
  assert(!joins(ad("a", 2003, 89000, 24990, red), ad("b", 2003, 89000, 25000, guess)));
});

test("a round mileage in km or miles needs the same advertised paint", () => {
  for (const km of [89000, 43452, 43453, 43451]) {
    assert(!joins(ad("a", 2003, km, 25000), ad("b", 2003, km, 24000)));
    assert(!joins(ad("a", null, km, 25000), ad("b", 2003, km, 25000, blue)));
    assert(joins(ad("a", null, km, 25000, blue), ad("b", 2003, km, 25000, blue)));
    assert(joins(ad("a", 2003, km, 25000, blue), ad("b", 2003, km, 24000, blue)));
  }
});

test("one ad per source", () => {
  const rows = [ad("a", 2004, 85429, 14450), ad("a", 2004, 85429, 14450), ad("b", 2004, 85429, 14450)];
  assert.deepStrictEqual(grouped(rows), [[rows[0].id, rows[2].id].sort()]);
  assert(!joins(rows[0], rows[1]));
});

test("no chain drift, closest first", () => {
  const rows = [ad("a", 2004, 85429, 10000), ad("b", 2004, 85429, 9400), ad("c", 2004, 85429, 8900)];
  // b is closer to c than to a, and a and c are too far apart to share a group.
  assert.deepStrictEqual(grouped(rows), [[rows[1].id, rows[2].id]]);
});

test("row order does not change the groups", () => {
  const rows = [];
  for (let i = 0; i < 60; i++) {
    rows.push(ad("abcd"[i % 4], i % 7 ? 2004 : null, [85429, 85500, 89000][i % 3], 10000 + (i % 5) * 300,
      { color: ["", "Blue", "Red"][i % 11 % 3] }));
  }
  const expected = grouped(rows);
  assert(expected.length);
  let seed = 1;
  for (let round = 0; round < 50; round++) {
    const shuffled = [...rows];
    for (let i = shuffled.length - 1; i > 0; i--) {
      seed = seed * 48271 % 2147483647;
      const j = seed % (i + 1);
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    assert.deepStrictEqual(grouped(shuffled), expected);
  }
});

test("the card keeps the best ad and its first row's place", () => {
  const plain = ad("a", 2004, 85429, 14450), other = ad("c", 2001, 5, 1);
  const photo = ad("b", 2004, 85429, 13450, { image: "x.jpg" });
  const cards = groupListings([plain, other, photo]);
  assert.deepStrictEqual(cards.map((c) => c.id), [photo.id, other.id]);
  assert.deepStrictEqual(cards[0].matches, [plain]);
});

test("AutoUncle can repeat one car, other sites cannot", () => {
  assert(joins(ad("autouncle", 2016, 55260, 42395, blue), ad("autouncle", 2016, 55260, 41900, blue)));
  assert(!joins(ad("autouncle", 2016, 55260, 42395), ad("autouncle", 2016, 55260, 41900)), "no paint stated");
  assert(!joins(ad("autouncle", 2016, 55000, 42395, blue), ad("autouncle", 2016, 55000, 41900, blue)), "round mileage");
  assert(!joins(ad("autowereld", 2016, 55260, 42395, blue), ad("autowereld", 2016, 55260, 41900, blue)));
});

test("a small mileage difference is rounding, a larger one is not", () => {
  assert(!joins(ad("a", 2002, 123997, 13750, red), ad("b", 2002, 124475, 13750, red)));
});

test("a manual color outranks the advertised one", () => {
  const rows = [ad("a", 2004, 85429, 13450, blue), ad("b", 2004, 85429, 14450, red)];
  assert.equal(groupListings(rows).length, 2);
  assert.equal(groupListings(rows, (r) => r.source === "b" ? "Blue" : null).length, 1);
});
