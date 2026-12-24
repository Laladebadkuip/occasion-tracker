"use strict";

const { createHash } = require("node:crypto");
const { groupListings } = require("../static/grouping.js");
const { carName } = require("../static/names.js");
const presets = require("../static/presets.json");

const MAX_INDIVIDUAL = 3;
const INITIAL_SCAN_WINDOW = 3600;
const number = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });

const isRecord = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const isTimestamp = (value) => Number.isFinite(value) && value > 0;
const compareIds = (a, b) => a < b ? -1 : a > b ? 1 : 0;

function firstScanCutoff(car, since) {
  if (isTimestamp(car.first_scan)) return Math.max(since, car.first_scan);
  if (!isTimestamp(car.created)) return since;
  // A new search can finish long after creation. Its first published stock is the baseline.
  if (car.created >= since) return Infinity;
  // Older exports have only the creation time. Allow the same first hour as the dashboard.
  return Math.max(since, car.created + INITIAL_SCAN_WINDOW);
}

function plainText(value, limit) {
  if (typeof value !== "string") return "";
  const clean = value.replace(/\s+/gu, " ")
    .replace(/[\p{Cc}\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu, "").trim();
  const characters = Array.from(clean);
  return characters.length <= limit ? clean : characters.slice(0, limit - 1).join("").trimEnd() + "…";
}

function adUrl(value) {
  if (typeof value !== "string" || value.length > 1500 || !/^https:\/\//i.test(value) || /[\s\p{Cc}\\]/u.test(value)) return "";
  try {
    const url = new URL(value);
    return !url.username && !url.password && url.href.length <= 1500 ? url.href : "";
  } catch {
    return "";
  }
}

function tag(prefix, ids) {
  const fingerprint = createHash("sha256").update(JSON.stringify(ids)).digest("hex").slice(0, 24);
  return prefix + fingerprint;
}

function formattedPrice(ad) {
  if (!Number.isFinite(ad.price) || ad.price <= 0) return "";
  const currency = plainText(ad.currency, 3).toUpperCase();
  if (!/^[A-Z]{3}$/.test(currency)) return "";
  const amount = new Intl.NumberFormat("en-GB", {
    style: "currency", currency, maximumFractionDigits: 0,
  }).format(ad.price);
  if (!ad.auction) return amount;
  if (ad.price_type === "estimate") return amount + " estimate";
  if (ad.price_type === "bid") return amount + " bid";
  return amount;
}

function listingNotification(ad, countries) {
  const country = Object.hasOwn(countries, ad.country) ? countries[ad.country] : ad.country;
  const mileage = Number.isFinite(ad.mileage) && ad.mileage >= 0 ? number.format(ad.mileage) + " km" : "";
  return {
    title: plainText(ad.name, 64) || "New car listing",
    body: [formattedPrice(ad), mileage, plainText(country, 28), plainText(ad.source_name || ad.source, 28)]
      .filter(Boolean).join(" · ") || "Tap to view the listing.",
    url: ad.url,
    tag: tag("listing-", [ad.id]),
  };
}

function buildNotifications(state, since, alertsOff = []) {
  if (!isTimestamp(since)) throw new TypeError("Notification cutoff must be a positive timestamp in seconds");
  if (!isRecord(state) || !Array.isArray(state.cars) || !isRecord(state.listings)) {
    throw new TypeError("Expected exported cars and listings");
  }

  const seenBefore = new Set();
  const newlySeen = new Set();
  const active = new Map();
  const generated = isTimestamp(state.generated) ? state.generated : Infinity;
  // A muted search counts as not saved at all.
  const muted = new Set(Array.isArray(alertsOff) ? alertsOff.map(String) : []);
  const cars = state.cars.filter((car) => isRecord(car) && (typeof car.id === "string" || Number.isSafeInteger(car.id)) &&
      !muted.has(String(car.id)))
    .sort((a, b) => compareIds(String(a.id), String(b.id)));

  for (const car of cars) {
    if (!Object.hasOwn(state.listings, car.id) || !Array.isArray(state.listings[car.id])) continue;
    const cutoff = firstScanCutoff(car, since);
    // Match the dashboard's default "Hide non-model" rule (parts, other models, etc.).
    const model = [car.make, car.model].map((s) => String(s || "").trim().toLowerCase()).join("|");
    const preset = Object.keys(presets).find((key) => key.toLowerCase() === model);
    const excluded = presets[preset]?.exclude_match || [];
    for (const ad of state.listings[car.id]) {
      if (!isRecord(ad) || typeof ad.id !== "string" || !ad.id || !isTimestamp(ad.first_seen) || ad.first_seen > generated) continue;
      if (ad.first_seen <= since) seenBefore.add(ad.id);
      if ((ad.active !== 1 && ad.active !== true) || ad.sale_state === "sold" || ad.price_type === "sold") continue;
      const text = ` ${[ad.title, ad.version].filter(Boolean).join(" ")} `.toLowerCase();
      if (excluded.some((term) => text.includes(term.toLowerCase()))) continue;
      if (ad.first_seen > cutoff) newlySeen.add(ad.id);

      const current = { ...ad, url: adUrl(ad.url), name: carName(ad, car.make, car.model, excluded) };
      const previous = active.get(ad.id);
      if (!previous || (current.url && !previous.url) ||
          (Boolean(current.url) === Boolean(previous.url) && current.last_seen > previous.last_seen)) {
        active.set(ad.id, current);
      }
    }
  }

  if (!newlySeen.size) return [];
  const selected = [];
  for (const card of groupListings([...active.values()])) {
    const ads = [card, ...(Array.isArray(card.matches) ? card.matches : [])];
    if (ads.some((ad) => seenBefore.has(ad.id))) continue;
    const link = ads.find((ad) => ad.url && newlySeen.has(ad.id));
    if (link) selected.push(link);
  }
  selected.sort((a, b) => b.first_seen - a.first_seen || compareIds(a.id, b.id));

  const countries = isRecord(state.countries) ? state.countries : {};
  if (selected.length <= MAX_INDIVIDUAL) return selected.map((ad) => listingNotification(ad, countries));
  const names = selected.slice(0, 2).map((ad) => plainText(ad.name, 36) || "New listing");
  return [{
    title: `${selected.length} new car listings`,
    body: `${names.join(" · ")} · +${selected.length - names.length} more`,
    url: "./",
    tag: tag("listings-", selected.map((ad) => ad.id)),
  }];
}

module.exports = { buildNotifications };
