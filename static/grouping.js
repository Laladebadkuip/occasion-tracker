// One car advertised on several sites becomes one card. Plain browser script; node can require it for tests.
(function (root) {
  const MILE = 1.609344, PRICE_GAP = .07, KM_GAP = .003;
  // Sellers round: a round number of km or miles (converted to km, give or take 1) says little about identity.
  const isRound = (km) => [1000, 1000 * MILE].some((step) => km >= step - 1 && Math.abs(km - Math.round(Math.round(km / step) * step)) <= 1);
  // Estimated, empty and unknown paint is no evidence either way.
  const statedPaint = (ad) => ad.color_estimated || ad.color === "Unknown" ? "" : ad.color || "";
  const conflict = (a, b) => a && b && a !== b;
  const gap = (a, b) => Math.abs(a - b) / Math.max(a, b);

  /** 0: not the same car, 1: exact match, 2: looser match. Both ads already share country and currency. */
  function likeness(a, b, paint) {
    if (conflict(a.series, b.series)) return 0;
    const year = a.year && a.year === b.year, km = a.mileage === b.mileage, price = a.price === b.price;
    // AutoUncle repeats other sites, so it can list one car twice. Two ads on any other site are two cars.
    if (a.source === b.source && !(a.source === "autouncle" && year && km && !isRound(a.mileage) && paint(a))) return 0;
    if (a.source === b.source) return paint(a) === paint(b) && !conflict(a.drive, b.drive) && gap(a.price, b.price) <= PRICE_GAP ? 2 : 0;
    if (year && km && price) return 1;
    if (conflict(paint(a), paint(b)) || conflict(a.drive, b.drive)) return 0;
    // Without the price or the year to confirm it, a round mileage also needs the same advertised paint.
    const telling = km && (!isRound(a.mileage) || (paint(a) && paint(a) === paint(b)));
    if (year && telling && gap(a.price, b.price) <= PRICE_GAP) return 2;
    if (year && price && Math.min(a.mileage, b.mileage) >= 500 && gap(a.mileage, b.mileage) <= KM_GAP) return 2;
    return telling && price && !a.year !== !b.year ? 2 : 0;
  }

  // Prefer an ad with a price change, then one with a photo and fuller specifications.
  const quality = (ad) => (ad.previous_price != null && ad.previous_price !== ad.price ? 8 : 0)
    + (ad.image && ad.source !== "autowereld" ? 4 : 0) + (ad.power ? 2 : 0) + (ad.series ? 1 : 0);
  const byId = (a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

  // Group only after applying filters. Keep every source, price history and series tag intact.
  // manualPaint(ad) returns the color the user set for an ad, if any; it outranks the advertised one.
  function groupListings(rows, manualPaint = () => "") {
    const paint = (ad) => {
      const manual = manualPaint(ad);
      return manual ? (manual === "Unknown" ? "" : manual) : statedPaint(ad);
    };
    const buckets = new Map(), pairs = [], groupOf = new Map();
    for (const row of rows) {
      if (!row.active || row.auction || !row.country || !row.price || !row.currency || !(row.mileage > 0)) continue;
      const key = row.country + "|" + row.currency;
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(row);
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
    // A group sits where its first row was.
    const done = new Set(), cards = [];
    for (const row of rows) {
      const ads = groupOf.get(row);
      if (!ads) cards.push(row);
      else if (!done.has(ads)) {
        done.add(ads);
        ads.sort(byId);
        const best = ads.reduce((a, b) => quality(b) > quality(a) ? b : a);
        cards.push({ ...best, matches: ads.filter((ad) => ad !== best) });
      }
    }
    return cards;
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { groupListings };
  else root.groupListings = groupListings;
})(this);
