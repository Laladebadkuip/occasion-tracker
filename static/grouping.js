// One car advertised on several sites becomes one card. Plain browser script; node can require it for tests.
(function (root) {
  const MILE = 1.609344, PRICE_GAP = .07, KM_GAP = .003, NO_YEAR_KM_GAP = .001;
  // Sellers round: a round number of km or miles (converted to km, give or take 1) says little about identity.
  const isRound = (km) => [1000, 1000 * MILE].some((step) => km >= step - 1 && Math.abs(km - Math.round(Math.round(km / step) * step)) <= 1);
  // Estimated, empty and unknown paint is no evidence either way.
  const statedPaint = (ad) => ad.color_estimated || ad.color === "Unknown" ? "" : ad.color || "";
  const conflict = (a, b) => a && b && a !== b;
  // A series estimated from the build year is no evidence either.
  const statedSeries = (ad) => ad.series_estimated ? "" : ad.series || "";
  // One site's identical text can only mark a repost when it says more than make and model.
  const words = (ad) => `${ad.title || ""} ${ad.version || ""}`.split(/\s+/)
    .filter((w) => /[a-z0-9]/i.test(w) && !/^(19|20)\d\d$/.test(w)).length;
  const sameText = (a, b) => ["title", "version"].every((k) => (a[k] || "").toLowerCase() === (b[k] || "").toLowerCase())
    && words(a) >= 3;
  const gap = (a, b) => Math.abs(a - b) / Math.max(a, b);

  /** 0: not the same car, 1: exact match, 2: looser match, 3: across countries. Both ads already share the currency. */
  function likeness(a, b, paint) {
    if (conflict(statedSeries(a), statedSeries(b))) return 0;
    const year = a.year && a.year === b.year, km = a.mileage === b.mileage, price = a.price === b.price;
    const abroad = a.country !== b.country, differs = conflict(paint(a), paint(b)) || conflict(a.drive, b.drive);
    // AutoUncle never states the car's country and dealers advertise abroad, so only an exact copy counts there.
    const copy = year && km && price && a.mileage >= 500 && !differs
      && (!isRound(a.mileage) || (paint(a) && paint(a) === paint(b)));
    if (a.source === b.source) {
      // AutoUncle repeats other sites, so it can list one car twice.
      if (a.source === "autouncle") {
        if (copy || abroad) return copy ? (abroad ? 3 : 2) : 0;
        return year && km && !isRound(a.mileage) && paint(a) && paint(a) === paint(b) && !conflict(a.drive, b.drive)
          && gap(a.price, b.price) <= PRICE_GAP ? 2 : 0;
      }
      // Two ads on any other site are two cars, unless one is plainly posted twice.
      if (!(year && km && price && a.mileage >= 500 && !differs && sameText(a, b))) return 0;
      if (abroad) return copy ? 3 : 0;
      return conflict(a.seller, b.seller) ? 0 : 2;
    }
    if (abroad) return copy ? 3 : 0;
    if (year && km && price) return 1;
    if (differs) return 0;
    // Without the price or the year to confirm it, a round mileage also needs the same advertised paint.
    const telling = km && (!isRound(a.mileage) || (paint(a) && paint(a) === paint(b)));
    if (year && telling && gap(a.price, b.price) <= PRICE_GAP) return 2;
    const near = (most) => Math.min(a.mileage, b.mileage) >= 500 && gap(a.mileage, b.mileage) <= most;
    if (year && price && near(KM_GAP)) return 2;
    if (!price || !a.year === !b.year) return 0;
    return telling || (near(NO_YEAR_KM_GAP) && !isRound(a.mileage) && !isRound(b.mileage)) ? 2 : 0;
  }

  // Prefer an ad with a price change, then one with a photo and fuller specifications.
  const quality = (ad) => (ad.previous_price != null && ad.previous_price !== ad.price ? 8 : 0)
    + (ad.image && ad.source !== "autowereld" ? 4 : 0) + (ad.power ? 2 : 0) + (ad.series ? 1 : 0);
  const byId = (a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

  // The color used for matching: one the user set outranks the advertised one.
  // Returns a Map from each grouped row to its group's array.
  function groupRows(rows, manualPaint) {
    const paint = (ad) => {
      const manual = manualPaint(ad);
      return manual ? (manual === "Unknown" ? "" : manual) : statedPaint(ad);
    };
    const buckets = new Map(), pairs = [], groupOf = new Map();
    for (const row of rows) {
      if (!row.active || row.auction || !row.country || !row.price || !row.currency || !(row.mileage > 0)) continue;
      if (!buckets.has(row.currency)) buckets.set(row.currency, []);
      buckets.get(row.currency).push(row);
    }
    for (const ads of buckets.values()) {
      ads.sort((a, b) => a.mileage - b.mileage || byId(a, b));
      // Every rule needs mileages within KM_GAP, so only near neighbours are compared.
      for (let i = 0; i < ads.length; i++) {
        for (let j = i + 1; j < ads.length && gap(ads[i].mileage, ads[j].mileage) <= KM_GAP; j++) {
          const [a, b] = byId(ads[i], ads[j]) < 0 ? [ads[i], ads[j]] : [ads[j], ads[i]];
          const rank = likeness(a, b, paint);
          if (rank) pairs.push({ a, b, rank, off: gap(a.price, b.price) + gap(a.mileage, b.mileage) });
        }
      }
    }
    // Exact matches first, then the closest. A merge needs every cross pair to match, so chains cannot drift.
    pairs.sort((x, y) => x.rank - y.rank || x.off - y.off || byId(x.a, y.a) || byId(x.b, y.b));
    for (const { a, b } of pairs) {
      const left = groupOf.get(a) || [a], right = groupOf.get(b) || [b];
      if (left === right || !left.every((x) => right.every((y) => likeness(x, y, paint)))) continue;
      const merged = [...left, ...right];
      for (const ad of merged) groupOf.set(ad, merged);
    }
    for (const ads of new Set(groupOf.values())) ads.sort(byId);
    return groupOf;
  }

  // Group only after applying filters. Keep every source, price history and series tag intact.
  // manualPaint(ad) returns the color the user set for an ad, if any.
  function groupListings(rows, manualPaint = () => "") {
    const groupOf = groupRows(rows, manualPaint);
    // A group sits where its first row was.
    const done = new Set(), cards = [];
    for (const row of rows) {
      const ads = groupOf.get(row);
      if (!ads) cards.push(row);
      else if (!done.has(ads)) {
        done.add(ads);
        const best = ads.reduce((a, b) => quality(b) > quality(a) ? b : a);
        cards.push({ ...best, matches: ads.filter((ad) => ad !== best) });
      }
    }
    return cards;
  }

  // Ad id -> every ad of the same car (itself included, sorted by id), only for cars with 2+ ads.
  function sameCarAds(rows, manualPaint = () => "") {
    return new Map([...groupRows(rows, manualPaint)].map(([ad, ads]) => [ad.id, ads]));
  }

  // Fields to overlay on a row from the other ads of its car. ads is its sameCarAds entry, if any.
  function sharedFacts(row, ads) {
    const facts = {};
    if (!ads) return facts;
    if (!statedSeries(row)) {
      const stated = ads.filter(statedSeries).sort(byId);
      if (stated.length && stated.every((ad) => ad.series === stated[0].series)) {
        const best = stated.find((ad) => ad.group) || stated[0];
        // The same series keeps the row's own group.
        Object.assign(facts, row.series === best.series ? {} : { series: best.series, engine: best.engine,
          group: best.group, group_label: best.group_label }, { series_estimated: false });
      }
    }
    if (row.source === "autouncle") {
      const countries = new Set(ads.filter((ad) => ad.source !== "autouncle").map((ad) => ad.country));
      const [country] = countries;
      if (countries.size === 1 && country && country !== row.country) Object.assign(facts, { country, city: "" });
    }
    return facts;
  }

  const api = { groupListings, sameCarAds, sharedFacts };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else Object.assign(root, api);
})(this);
