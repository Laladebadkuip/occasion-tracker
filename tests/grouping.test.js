const test = require("node:test");
const assert = require("node:assert");
const { groupListings, sameCarAds, sharedFacts } = require("../static/grouping.js");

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
  assert(joins(ad("a", 2004, 85429, 10000), ad("b", 2004, 85429, 9000)));
  assert(!joins(ad("a", 2004, 85429, 10000), ad("b", 2004, 85429, 8999)));
  const pair = (price, x = {}, y = x) => joins(ad("a", 2004, 89000, 10000, x), ad("b", 2004, 89000, price, y));
  const york = { city: "York" };
  for (const same of [blue, york]) {
    assert(pair(9300, same));
    assert(!pair(9299, same));
  }
  assert(!pair(9300));
  assert(!pair(9300, york, { city: "Leeds" }));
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
    assert(joins(ad("a", null, km, 25250), ad("b", 2003, km, 25250)));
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
  for (let i = 0; i < 90; i++) {
    rows.push(ad(["a", "b", "leparking", "autouncle"][i % 4], i % 7 ? i % 13 ? 2004 : 2005 : null,
      [85429, 85500, 89000, null, 137499][i % 5], 10000 + (i % 6) * 300,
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

test("aggregators can repeat one car, other sites cannot", () => {
  for (const site of ["autouncle", "leparking", "gaspedaal"]) {
    const twice = (km, x, y, more) => joins(ad(site, 2016, km, x, more), ad(site, 2016, km, y, more));
    assert(twice(55260, 42395, 42395), site);
    assert(twice(55260, 42395, 41900), site);
    assert(twice(55000, 42395, 42395), "odd price");
    assert(twice(55000, 42000, 42000, blue), "paint");
    assert(!twice(55000, 42000, 42000), "only round numbers");
    assert(!twice(55000, 42395, 41900, blue), "round mileage");
  }
  assert(!joins(ad("autowereld", 2016, 55260, 42395, blue), ad("autowereld", 2016, 55260, 41900, blue)));
});

test("at the same price the mileage may differ 2%, or 4% with more to go on", () => {
  const pair = (km, price = 14000, more) => joins(ad("a", 2002, 123997, price, more), ad("b", 2002, km, price, more));
  assert(pair(126500));
  assert(!pair(126600));
  for (const [price, more] of [[14000, red], [14000, { city: "York" }], [13750]]) {
    assert(pair(129100, price, more));
    assert(!pair(129200, price, more));
  }
});

test("a manual color outranks the advertised one", () => {
  const rows = [ad("a", 2004, 85429, 13450, blue), ad("b", 2004, 85429, 14450, red)];
  assert.equal(groupListings(rows).length, 2);
  assert.equal(groupListings(rows, (r) => r.source === "b" ? "Blue" : null).length, 1);
});

const estimated = { series: "S2", series_estimated: true };

test("a series estimated from the year never conflicts", () => {
  const s3 = { series: "S3" };
  assert(joins(ad("autouncle", 2010, 50186, 39990, estimated), ad("largus", 2010, 50186, 39990, s3)));
  assert(!joins(ad("autouncle", 2010, 50186, 39990, { series: "S2" }), ad("largus", 2010, 50186, 39990, s3)));
});

test("across countries only an exact copy is the same car", () => {
  const fr = { country: "FR" }, nl = { country: "NL" };
  const pair = (x, y, source = "autouncle") =>
    joins(ad(source, 2004, 85429, 14450, { ...fr, ...x }), ad("b", 2004, 85429, 14450, { ...nl, ...y }));
  assert(pair());
  assert(pair(blue, {}));
  assert(!pair(blue, red));
  assert(!pair({ drive: "LHD" }, { drive: "RHD" }));
  assert(!pair({ series: "S2" }, { series: "S3" }));
  assert(!pair({ country: "" }, {}));
  assert(!joins(ad("a", 2004, 85429, 14450, fr), ad("b", 2004, 85429, 14449, nl)));
  assert(!joins(ad("a", 2004, 85429, 14450, fr), ad("b", 2004, 85430, 14450, nl)));
  assert(!joins(ad("a", null, 85429, 14450, fr), ad("b", null, 85429, 14450, nl)));
  assert(!joins(ad("a", null, 85429, 14450, fr), ad("b", 2004, 85429, 14450, nl)));
  assert(!joins(ad("a", 2004, 499, 14450, fr), ad("b", 2004, 499, 14450, nl)));
  assert(!joins(ad("a", 2004, 89000, 14450, fr), ad("b", 2004, 89000, 14450, { ...nl, ...blue })));
  assert(joins(ad("a", 2004, 89000, 14450, { ...fr, ...blue }), ad("b", 2004, 89000, 14450, { ...nl, ...blue })));
  // Two AutoUncle sites repeating one ad.
  assert(joins(ad("autouncle", 2004, 85429, 14450, fr), ad("autouncle", 2004, 85429, 14450, nl)));
  assert(!joins(ad("autouncle", 2004, 85429, 14450, fr), ad("autouncle", 2004, 85429, 14000, nl)));
});

test("a match across countries never takes the place of one at home", () => {
  const home = ad("a", 2004, 85429, 14450, red), other = ad("b", 2004, 85429, 14000, red);
  const abroad = ad("c", 2004, 85429, 14450, { country: "DE" }), cheap = { ...other, price: 13100 };
  assert.deepStrictEqual(grouped([abroad, home, cheap]), [[home.id, cheap.id].sort()]);
});

test("one ad posted twice on a site is one car", () => {
  const full = { title: "Lotus Elise S1 MMC", version: "1.8 120cv", seller: "Carsup" };
  const twice = (x = {}, y = {}, km = 71600) =>
    joins(ad("a", 1997, km, 34000, { ...full, ...x }), ad("a", 1997, km, 34000, { ...full, ...y }));
  assert(twice());
  assert(twice({ seller: "" }, {}));
  assert(twice({ series: "S1" }, estimated));
  for (const title of ["Lotus Elise", "1997 Lotus Elise", "Lotus Elise -"]) {
    assert(!twice({ title, version: "" }, { title, version: "" }), title);
  }
  assert(!twice({}, { title: "Lotus Elise S1" }));
  assert(!twice({}, { version: "1.8" }));
  assert(!twice({}, { seller: "Other" }));
  assert(!twice(blue, red));
  assert(!twice({ drive: "LHD" }, { drive: "RHD" }));
  assert(!twice({ series: "S1" }, { series: "S2" }));
  assert(!twice({}, {}, 400));
  assert(!joins(ad("a", null, 71600, 34000, full), ad("a", null, 71600, 34000, full)));
  assert(!joins(ad("a", 1997, 71600, 34000, full), ad("a", 1997, 71600, 33999, full)));
  assert(!joins(ad("a", 1997, 71600, 34000, full), ad("a", 1997, 71601, 34000, full)));
  // Across countries the seller may differ.
  assert(twice({ country: "FR" }, { country: "BE", seller: "Other" }));
  assert(!twice({ country: "FR" }, { country: "BE" }, 89000), "round mileage without paint");
  // Both copies join the other sites' ads of the car.
  const rows = [ad("a", 1997, 71600, 34000, full), ad("a", 1997, 71600, 34000, full), ad("b", 1997, 71600, 34000)];
  assert.deepStrictEqual(grouped(rows), [rows.map((r) => r.id).sort()]);
});

test("without a year on one ad a small mileage difference is allowed at the same price", () => {
  assert(joins(ad("a", null, 66080, 18750), ad("b", 2002, 66047, 18750)));
  assert(!joins(ad("a", null, 66080, 18750), ad("b", 2002, 66047, 18751)));
  assert(!joins(ad("a", null, 66080, 18750), ad("b", null, 66047, 18750)));
  assert(!joins(ad("a", null, 66410, 18995), ad("b", 2002, 66305, 18995)));
  assert(!joins(ad("a", null, 66000, 18750), ad("b", 2002, 66047, 18750)));
  assert(!joins(ad("a", null, 400, 18750), ad("b", 2002, 401, 18750)));
  assert(!joins(ad("a", null, 66080, 18750, blue), ad("b", 2002, 66047, 18750, red)));
});

test("sameCarAds lists every ad of a car with several", () => {
  const a = ad("a", 2004, 85429, 14450), b = ad("b", 2004, 85429, 14450), alone = ad("a", 2001, 5000, 1);
  const map = sameCarAds([b, alone, a]);
  assert.deepStrictEqual([...map.keys()].sort(), [a.id, b.id].sort());
  assert.deepStrictEqual(map.get(a.id), [a, b].sort((x, y) => x.id < y.id ? -1 : 1));
  assert.strictEqual(map.get(a.id), map.get(b.id));
});

test("an ad borrows a stated series and a real country", () => {
  const s3 = { series: "S3", series_estimated: false, engine: "toyota", group: "s3-s", group_label: "S" };
  const guess = ad("autouncle", 2010, 50186, 39990, { ...estimated, group: "s2-other", country: "NL", city: "X" });
  const bare = ad("largus", 2010, 50186, 39990, { ...s3, group: null, group_label: null, country: "FR" });
  const full = ad("seller", 2010, 50186, 39990, { ...s3, country: "FR" });
  assert.deepStrictEqual(sharedFacts(guess, [guess, bare, full]), { ...s3, country: "FR", city: "" });
  assert.deepStrictEqual(sharedFacts(guess, undefined), {});
  assert.deepStrictEqual(sharedFacts(full, [guess, full]), {});
  // The same series only loses the estimate and keeps its own group.
  const s2 = ad("b", 2010, 50186, 39990, { series: "S2", group: "s2-toy-r" });
  assert.deepStrictEqual(sharedFacts({ ...guess, source: "a" }, [guess, s2]), { series_estimated: false });
  // Disagreement, or only estimates, shares nothing.
  assert.deepStrictEqual(sharedFacts({ ...guess, source: "a" }, [guess, s2, full]), {});
  assert.deepStrictEqual(sharedFacts({ ...guess, source: "a" }, [guess, { ...s2, series_estimated: true }]), {});
  // Sellers in two countries, or a country already right, leave the country alone.
  const de = ad("b", 2010, 50186, 39990, { country: "DE" });
  assert.deepStrictEqual(sharedFacts({ ...guess, series: "S3", series_estimated: false }, [guess, full, de]), {});
  assert.deepStrictEqual(sharedFacts({ ...guess, series: "S3", series_estimated: false, country: "FR" }, [full]), {});
});

test("the shared country keeps a car on one card", () => {
  const rows = [ad("autouncle", 1998, 157528, 22900, { country: "FR" }), ad("autouncle", 1998, 157528, 22900, { country: "DE", ...blue }),
    ad("classictrader", 1998, 157528, 22900, { country: "DE", ...blue })];
  const cars = sameCarAds(rows), shown = rows.map((r) => ({ ...r, ...sharedFacts(r, cars.get(r.id)) }));
  assert.deepStrictEqual(shown.map((r) => r.country), ["DE", "DE", "DE"]);
  assert.equal(groupListings(shown).length, 1);
});

// A Leparking ad: the same car in EUR, converted at its own rate.
const parked = (year, mileage, price, more) => ad("leparking", year, mileage, price,
  { currency: "EUR", price_eur: price, ...more });
const pounds = { price_eur: 72540 };

test("a Leparking copy joins the original in another currency", () => {
  assert(joins(ad("a", 2004, 85429, 62000, pounds), parked(2004, 85429, 74448)));
  assert(joins(ad("a", 2004, 85429, 62000, pounds), parked(2004, 85430, 74448)));
  const swiss = { country: "CH", currency: "CHF", price_eur: 53000 };
  assert(joins(ad("a", 2004, 85429, 50000, swiss), parked(2004, 85429, 53955, { country: "CH" })));
  const swedish = { country: "SE", currency: "SEK", price_eur: 43500 };
  assert(joins(ad("a", 2004, 85429, 500000, swedish), parked(2004, 85429, 44300, { country: "SE" })));
  // Miles convert to a round number, and no paint is needed.
  assert(joins(ad("a", 2004, 48280, 62000, pounds), parked(2004, 48280, 74448)));
});

test("a Leparking copy in another currency needs every fact to agree", () => {
  const apart = (x = {}, y = {}, [year, km, price] = [2004, 85429, 74448]) =>
    !joins(ad("a", 2004, 85429, 62000, { ...pounds, ...x }), parked(year, km, price, y));
  for (const year of [2005, null]) {
    assert(!apart({}, {}, [year, 85429, 74448]));
    assert(apart({}, {}, [year, 85430, 74448]));
    assert(apart({ mileage: 89000 }, {}, [year, 89000, 74448]));
  }
  assert(apart({}, {}, [2006, 85429, 74448]));
  assert(apart({}, {}, [2004, 85431, 74448]));
  assert(apart({}, {}, [2004, 85429, 76000]));
  assert(apart({}, {}, [2004, 85429, 69900]));
  assert(apart({ price_eur: null }));
  assert(apart({}, { country: "FR" }));
  assert(apart(blue, red));
  assert(apart({ drive: "LHD" }, { drive: "RHD" }));
  assert(apart({ series: "S1" }, { series: "S2" }));
  assert(!joins(ad("a", 2004, 499, 62000, pounds), parked(2004, 499, 74448)));
});

test("any site's ads in two currencies compare by their euro price", () => {
  const pair = (price, more, source = "classictrader") => joins(ad("a", 2004, 85429, 62000, pounds),
    ad(source, 2004, 85429, price, { currency: "EUR", price_eur: price, ...more }));
  assert(pair(72540));
  assert(!pair(76000));
  assert(!pair(72540, { country: "DE" }));
  assert(!pair(72540, {}, "a"));
});

test("a Leparking ad never leads a group but shows alone", () => {
  const original = ad("z", 2004, 85429, 62000, pounds);
  const copy = parked(2004, 85429, 74448, { image: "x.jpg", power: 190, series: "S2", previous_price: 80000 });
  assert.deepStrictEqual(groupListings([copy, original]).map((c) => c.id), [original.id]);
  assert.deepStrictEqual(groupListings([copy]), [copy]);
});

test("two sites and their Leparking copy make one card", () => {
  const rows = [ad("a", 2004, 85429, 62000, pounds), ad("b", 2004, 85429, 62000, pounds), parked(2004, 85429, 74448)];
  assert.deepStrictEqual(grouped(rows), [rows.map((r) => r.id).sort()]);
});

test("a Leparking copy never splits two originals", () => {
  // The originals differ in price by more than the copy differs from the first one.
  const a = ad("a", 2004, 85429, 62000, pounds), b = ad("b", 2004, 85429, 58000, { price_eur: 67860 });
  const copy = parked(2004, 85429, 74448);
  assert.deepStrictEqual(grouped([a, b, copy]), [[a.id, b.id, copy.id].sort()]);
  // It cannot bring two contradicting cars together.
  const right = { ...a, drive: "RHD" }, left = { ...b, drive: "LHD" };
  assert(!grouped([right, left, copy]).some((ids) => ids.includes(right.id) && ids.includes(left.id)));
});

test("Leparking's gray also covers a silver car", () => {
  const silver = { ...pounds, color: "Silver" }, gray = { color: "Gray" };
  assert(joins(ad("a", 2004, 85429, 62000, silver), parked(2004, 85429, 74448, gray)));
  assert(!joins(ad("a", 2004, 85429, 62000, silver), parked(2004, 85429, 74448, blue)));
  // Between two other sites the same mileage must not be round.
  const pair = (km, x = { color: "Silver" }, y = gray) => joins(ad("a", 2004, km, 60000, { city: "York", ...x }),
    ad("b", 2004, km, 59000, { city: "York", ...y }));
  assert(pair(85429));
  assert(!pair(85429, red));
  assert(!pair(89000));
  assert(pair(89000, gray));
});

test("a Leparking copy joins a car whose own ads differ slightly", () => {
  const a = ad("a", 1998, 32850, 20950, { price_eur: 24512 }), b = ad("b", 1998, 32863, 20950, { price_eur: 24512 });
  const copy = parked(1998, 32850, 25156);
  assert.deepStrictEqual(grouped([a, b, copy]), [[a.id, b.id, copy.id].sort()]);
  assert(!joins(b, copy));
  // It never brings two cars together: these originals do not match each other.
  const other = ad("c", 1998, 32851, 20100, { price_eur: 23517, drive: "LHD" }), right = { ...a, drive: "RHD" };
  assert(!grouped([right, other, copy]).some((ids) => ids.includes(right.id) && ids.includes(other.id)));
});

test("Leparking copies at an old and a new price stay with their car", () => {
  const eur = (price) => ({ currency: "EUR", price_eur: price });
  const a = ad("a", 2013, 6920, 59753, eur(59753)), one = parked(2013, 6920, 59753), two = parked(2013, 6920, 63041);
  assert(joins(one, two));
  assert.equal(grouped([a, one, two])[0].length, 3);
  assert(!joins(one, parked(2013, 6920, 70000)));
  assert(!joins(parked(2013, 7000, 59753), parked(2013, 7000, 63041)));
  // Two copies never keep two ads of one car apart.
  const b = ad("b", 2013, 6920, 63041, eur(63041));
  assert.equal(grouped([a, b, one, two])[0].length, 4);
});

test("build years one apart need the same mileage", () => {
  const pair = (km, x, y, year = 2005, km2 = km) => joins(ad("a", 2004, km, x), ad("b", year, km2, y));
  assert(pair(101, 9000, 9000));
  assert(!pair(99, 9000, 9000));
  assert(pair(89000, 9000, 9000));
  assert(pair(85429, 10000, 9300));
  assert(!pair(85429, 10000, 9299));
  assert(!pair(89000, 10000, 9300));
  assert(!pair(89000, 9000, 9000, 2006));
  assert(!pair(85429, 9000, 9000, 2006, 85430));
  assert(!joins(ad("autouncle", 2004, 89000, 9000), ad("autouncle", 2005, 89000, 9000)), "only round numbers");
});

test("a wrong build year does not hide an exact copy", () => {
  const pair = (km, year, price = 9000, km2 = km) => joins(ad("a", 2004, km, 9000), ad("b", year, km2, price));
  assert(pair(85429, 2009));
  assert(!pair(85429, 2009, 8990));
  assert(!pair(89000, 2009));
  for (const year of [1994, 2024]) assert(pair(89000, year), "one digit wrong");
  assert(!pair(89000, 2024, 8990));
  // The car's other ads may join too.
  const rows = [ad("a", 2001, 43452, 24995), ad("b", 2021, 43452, 24995), ad("autouncle", 2001, 43452, 23995)];
  assert.equal(grouped([{ ...rows[0], ...blue }, rows[1], { ...rows[2], ...blue }])[0].length, 3);
});

test("a full copy from the same town outweighs two stated series", () => {
  const pair = (x = {}, y = {}) => joins(ad("a", 2001, 69616, 17000, { series: "S1", city: "Opwijk", ...x }),
    ad("b", 2001, 69616, 17000, { series: "S2", city: "opwijk", ...y }));
  assert(pair());
  assert(!pair({ city: "" }));
  assert(!pair({ price: 17500 }));
  assert(!pair({ mileage: 70000 }, { mileage: 70000 }));
});

test("miles shown as km match, and the higher mileage leads", () => {
  const pair = (km, more, price = 14000) => joins(ad("a", 2004, 40000, 14000, more), ad("b", 2004, km, price, more));
  assert(pair(64374));
  assert(!pair(64438));
  assert(pair(65900, blue));
  assert(!pair(66100, blue));
  assert(!pair(64374, {}, 14001));
  // An odd price also allows a rough conversion, but not between round mileages.
  assert(joins(ad("a", 2006, 46995, 30530), ad("b", 2006, 75464, 30530)));
  assert(!joins(ad("a", 1997, 83686, 26900), ad("b", 1997, 135000, 26900)));
  // AutoUncle repeats British ads on its other sites, in miles.
  const british = (source) => joins(ad(source, 1998, 8300, 41825, { country: "FR" }), ad("b", 1998, 13358, 41825));
  assert(british("autouncle"));
  assert(!british("a"));
  const miles = ad("a", 2004, 40000, 14000, { image: "x.jpg" }), km = ad("b", 2004, 64374, 14000);
  assert.equal(groupListings([miles, km])[0].id, km.id);
});

test("an ad without a mileage needs the same price and two more facts", () => {
  const pair = (year, price, more, other = 2004, price2 = price) =>
    joins(ad("a", year, null, price, more), ad("b", other, 85429, price2, more));
  assert(pair(2004, 14450));
  assert(pair(2004, 14000, blue));
  assert(!pair(2004, 14000));
  assert(pair(null, 14450, blue));
  assert(!pair(null, 14450));
  assert(pair(null, 14450, {}, null));
  assert(!pair(2005, 14450, blue));
  assert(!pair(2004, 14450, blue, 2004, 14451));
  const bare = ad("a", 2004, null, 14450, { image: "x.jpg" }), full = ad("b", 2004, 85429, 14450);
  assert.equal(groupListings([bare, full])[0].id, full.id);
  const copy = ad("leparking", 2004, 85429, 14450);
  assert.equal(groupListings([copy, bare])[0].id, bare.id);
});

test("a Leparking copy under another country must be exact", () => {
  const pair = (km, price = 14450) => joins(ad("a", 2004, km, 14450, { country: "DE", currency: "EUR" }),
    ad("leparking", 2004, km, price, { country: "FR", currency: "EUR" }));
  assert(pair(85429));
  assert(!pair(89000));
  assert(!pair(85429, 14449));
});
