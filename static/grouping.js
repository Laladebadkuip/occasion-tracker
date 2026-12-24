// One car advertised on several sites becomes one card. Plain browser script; node can require it for tests.
(function (root) {
  const MILE = 1.609344, PRICE_GAP = .07, SURE_PRICE_GAP = .1, KM_GAP = .003, NO_YEAR_KM_GAP = .001;
  // At exactly the same price the mileage may differ more: a car is driven, and sellers round.
  const SAME_PRICE_KM_GAP = .02, SURE_KM_GAP = .04;
  // Sellers round: a round number of km or miles (converted to km, give or take 1) says little about identity.
  const isRound = (km) => [1000, 1000 * MILE].some((step) => km >= step - 1 && Math.abs(km - Math.round(Math.round(km / step) * step)) <= 1);
  // The same goes for a price in whole five hundreds.
  const oddPrice = (ad) => ad.price % 500 !== 0;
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
  // Leparking and Classic Trader show other currencies in EUR. Leparking's fixed rates differ from ours (server.py
  // TO_EUR) by 2.6% for GBP (1.2008 to 1.17) and 1.8% for CHF and SEK; the rest of the 3.5% covers rounding and drift.
  const RATE_GAP = .035;
  const priceGap = (a, b) => a.currency === b.currency ? gap(a.price, b.price)
    : a.price_eur && b.price_eur ? gap(a.price_eur, b.price_eur) : 1;
  const copied = (ad) => ad.source === "leparking";
  // These repeat other sites' ads, so each can list one car twice. On any other site two ads are two cars.
  const repeats = (ad) => ["leparking", "autouncle", "gaspedaal"].includes(ad.source);
  // One site takes the first registration, another the model year. A year 10 or 20 off has one digit wrong.
  const yearsApart = (a, b) => a.year && b.year ? Math.abs(a.year - b.year) : 0;
  const nearYears = (years) => years === 1 || years % 10 === 0;
  // Leparking names the region, other sites the town.
  const samePlace = (a, b) => copied(a) === copied(b) && !!a.city && !!b.city
    && a.city.trim().toLowerCase() === b.city.trim().toLowerCase();
  // Some sites show a mileage in miles as if it were km. Returns how far the two are from that exact ratio.
  const unitGap = (a, b) => Math.abs(Math.max(a.mileage, b.mileage) / Math.min(a.mileage, b.mileage) / MILE - 1);
  const UNIT_GAP = .025, EXACT_UNIT_GAP = .0005;
  // Leparking's French color "gris" covers both gray and silver, and sites mix the two up for one car.
  const isGray = (color) => color === "Gray" || color === "Silver";
  const sameKm = (a, b) => a.mileage >= 500 && a.mileage === b.mileage && !isRound(a.mileage);
  const paintConflict = (a, b, paint) => conflict(paint(a), paint(b))
    && !((copied(a) || copied(b) || sameKm(a, b)) && isGray(paint(a)) && isGray(paint(b)));
  const clash = (a, b, paint) => conflict(statedSeries(a), statedSeries(b)) || paintConflict(a, b, paint) || conflict(a.drive, b.drive);

  /** 0: not the same car, 1: exact match, 2: looser match, 3: across countries, or without a comparable mileage. */
  function likeness(a, b, paint) {
    const year = a.year && a.year === b.year, km = a.mileage === b.mileage;
    const price = a.currency === b.currency && a.price === b.price;
    // Only a full copy from the same town outweighs two stated series.
    if (conflict(statedSeries(a), statedSeries(b))) {
      return year && price && sameKm(a, b) && a.source !== b.source && a.country === b.country && samePlace(a, b) ? 2 : 0;
    }
    const differs = clash(a, b, paint), samePaint = !!paint(a) && paint(a) === paint(b);
    // AutoUncle never states the car's country and dealers advertise abroad, so only an exact copy counts there.
    if (a.country !== b.country) {
      if (!year || !price || differs || !(Math.min(a.mileage, b.mileage) >= 500)) return 0;
      if (!km) return [a, b].some((ad) => ad.source === "autouncle") && unitGap(a, b) <= EXACT_UNIT_GAP ? 3 : 0;
      return (!isRound(a.mileage) || samePaint) && (a.source !== b.source || repeats(a) || sameText(a, b)) ? 3 : 0;
    }
    if (a.source === b.source) {
      if (!repeats(a)) {
        return year && km && price && a.mileage >= 500 && !differs && sameText(a, b) && !conflict(a.seller, b.seller) ? 2 : 0;
      }
    } else if (year && km && price && a.mileage) return 1;
    if (differs) return 0;
    if (!a.mileage || !b.mileage) {
      // The price then needs two of these to confirm it.
      return price && !conflict(a.year, b.year) && (a.year === b.year) + samePaint + oddPrice(a) >= 2 ? 3 : 0;
    }
    // Two ads that agree on round numbers alone, on a site that repeats others, can still be two cars.
    if (a.source === b.source && km && isRound(a.mileage) && !samePaint && !oddPrice(a)) return 0;
    const years = yearsApart(a, b), nextYear = years === 1;
    if (years && km && price && a.mileage >= 100 && (nearYears(years) || sameKm(a, b))) return 2;
    if (Math.min(a.mileage, b.mileage) < 500) return 0;
    const near = (most) => gap(a.mileage, b.mileage) <= most, off = priceGap(a, b);
    if (a.currency !== b.currency) {
      // Country, year, mileage and price together allow a round mileage, but not without the same year.
      if (off > RATE_GAP) return 0;
      return year ? Math.abs(a.mileage - b.mileage) <= 1 ? 2 : 0 : sameKm(a, b) && (nextYear || !a.year !== !b.year) ? 2 : 0;
    }
    const town = samePlace(a, b);
    if (year && price) {
      const sure = samePaint || town, odd = oddPrice(a);
      if (near(sure || odd ? SURE_KM_GAP : SAME_PRICE_KM_GAP)) return 2;
      return unitGap(a, b) <= (sure || (odd && !isRound(a.mileage) && !isRound(b.mileage)) ? UNIT_GAP : EXACT_UNIT_GAP) ? 3 : 0;
    }
    if (year) {
      if (sameKm(a, b)) return off <= SURE_PRICE_GAP ? 2 : 0;
      if (off > PRICE_GAP) return 0;
      if (km) return a.source !== b.source && samePaint || town && !copied(a) ? 2 : 0;
      return near(KM_GAP) && town && !(isRound(a.mileage) && isRound(b.mileage)) ? 2 : 0;
    }
    if (nextYear) return sameKm(a, b) && off <= PRICE_GAP ? 2 : 0;
    if (!price || !a.year === !b.year) return 0;
    // Without the year to confirm it, a round mileage also needs the same advertised paint or an odd price.
    return km && (!isRound(a.mileage) || samePaint || oddPrice(a))
      || (near(NO_YEAR_KM_GAP) && !isRound(a.mileage) && !isRound(b.mileage)) ? 2 : 0;
  }

  // The ads of one car can differ a little from each other: an old price here, another build year there. An ad that
  // matches one of them may stand beside the rest when nothing contradicts it.
  function beside(a, b, paint) {
    if ((a.source === b.source && !repeats(a)) || clash(a, b, paint)) return false;
    if (!nearYears(yearsApart(a, b))) return false;
    const off = priceGap(a, b), km = !a.mileage || !b.mileage || gap(a.mileage, b.mileage) <= SURE_KM_GAP || unitGap(a, b) <= UNIT_GAP;
    if (a.country === b.country) return km && off <= SURE_PRICE_GAP;
    // AutoUncle may show a car under the wrong country.
    return a.year === b.year && off <= PRICE_GAP && (sameKm(a, b) || (km && [a, b].some((ad) => ad.source === "autouncle")));
  }

  // Prefer an ad with a price change, then one with a photo and fuller specifications.
  // A Leparking ad links through an extra site and may show a converted price, so it never leads a group.
  // An ad without a mileage, or with miles shown as km, only leads when the others are Leparking ads.
  const quality = (ad, most) => (copied(ad) ? -32 : 0) + (!ad.mileage || ad.mileage < most * .8 ? -16 : 0)
    + (ad.previous_price != null && ad.previous_price !== ad.price ? 8 : 0)
    + (ad.image && ad.source !== "autowereld" ? 4 : 0) + (ad.power ? 2 : 0) + (ad.series ? 1 : 0);
  const byId = (a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

  // The color used for matching: one the user set outranks the advertised one.
  // Returns a Map from each grouped row to its group's array.
  function groupRows(rows, manualPaint) {
    const paint = (ad) => {
      const manual = manualPaint(ad);
      return manual ? (manual === "Unknown" ? "" : manual) : statedPaint(ad);
    };
    const pairs = [], groupOf = new Map();
    const ads = rows.filter((row) => row.active && !row.auction && row.country && row.price && row.currency && !(row.mileage < 0))
      .sort((a, b) => (a.mileage || 0) - (b.mileage || 0) || byId(a, b));
    const compare = (x, y) => {
      const [a, b] = byId(x, y) < 0 ? [x, y] : [y, x], rank = likeness(a, b, paint);
      if (!rank) return;
      const km = !a.mileage || !b.mileage ? 0 : Math.min(gap(a.mileage, b.mileage), unitGap(a, b));
      pairs.push({ a, b, rank, copy: copied(a) || copied(b), off: priceGap(a, b) + km });
    };
    const closeBy = (x, y) => x.mileage && gap(x.mileage, y.mileage) <= KM_GAP;
    // Without the same price every rule needs mileages this close, so only near neighbours are compared.
    for (let i = 0; i < ads.length; i++) {
      for (let j = i + 1; j < ads.length && closeBy(ads[i], ads[j]); j++) compare(ads[i], ads[j]);
    }
    const byPrice = new Map();
    for (const ad of ads) {
      const key = ad.currency + ad.price, others = byPrice.get(key) || [];
      for (const other of others) if (!closeBy(other, ad)) compare(other, ad);
      byPrice.set(key, [...others, ad]);
    }
    // Originals before Leparking copies, so a copy never splits them. Then exact matches first, then the closest.
    // A merge needs every cross pair to match or stand beside each other, so chains cannot drift.
    pairs.sort((x, y) => x.copy - y.copy || x.rank - y.rank || x.off - y.off || byId(x.a, y.a) || byId(x.b, y.b));
    for (const { a, b } of pairs) {
      const left = groupOf.get(a) || [a], right = groupOf.get(b) || [b];
      if (left === right || !left.every((x) => right.every((y) => likeness(x, y, paint) || beside(x, y, paint)))) continue;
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
        const most = Math.max(...ads.map((ad) => ad.mileage || 0));
        const best = ads.reduce((a, b) => quality(b, most) > quality(a, most) ? b : a);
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
