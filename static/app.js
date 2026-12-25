"use strict";

/* ------------------------------------------------------------------ helpers */
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = new Intl.NumberFormat("en-GB");
const SYMBOL = { EUR: "€", GBP: "£", CHF: "CHF ", USD: "$", SEK: "SEK ", DKK: "DKK ", PLN: "PLN ", HUF: "HUF ", RON: "RON ", BGN: "BGN " };
const money = (v, cur = "EUR") => (v == null ? "–" : `${SYMBOL[cur] ?? cur + " "}${nf.format(Math.round(v))}`);
const eur = (v) => money(v, "EUR");
/** Inline SVG flag (HTML string). Windows cannot render emoji flags. */
const flag = (iso) => (iso && typeof window.flagSvg === "function" ? window.flagSvg(String(iso).toUpperCase()) : "");

function ago(ts) {
  if (!ts) return "never";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}
const fmtDate = (ts, withTime = true) =>
  new Date(ts * 1000).toLocaleString("en-GB", withTime ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", year: "numeric" });

/* ------------------------------------------------------------------ backend adapter
   Local mode: talks to server.py (/api/*).
   GitHub mode: reads JSON from the `data` branch, writes config.json through the GitHub API. */
const GH = {
  on: false,
  config: null, configVersion: 0, stateJson: null, meta: null, hist: new Map(), graceUntil: 0,
  get token() { return localStorage.getItem("ot_token") || ""; },
  get owner() {
    return localStorage.getItem("ot_owner") || (location.hostname.endsWith(".github.io") ? location.hostname.split(".")[0] : "");
  },
  get repo() { return localStorage.getItem("ot_repo") || location.pathname.split("/")[1] || ""; },
};
/** What you set on listings yourself, each stored per saved search. */
const SAVED = ["color_overrides", "listing_overrides", "favorites", "pins"];
const readOnly = () => GH.on && !GH.token;

const modeReady = (async () => {
  const localish = location.port === "8642" || ["localhost", "127.0.0.1"].includes(location.hostname);
  if (localish) {
    try {
      const r = await fetch("/api/state");
      if (r.ok) { await r.clone().json(); return; }
    } catch (e) { /* not the local server */ }
  }
  GH.on = true;
})();

async function localApi(path, opts) {
  const res = await fetch("/api/" + path, {
    method: opts.method || "GET",
    headers: opts.body ? { "Content-Type": "application/json" } : {},
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

const ghHeaders = (accept) => ({ Accept: accept, "X-GitHub-Api-Version": "2022-11-28", ...(GH.token ? { Authorization: `Bearer ${GH.token}` } : {}) });
const ghRepoUrl = () => `https://api.github.com/repos/${encodeURIComponent(GH.owner)}/${encodeURIComponent(GH.repo)}`;
function ghCheckRepo() {
  if (!GH.owner || !GH.repo) throw new Error("Set the GitHub owner and repository in Settings first.");
}
async function ghFail(res, what) {
  const j = await res.json().catch(() => ({}));
  if (res.status === 401) return new Error("GitHub rejected the token. Check it in Settings.");
  if (res.status === 403 || res.status === 429) return new Error(j.message ? `GitHub: ${j.message}` : "GitHub refused the request (rate limit or permissions).");
  return new Error(j.message ? `${what}: ${j.message}` : `${what} failed (${res.status})`);
}

/** Read a JSON file from the data branch. Returns null when it does not exist. */
async function ghRead(path) {
  ghCheckRepo();
  const p = path.split("/").map(encodeURIComponent).join("/");
  let res;
  if (GH.token) res = await fetch(`${ghRepoUrl()}/contents/${p}?ref=data`, { headers: ghHeaders("application/vnd.github.raw+json"), cache: "no-store" });
  else res = await fetch(`https://raw.githubusercontent.com/${encodeURIComponent(GH.owner)}/${encodeURIComponent(GH.repo)}/data/${p}?t=${Date.now()}`, { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw await ghFail(res, `Could not read ${path}`);
  return res.json();
}

const b64enc = (str) => { let s = ""; for (const b of new TextEncoder().encode(str)) s += String.fromCharCode(b); return btoa(s); };
const b64dec = (b64) => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\s/g, "")), (c) => c.charCodeAt(0)));

/** Read-modify-write config.json on the data branch (retries once on a sha conflict). */
async function ghUpdateConfig(mutate, attempt = 0) {
  ghCheckRepo();
  const url = `${ghRepoUrl()}/contents/config.json`;
  const cur = await fetch(`${url}?ref=data&t=${Date.now()}`, { headers: ghHeaders("application/vnd.github+json"), cache: "no-store" });
  let cfg = { interval: "hour", cars: [] }, sha;
  if (cur.ok) {
    const j = await cur.json();
    sha = j.sha;
    cfg = JSON.parse(b64dec(j.content || ""));
  } else if (cur.status !== 404) throw await ghFail(cur, "Could not read config.json");
  cfg.cars = cfg.cars || [];
  const result = mutate(cfg);
  const put = await fetch(url, {
    method: "PUT", headers: { ...ghHeaders("application/vnd.github+json"), "Content-Type": "application/json" },
    body: JSON.stringify({ message: "Update config from dashboard", content: b64enc(JSON.stringify(cfg, null, 2) + "\n"), ...(sha ? { sha } : {}), branch: "data" }),
  });
  if ((put.status === 409 || put.status === 422) && attempt === 0) return ghUpdateConfig(mutate, 1);
  if (!put.ok) throw await ghFail(put, "Could not save");
  GH.config = cfg;
  GH.configVersion++;
  return result;
}

async function ghDispatch(carId) {
  ghCheckRepo();
  const res = await fetch(`${ghRepoUrl()}/actions/workflows/collect.yml/dispatches`, {
    method: "POST", headers: { ...ghHeaders("application/vnd.github+json"), "Content-Type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { force: "true", car: carId ? String(carId) : "" } }),
  });
  if (!res.ok) throw new Error("Saved, but could not start a scan: " + (await ghFail(res, "Dispatch")).message);
  GH.graceUntil = Date.now() + 20000;
}

async function ghIsRefreshing() {
  if (!GH.token) return false;
  if (Date.now() < GH.graceUntil) return true;
  try {
    for (const status of ["in_progress", "queued"]) {
      const res = await fetch(`${ghRepoUrl()}/actions/workflows/collect.yml/runs?status=${status}&per_page=1&t=${Date.now()}`, { headers: ghHeaders("application/vnd.github+json"), cache: "no-store" });
      if (res.ok && (await res.json()).total_count > 0) return true;
    }
  } catch (e) { /* ignore */ }
  return false;
}

async function ghMeta() {
  if (GH.meta) return GH.meta;
  try {
    const r = await fetch("meta.json", { cache: "no-cache" });
    if (r.ok) GH.meta = await r.json();
  } catch (e) { /* optional */ }
  return GH.meta || {};
}

async function ghState() {
  const version = GH.configVersion;
  const [cfg, st, meta, refreshing] = await Promise.all([ghRead("config.json"), ghRead("state.json"), ghMeta(), ghIsRefreshing()]);
  // A poll started before a successful edit must not undo it.
  if (version === GH.configVersion) GH.config = cfg || { interval: "hour", cars: [] };
  if (!st || st.generated !== GH.stateJson?.generated) GH.hist.clear();
  GH.stateJson = st;
  const byId = new Map((st?.cars || []).map((c) => [c.id, c]));
  const cars = (GH.config.cars || []).map((c) => {
    const s = byId.get(c.id);
    const base = { id: c.id, make: c.make, model: c.model, label: c.label, name: c.label || [c.make, c.model].filter(Boolean).join(" ") || "Car" };
    if (s) return { ...s, ...base, active: s.active ?? 0, median_price: s.median_price ?? null, min_price: s.min_price ?? null, source_status: s.source_status || [], has_error: !!s.has_error };
    return { ...base, active: 0, median_price: null, min_price: null, source_status: [], has_error: false, waiting: true, last_run: null };
  });
  const pick = (k) => st?.[k] && (Array.isArray(st[k]) ? st[k].length : Object.keys(st[k]).length) ? st[k] : meta[k] || (k === "sources" ? [] : {});
  // A deployment can add sites before the next collector export.
  const catalog = new Map((meta.sources || []).map((site) => [site.key, site]));
  for (const site of st?.sources || []) {
    catalog.set(site.key, { ...catalog.get(site.key), ...site });
  }
  const sources = [...catalog.values()];
  for (const car of cars) {
    const results = new Map(car.source_status.map((row) => [row.key, row]));
    for (const site of sources) {
      if (!results.has(site.key)) results.set(site.key, { key: site.key, name: site.name, covered: true, state: null, pending: true });
    }
    car.source_status = [...results.values()];
  }
  return {
    interval: GH.config.interval === "minute" ? "15min" : GH.config.interval || "hour",
    color_overrides: GH.config.color_overrides,
    listing_overrides: GH.config.listing_overrides,
    favorites: GH.config.favorites,
    pins: GH.config.pins,
    last_refresh: st?.last_refresh ?? null,
    generated: st?.generated || null,
    refreshing, cars,
    countries: pick("countries"), sources, fuels: pick("fuels"), rates: pick("rates"),
  };
}

async function ghHistory(carId) {
  if (!GH.hist.has(carId)) GH.hist.set(carId, (await ghRead(`history/${carId}.json`)) || { snapshots: [], prices: {} });
  return GH.hist.get(carId);
}

function ghCleanCar(b, id) {
  return { id, make: (b.make || "").trim(), model: (b.model || "").trim(), label: (b.label || "").trim() };
}

async function ghApi(path, opts) {
  const method = opts.method || "GET";
  const [p, query = ""] = path.split("?");
  const seg = p.split("/");
  const write = method !== "GET";
  if (write && !GH.token) throw new Error("Add a GitHub token in Settings to make changes.");
  if (p === "state" && method === "GET") return ghState();
  if (p === "settings" && method === "PUT") {
    await ghUpdateConfig((cfg) => { cfg.interval = opts.body.interval; });
    return ghState();
  }
  if (p === "refresh" && method === "POST") { await ghDispatch(""); return { ok: true }; }
  if (p === "cars" && method === "POST") {
    const id = Date.now();
    await ghUpdateConfig((cfg) => { cfg.cars.push(ghCleanCar(opts.body, id)); });
    await ghDispatch(id);
    return { id };
  }
  if (seg[0] === "cars" && seg.length === 2 && method === "PUT") {
    const id = Number(seg[1]);
    await ghUpdateConfig((cfg) => { cfg.cars = cfg.cars.map((c) => (c.id === id ? { ...ghCleanCar(opts.body, id) } : c)); });
    await ghDispatch(id);
    return { ok: true };
  }
  if (seg[0] === "cars" && seg.length === 2 && method === "DELETE") {
    const id = Number(seg[1]);
    await ghUpdateConfig((cfg) => {
      cfg.cars = cfg.cars.filter((c) => c.id !== id);
      for (const key of SAVED) if (cfg[key]) delete cfg[key][id];
    });
    return { ok: true };
  }
  if (seg[0] === "cars" && seg[2] === "listings" && seg.length === 3) {
    const rows = GH.stateJson?.listings?.[seg[1]] || [];
    const all = new URLSearchParams(query).get("show") === "all";
    return { listings: all ? rows : rows.filter((l) => l.active) };
  }
  if (seg[0] === "cars" && seg[2] === "history" && seg.length === 3) return ghHistory(seg[1]);
  if (seg[0] === "cars" && seg[2] === "listings" && seg[4] === "history") {
    return { prices: (await ghHistory(seg[1])).prices?.[decodeURIComponent(seg[3])] || [] };
  }
  throw new Error(`Not available here: ${path}`);
}

async function api(path, opts = {}) {
  await modeReady;
  if (GH.on) return ghApi(path, opts);
  const data = await localApi(path, opts);
  if (path === "state") Object.assign(data, localCorrections());
  return data;
}

/* toast + read-only prompt */
let toastTimer;
function toast(msg) {
  let t = $("#toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; t.className = "toast"; t.setAttribute("role", "status"); document.body.appendChild(t); }
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 4500);
}
/** In GitHub mode without a token: explain and open settings. Returns true when the action must stop. */
function needToken() {
  if (!readOnly()) return false;
  toast("This page is read-only. Add a GitHub token to make changes.");
  openSettings();
  return true;
}
const afterWrite = () => { toast("Saved. Scanning now, results appear in a few minutes."); schedulePoll(GH.on ? 20000 : 1500); };

function openSettings() {
  const f = $("#settings-form").elements;
  f.token.value = GH.token;
  f.owner.value = GH.owner;
  f.repo.value = GH.repo;
  $("#settings-msg").textContent = "";
  openDialog($("#settings-dialog"));
}
$("#settings").onclick = openSettings;
$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target.elements;
  const set = (k, v) => (v.trim() ? localStorage.setItem(k, v.trim()) : localStorage.removeItem(k));
  set("ot_token", f.token.value); set("ot_owner", f.owner.value); set("ot_repo", f.repo.value);
  closeDialog($("#settings-dialog"));
  GH.stateJson = null; GH.hist.clear();
  renderTop();
  await refreshState();
});
$("#token-remove").onclick = () => {
  localStorage.removeItem("ot_token");
  $("#settings-form").elements.token.value = "";
  $("#settings-msg").textContent = "Token removed from this device.";
  renderTop();
};

modeReady.then(() => {
  if (!GH.on) return;
  $("#settings").hidden = false;
  const sel = $("#interval");
  sel.innerHTML = '<option value="15min">Every 15 min</option><option value="hour">Every hour</option><option value="day">Every day</option><option value="manual">Only manually</option>';
  sel.title = "GitHub runs the check; it can be a few minutes late";
});


/* ------------------------------------------------------------------ icons */
const ICON = {
  grid: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
  list: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M9 4v6m0 4v6"/></svg>',
  compact: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12"/></svg>',
  year: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M8 15h2m4 0h2"/></svg>',
  mileage: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19a10 10 0 1 1 16 0H4ZM12 15l4-6M6 12l1 .5M12 6v1m6 5-1 .5"/><circle cx="12" cy="15" r="1"/></svg>',
  power: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 2-11 12h8l-1 8 11-12h-8z"/></svg>',
  clock: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  price: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6.5a7.5 7.5 0 1 0 0 11M3.5 10.3h9.5M3.5 13.7h9.5"/></svg>',
  tag: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 4.5v7.6l8.6 8.4 8.4-8.4-8.6-8.6H4.5a1 1 0 0 0-1 1z"/><circle cx="8.2" cy="8.2" r="1.3"/></svg>',
  globe: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3.5 9.5h17m-17 5h17"/></svg>',
  site: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M3 9.5h18M6.3 7h.1m2.9 0h.1"/></svg>',
  fuel: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 20.5V5a1.5 1.5 0 0 1 1.5-1.5h6A1.5 1.5 0 0 1 14 5v15.5m-10.5 0h12M5 10.5h9M14 9h2.5l3 3v5.5a1.5 1.5 0 0 1-3 0V14H14"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8"/></svg>',
  chart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19h16M5 15l4-4 3 3 6-7"/></svg>',
  chev: '<svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10l5 5 5-5"/></svg>',
  check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  edit: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4"/></svg>',
  restore: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4.5V10h5.5M4.6 10a8 8 0 1 1-.3 4.5"/></svg>',
  plus: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
  car: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 15l1.6-4.6A2 2 0 0 1 8.5 9h7a2 2 0 0 1 1.9 1.4L19 15M4 15h16v3H4zM7 18v1.5M17 18v1.5"/></svg>',
  search: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/></svg>',
  filter: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10m-7 6h4"/></svg>',
  gavel: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m13 5 6 6M9 9l6 6M14.5 3.5l6 6M7.5 10.5l6 6M11.5 12.5 4 20M13 21h8"/></svg>',
  heart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.2 4.6 12.9a4.7 4.7 0 0 1 6.6-6.7l.8.8.8-.8a4.7 4.7 0 0 1 6.6 6.7z"/></svg>',
  pin: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8.5 3.5h7M9.5 3.5v6L6 13.5v1.5h12v-1.5l-3.5-4v-6M12 15v6"/></svg>',
  photo: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M20.5 16l-5-5-8 8"/></svg>',
};

/* ------------------------------------------------------------------ presets (static/presets.json) */
let PRESETS = {};
const presetsReady = fetch("presets.json")
  .then((r) => (r.ok ? r.json() : {}))
  .catch(() => ({}))
  .then((p) => { PRESETS = p && typeof p === "object" ? p : {}; });

/** The preset for a make|model (case-insensitive), or null. */
function presetFor(make, model) {
  const want = `${(make || "").trim()}|${(model || "").trim()}`.toLowerCase();
  if (want === "|") return null;
  for (const [key, v] of Object.entries(PRESETS)) if (key !== "_generic" && key.toLowerCase() === want) return { key, ...v };
  return null;
}
const listingText = (l) => ` ${[l.title, l.version].filter(Boolean).join(" ")} `.toLowerCase();
const matchesAny = (text, arr) => (arr || []).some((m) => text.includes(String(m).toLowerCase()));

/** Typical price band (EUR) for a listing from its server-assigned series, or null. */
function typicalBand(P, l) {
  const b = P?.price_bands?.[l.series];
  return b ? { lo: b[0], hi: b[1], label: l.series } : null;
}

/* ------------------------------------------------------------------ source status */
/** Normalise a source's state; older data (no `state`) is derived from error/count. */
function srcState(s) {
  if ("state" in s) return s.state ?? null;
  if (!s.covered) return "off";
  if (s.last_run == null) return null;
  if (s.error) return /http (401|403|429|503)|blocked|bot check/i.test(s.error) ? "blocked" : "broken";
  return s.count ? "ok" : "empty";
}
function srcMessage(s, state) {
  if (s.via && ["ok", "empty"].includes(state)) return `${nf.format(s.count || 0)} · ${s.via}`;
  if (state === "ok") return `${nf.format(s.count || 0)} found`;
  if (state === "empty") return s.past ? `No lots now · ${nf.format(s.past)} result${s.past === 1 ? "" : "s"}` : "No matching cars";
  if (state === "off") return "Awaiting collection";
  if (state == null) return S.state?.refreshing ? "Checking…" : "Waiting";
  let m = String(s.message || s.error || (state === "blocked" ? "Blocked" : "Not working")).replace(/(Try (again later|a slower refresh interval)\.|The tracker needs an update\.)/g, "").trim();
  if (s.name && m.toLowerCase().startsWith(s.name.toLowerCase() + " ")) m = m.slice(s.name.length + 1);
  const code = m.match(/HTTP (\d{3})/);
  if (state === "blocked") return code ? `Blocked · HTTP ${code[1]}` : "Blocked this time";
  m = m.replace(/\.$/, "");
  return m.charAt(0).toUpperCase() + m.slice(1);
}
const STATE_LABEL = { ok: "OK", empty: "Nothing found", blocked: "Blocked", broken: "Not working", off: "Off" };

/* ------------------------------------------------------------------ state */
const VIEWS = { grid: "Grid", list: "Stacked", compact: "Compact" };
const savedView = localStorage.getItem("listing-view");
const S = {
  view: Object.hasOwn(VIEWS, savedView) ? savedView : "grid",
  state: null,
  carId: Number(localStorage.getItem("car")) || null,
  tab: location.hash === "#history" ? "history" : "listings",
  sort: localStorage.getItem("sort") || "newest",
  showSold: false,
  groupMatches: localStorage.getItem("group-matches") !== "false",
  listings: [],
  history: [],
  loading: false,
  editing: null,
  lastRefreshing: false,
  openPop: null,
  lastErr: "",
};
const car = () => S.state?.cars.find((c) => c.id === S.carId);

/* Keep typing, polling and resizes instant. Only explicit actions call these helpers.
   State always changes at once; the motion is only decoration on top. */
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
const EASE_OUT = "cubic-bezier(.2, .75, .25, 1)"; // --ease-out
// Safari only shows :active on touch screens once something listens for touches.
document.addEventListener("touchstart", () => {}, { passive: true });

function enter(el, from, duration) {
  if (reduceMotion.matches || !el?.animate) return;
  el.animate([{ ...from, offset: 0 }], { id: "enter", duration, easing: EASE_OUT });
}

// The element is already closed. The "leaving" class keeps it painted, out of reach, while it fades.
function stopLeaving(el) {
  if (!el.classList.contains("leaving")) return;
  el.classList.remove("leaving");
  el.inert = false;
  el.removeAttribute("aria-hidden");
  for (const effect of el.getAnimations()) if (effect.id === "leave") effect.cancel();
}
function leave(el, done) {
  stopLeaving(el);
  if (reduceMotion.matches || !el.animate) return done?.();
  el.classList.add("leaving");
  el.inert = true;
  el.setAttribute("aria-hidden", "true");
  el.animate([{ opacity: 0, transform: "translateY(6px) scale(.985)" }], { id: "leave", duration: 150, easing: "ease-out", fill: "forwards" })
    .onfinish = () => { stopLeaving(el); done?.(); };
}

const closedHere = new WeakSet(); // their close event needs no second fade
function openDialog(dialog) {
  stopLeaving(dialog);
  dialog.showModal();
}
function closeDialog(dialog) {
  if (!dialog.open) return;
  const scroll = dialog.scrollTop;
  closedHere.add(dialog);
  dialog.close();
  leave(dialog);
  dialog.scrollTop = scroll;
}

// The selected background is a pseudo element of the button. The new one starts where the old one was.
const boxOf = (el) => el && { left: el.offsetLeft - el.parentElement.offsetLeft, top: el.offsetTop - el.parentElement.offsetTop, width: el.offsetWidth, height: el.offsetHeight };
function travel(from, button, pseudoElement = "::before") {
  if (reduceMotion.matches || !from || !button?.animate) return;
  const to = boxOf(button), base = getComputedStyle(button, pseudoElement);
  const sides = { left: from.left - to.left, right: to.left + to.width - from.left - from.width };
  if (pseudoElement === "::before") Object.assign(sides, { top: from.top - to.top, bottom: to.top + to.height - from.top - from.height });
  const start = Object.fromEntries(Object.entries(sides).map(([side, by]) => [side, `${parseFloat(base[side]) + by}px`]));
  button.animate([{ ...start, offset: 0 }], { id: "highlight", duration: 240, easing: EASE_OUT, pseudoElement });
}

/** Where the cards in view are drawn right now, by listing. */
function cardRects() {
  const rects = new Map();
  if (reduceMotion.matches) return rects;
  for (const card of document.querySelectorAll("#results .card[data-id]")) {
    const box = card.getBoundingClientRect();
    if (box.top >= innerHeight) break;
    if (box.bottom > 0) rects.set(card.dataset.id, box);
  }
  return rects;
}

// A search can have hundreds of cards, so only those in view move. Cards that stay glide from
// their old place, others fade in. Hit targets are right again within a quarter second.
function moveCards(grid, before) {
  const cards = [...grid.children];
  // Cards not yet painted only have a guessed height, which would put the rows below in the wrong place.
  // Say so before the first position is read, and until they are painted, to lay out only once.
  const head = cards.slice(0, 16);
  for (const card of head) card.classList.add("measuring");
  requestAnimationFrame(() => requestAnimationFrame(() => head.forEach((card) => card.classList.remove("measuring"))));
  for (const effect of document.getAnimations()) if (effect.id === "reveal") effect.cancel();
  // When no card stays, start half visible, or the whole list would blink.
  const opacity = head.some((card) => before.has(card.dataset.id)) ? 0 : .4;
  let shown = 0, fresh = 0;
  for (const card of cards) {
    const now = card.getBoundingClientRect();
    if (now.top >= innerHeight || shown === 12) break;
    if (now.bottom <= 0 || card.classList.contains("editing")) continue;
    shown++;
    const old = before.get(card.dataset.id);
    if (old) {
      card.animate([{ transform: `translate(${old.left - now.left}px, ${old.top - now.top}px)`, offset: 0 }],
        { id: "reveal", duration: 260, easing: EASE_OUT });
    } else {
      card.animate([{ opacity, transform: "translateY(10px)", offset: 0 }],
        { id: "reveal", duration: 220, delay: Math.min(fresh++, 5) * 25, fill: "backwards", easing: EASE_OUT });
    }
  }
}

function revealResults(before = new Map(), options = {}) {
  if (reduceMotion.matches) return;
  const grid = $("#results .grid");
  if (grid?.querySelector(".card[data-id]")) return moveCards(grid, before);
  const items = grid || $("#results") || $("#tab-body");
  if (!items?.animate) return;
  for (let i = 0; i < Math.min(items.children.length, 8); i++) {
    const item = items.children[i];
    if (item.classList.contains("chart-card")) item.classList.add("arriving");
    for (const effect of item.getAnimations()) if (effect.id === "reveal") effect.cancel();
    item.animate([{ opacity: .48, ...(options.rise ? { transform: "translateY(6px)" } : {}), offset: 0 }], {
      id: "reveal",
      duration: 180, delay: Math.min(i, 4) * 14, fill: "backwards", easing: "ease-out",
    });
  }
}

function updateResults() {
  const before = cardRects();
  const picked = $("#qf .seg-btn.on"), key = picked?.dataset.key, from = boxOf(picked);
  renderTab();
  revealResults(before);
  const next = $("#qf .seg-btn.on");
  if (next && next.dataset.key !== key) travel(from, next);
}

/* ------------------------------------------------------------------ top bar */
function toggleTheme() {
  const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  localStorage.setItem("theme", t);
  if (S.tab === "history" && car()) renderTab();
}
$("#theme").onclick = () => {
  if (reduceMotion.matches || !document.startViewTransition) return toggleTheme();
  document.startViewTransition(toggleTheme);
};
$("#interval").onchange = async (e) => {
  if (needToken()) return renderTop();
  try {
    S.state = await api("settings", { method: "PUT", body: { interval: e.target.value } });
    if (GH.on) toast("Saved.");
  } catch (err) { toast(err.message); }
  renderTop();
};
$("#refresh").onclick = async () => {
  if (needToken()) return;
  try {
    await api("refresh", { method: "POST", body: {} });
    S.state.refreshing = true;
    renderTop();
    if (car()) renderSourceStatus(car());
    if (GH.on) afterWrite(); else schedulePoll(1500);
  } catch (err) { toast(err.message); }
};
const findListings = $("#find");
findListings.oninput = () => { if (car()) renderTab(); };
document.addEventListener("keydown", (e) => {
  if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || !car() || S.tab !== "listings" ||
      e.target.matches("input,textarea,select") || document.querySelector("dialog[open]")) return;
  e.preventDefault();
  findListings.focus();
});
$("#add-car").onclick = () => openCarDialog(null);

function renderTop() {
  const st = S.state;
  if (!st) return;
  $("#interval").value = st.interval;
  const u = $("#updated");
  u.hidden = !!car() && !st.refreshing;
  u.classList.toggle("busy", !!st.refreshing);
  u.innerHTML = st.refreshing ? "Checking…" : collectionTime(st.last_refresh);
  u.title = "";
  const collection = $("#collection-time");
  if (collection) collection.innerHTML = collectionTime(st.last_refresh);
  $("#refresh").title = readOnly() ? "Add a GitHub token in Settings to refresh" : "Refresh now";
  $("#refresh").classList.toggle("spinning", !!st.refreshing);
}

function collectionTime(ts) {
  if (!(ts > 0) || !Number.isFinite(Number(ts))) return "No successful collection yet";
  const date = new Date(ts * 1000);
  const local = date.toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
  return `Last collected <time datetime="${date.toISOString()}">${esc(local)}</time>`;
}

/* ------------------------------------------------------------------ sidebar */
function renderSidebar() {
  const nav = $("#car-list");
  nav.innerHTML = "";
  for (const c of S.state.cars) {
    const b = document.createElement("button");
    b.className = "car-item" + (c.id === S.carId ? " active" : "");
    if (c.id === S.carId) b.setAttribute("aria-current", "page");
    b.innerHTML = `${ICON.car}<span class="name">${esc(c.name)}</span>${c.has_error ? '<span class="warn-dot" title="Some sites could not be checked"></span>' : ""}<span class="count">${c.waiting ? "…" : nf.format(c.active)}</span>`;
    b.onclick = () => {
      const switching = c.id !== S.carId, from = boxOf($(".car-item.active", nav));
      selectCar(c.id); // draws the new list and heading before it first waits
      if (!switching) return;
      travel(from, $(".car-item.active", nav));
      enter($(".car-head .heading"), { opacity: 0, transform: "translateY(6px)" }, 220);
    };
    nav.appendChild(b);
  }
  const add = document.createElement("button");
  add.className = "car-item add";
  add.innerHTML = `${ICON.plus}<span>Add</span>`;
  add.onclick = () => openCarDialog(null);
  nav.appendChild(add);
  if (!S.state.cars.length) nav.insertAdjacentHTML("afterbegin", '<p class="muted small" style="padding:4px 10px;margin:0">No cars yet.</p>');
}

async function selectCar(id) {
  activeEditor = null;
  findListings.value = "";
  S.carId = id;
  localStorage.setItem("car", id);
  S.listings = [];
  S.history = [];
  S.openPop = null;
  S.loading = true; // the skeleton, not a flash of "nothing for sale"
  renderSidebar();
  renderMain();
  await loadCarData(true);
}

async function loadCarData(entering = false) {
  const c = car();
  if (!c) return;
  S.loading = true;
  if (!S.listings.length) renderTab();
  try {
    const [l, h] = await Promise.all([
      api(`cars/${c.id}/listings?show=all`),
      api(`cars/${c.id}/history`).catch(() => ({ snapshots: [] })),
    ]);
    if (S.carId !== c.id) return;
    S.listings = (l.listings || []).map((row) => {
      // The hosted dashboard already loads all price events with the market chart.
      const events = h.prices?.[row.id];
      return events?.length > 1 && events.at(-1).price === row.price
        ? { ...row, previous_price: events.at(-2).price } : row;
    });
    S.history = h.snapshots || [];
  } catch (err) {
    console.error(err);
    if (S.carId === c.id) toastOnce(err.message);
  } finally {
    if (S.carId === c.id) {
      S.loading = false;
      renderMarket(c);
      if (entering) updateResults();
      else renderTab();
    }
  }
}

/* ------------------------------------------------------------------ main */
// The scanner's median and lowest price know nothing of corrected prices, so work those out here.
function marketPrices(c) {
  if (c.id !== S.carId || !S.state.listing_overrides?.[c.id]) return c;
  const rows = S.listings.filter((l) => l.active && !l.auction);
  if (!rows.some((l) => manualFields(l).price != null)) return c;
  const prices = rows.map((l) => correctedListing(l).price_eur).filter(Boolean).sort((a, b) => a - b);
  const mid = prices.length >> 1;
  return {
    median_price: !prices.length ? null : prices.length % 2 ? prices[mid] : Math.round((prices[mid - 1] + prices[mid]) / 2),
    min_price: prices[0] ?? null,
  };
}

// Sidebar and header show the same two figures.
function showPrices(c) {
  const figures = marketPrices(c);
  for (const node of document.querySelectorAll("[data-figure]")) node.textContent = eur(figures[node.dataset.figure]);
}

function renderMarket(c) {
  const box = $("#market");
  if (!c?.active) { box.innerHTML = ""; return; }
  const prices = S.history.slice(-40).map((s) => s.median).filter(Number.isFinite);
  const lo = Math.min(...prices), span = Math.max(...prices) - lo;
  const points = prices.map((price, i) => [i * 180 / Math.max(1, prices.length - 1),
    span ? 44 - (price - lo) * 38 / span : 25].join(",")).join(" ");
  box.innerHTML = `
    <div class="eyebrow">Market overview</div>
    <div class="market-card">
      <span title="Asking prices. Auction bids and estimates are left out.">Median price</span><strong data-figure="median_price">${eur(c.median_price)}</strong>
      ${prices.length > 1 ? `<svg viewBox="0 0 180 52" preserveAspectRatio="none" role="img" aria-label="Median asking price over the last ${prices.length} scans">
        <defs><linearGradient id="trend" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".36"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
        <polygon points="0,52 ${points} 180,52" fill="url(#trend)" stroke="none"/>
        <polyline points="${points}" stroke-width="2" vector-effect="non-scaling-stroke"/>
      </svg>` : ""}
      <div>Lowest price <b data-figure="min_price">${eur(c.min_price)}</b></div>
      <div>For sale <b>${nf.format(c.active)}</b></div>
    </div>`;
}

function renderMain() {
  const main = $("#main");
  const st = S.state;
  findListings.closest(".find").hidden = !st.cars.length || S.tab !== "listings";
  if (!st.cars.length) {
    renderMarket(null);
    main.innerHTML = `<div class="empty"><div class="ico">${ICON.car}</div><h2>Add your first car</h2><p>Pick a make and model to search all supported countries and websites.</p><button class="btn btn-primary" id="empty-add">${ICON.plus}Add a car</button></div>`;
    $("#empty-add").onclick = () => openCarDialog(null);
    return;
  }
  const c = car();
  if (!c) { selectCar(st.cars[0].id); return; }

  renderMarket(c);
  const filters = $("#listing-filters");
  const keepFilters = filters?.dataset.carId === String(c.id);
  const filterFocus = keepFilters && filters.contains(document.activeElement) ? document.activeElement : null;
  const summary = c.waiting
    ? `<span>Waiting for the first scan, usually a few minutes</span>`
    : c.active
      ? `<span><b>${nf.format(c.active)}</b> for sale</span><span class="sep">·</span><span>median <b data-figure="median_price">${esc(eur(c.median_price))}</b></span><span class="sep">·</span><span>from <b data-figure="min_price">${esc(eur(c.min_price))}</b></span>`
      : `<span>Nothing for sale right now</span>`;
  main.innerHTML = `
    <div class="car-head">
      <div class="heading">
        <div class="headline"><h1 class="clamp1">${esc(c.name)}</h1>
          <button class="icon-btn sm" id="edit-car" aria-label="Edit search" title="Edit search">${ICON.edit}</button>
        </div>
        <div class="summary">${summary}</div>
        <div id="collection-time" class="collection-time">${collectionTime(st.last_refresh)}</div>
      </div>
      <div class="meta-row">
        <div class="pop-wrap" id="src-wrap"></div>
      </div>
    </div>
    <div class="tabs-row">
      <div class="tabs" role="tablist">
        <button class="tab ${S.tab === "listings" ? "active" : ""}" role="tab" aria-selected="${S.tab === "listings"}" data-tab="listings">Listings</button>
        <button class="tab ${S.tab === "history" ? "active" : ""}" role="tab" aria-selected="${S.tab === "history"}" data-tab="history"><span class="cname">Price history</span><span class="ccode">History</span></button>
      </div>
      <span class="spacer"></span>
      <div id="exclude"></div>
      <div class="toolbar-end" id="tabs-end"></div>
    </div>
    <div id="listing-filters" class="listing-filters" data-car-id="${c.id}"></div>
    <div id="tab-body"></div>`;
  $("#edit-car").onclick = () => openCarDialog(c);
  if (keepFilters) $("#listing-filters").replaceWith(filters);
  else mountListingFilters();
  renderSourceStatus(c);
  main.querySelectorAll(".tab").forEach((t) => (t.onclick = () => {
    if (S.tab === t.dataset.tab) return;
    const from = boxOf($(".tab.active"));
    S.tab = t.dataset.tab;
    history.replaceState(null, "", S.tab === "history" ? "#history" : location.pathname + location.search);
    renderMain();
    const active = $(".tab.active");
    active.focus({ preventScroll: true });
    travel(from, active, "::after");
    revealResults(undefined, { rise: true });
  }));
  renderTab();
  if (S.tab === "listings") filterFocus?.focus({ preventScroll: true });
}

/* popovers: one open at a time, survives re-renders via S.openPop */
function setPopover(pop, on) {
  if (on && pop.hidden) {
    stopLeaving(pop);
    pop.hidden = false;
    // A phone shows it at the bottom of the screen, a desktop under its button.
    enter(pop, { opacity: 0, transform: `translateY(${matchMedia("(max-width: 860px)").matches ? 16 : -5}px)` }, 200);
  } else if (!on && !pop.hidden) {
    pop.hidden = true;
    leave(pop);
  }
}
function wirePopover(wrap, id) {
  const btn = wrap.querySelector(".pill"), pop = wrap.querySelector(".popover");
  const open = S.openPop === id;
  pop.hidden = !open;
  btn.setAttribute("aria-expanded", String(open));
  btn.onclick = (e) => {
    e.stopPropagation();
    S.openPop = S.openPop === id ? null : id;
    document.querySelectorAll(".pop-wrap").forEach((w) => {
      const p = w.querySelector(".popover"), b = w.querySelector(".pill");
      if (!p) return;
      const on = S.openPop && w.dataset.pop === S.openPop;
      setPopover(p, on); b.setAttribute("aria-expanded", String(!!on));
    });
  };
  wrap.dataset.pop = id;
}
function closePopovers() {
  if (!S.openPop) return;
  S.openPop = null;
  document.querySelectorAll(".pop-wrap").forEach((w) => {
    const p = w.querySelector(".popover");
    if (p) { setPopover(p, false); w.querySelector(".pill").setAttribute("aria-expanded", "false"); }
  });
}
document.addEventListener("click", (e) => { if (!e.target.closest(".pop-wrap")) closePopovers(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePopovers(); });

const ELISE_SEARCH = {
  mobilede: "https://suchen.mobile.de/auto/lotus-elise.html",
  carandclassic: "https://www.carandclassic.com/nl/autos/lotus/elise",
  classicdriver: "https://www.classicdriver.com/en/cars/lotus/elise",
  autowereld: "https://www.autowereld.nl/lotus/elise/",
  autotrack: "https://www.autotrack.nl/aanbod/merk/lotus",
  youcar: "https://www.youcar.be/fr/buy/lotus/elise",
  paruvendu: "https://www.paruvendu.fr/a/voiture-occasion/lotus/elise/",
  luxauto: "https://www.luxauto.lu/fr/vente/voiture/lotus/elise",
  uksportscars: "https://www.uksportscars.com/sales/lotus-elise-sales/",
  viabovag: "https://www.viabovag.nl/auto/merk-lotus/model-elise/occasion",
  lotusforsale: "https://www.lotusforsale.com/ad-category/cars/elise/",
  allonwhite: "https://www.allonwhite.co.uk/cars-for-sale/",
  hiltonmoss: "https://www.hiltonandmoss.com/sales/stock",
  hofmanns: "https://hofmanns.co.uk/car-sales/lotus/",
};

function isElise(c) {
  return c?.make?.toLowerCase() === "lotus" && c.model?.toLowerCase() === "elise";
}

function sourceName(c, r) {
  const site = S.state.sources?.find((s) => s.key === r.key);
  const domain = SRC_DOMAIN[r.key] || site?.domain;
  const url = (isElise(c) && (ELISE_SEARCH[r.key] || site?.link)) || (domain && `https://${domain}/`);
  return url && typeof url === "string" && url.startsWith("https://")
    ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(r.name)} ↗</a>`
    : esc(r.name);
}

function renderSourceStatus(c) {
  const wrap = $("#src-wrap");
  if (!wrap) return;
  const rows = (c.source_status || []).map((s) => ({ ...s, st: srcState(s) }));
  const checked = rows.filter((r) => r.st && r.st !== "off");
  const unavailable = checked.filter((r) => r.st === "blocked" || r.st === "broken").length;
  const busy = S.state.refreshing || rows.some((r) => !r.pending && r.covered && r.st == null);
  let dot, text;
  if (c.waiting || !checked.length) { dot = "wait"; text = "Waiting for the first scan"; }
  else {
    dot = busy ? "wait" : unavailable ? "blocked" : "ok";
    text = `${checked.length} site${checked.length === 1 ? "" : "s"} checked${unavailable ? ` · ${unavailable} unavailable` : ""}`;
    if (busy) text = `Checking sites… · ${text}`;
  }
  const last = Math.max(0, ...rows.map((r) => r.last_run || 0));
  const order = { ok: 0, empty: 1, blocked: 2, broken: 3, null: 4, off: 5 };
  rows.sort((a, b) => order[a.st] - order[b.st] || a.name.localeCompare(b.name));
  wrap.innerHTML = `
    <button class="pill" aria-haspopup="true" aria-label="${esc(text)}">
      <span class="status-dot s-${dot}"></span><span class="site-detail">${esc(text)}</span>
      <span class="site-short">${dot === "wait" ? "Checking…" : checked.length + (checked.length === 1 ? " site" : " sites")}</span>
      ${rows.length ? ICON.chev : ""}
    </button>
    <div class="popover" hidden>
      <div class="pop-title"><span>Sites</span><span>${checked.length - unavailable} of ${rows.length} working</span></div>
      <div class="pop-list">${rows.map((r) => `
        <div class="pop-row ${r.st === "off" || r.st === "empty" ? "dim" : ""}" title="${esc(r.error || (r.via ? `Last checked ${fmtDate(r.last_run, false)}` : ""))}">
          <span class="status-dot s-${r.st == null ? "wait" : esc(r.st)}" aria-label="${esc(STATE_LABEL[r.st] || "Waiting")}"></span>
          <span class="nm">${sourceName(c, r)}</span><span class="msg">${esc(srcMessage(r, r.st))}</span>
        </div>`).join("")}</div>
      <div class="pop-foot">${last ? `Last checked ${esc(ago(last))}. ` : ""}${isElise(c) && unavailable ? "Open ↗ links to check sites manually. Dashboard filters do not apply there." : ""}</div>
    </div>`;
  if (!rows.length) { wrap.querySelector(".popover").remove(); wrap.querySelector(".pill").disabled = true; return; }
  wirePopover(wrap, "sources");
}

/* ------------------------------------------------------------------ listings */
const SORTERS = {
  price_asc: (a, b) => (a.price_eur ?? 1e12) - (b.price_eur ?? 1e12),
  price_desc: (a, b) => (b.price_eur ?? -1) - (a.price_eur ?? -1),
  mileage: (a, b) => (a.mileage ?? 1e12) - (b.mileage ?? 1e12),
  year: (a, b) => (b.year ?? 0) - (a.year ?? 0),
  newest: (a, b) => adTime(b) - adTime(a),
};
/** A past auction result belongs at its sale date, not at the day the tracker found it. */
const isResult = (l) => !!l.auction && l.sale_state === "sold";
const adTime = (l) => (isResult(l) && l.sale_at) || l.first_seen;

const QF = new Map(); // Per-car view filters live in memory until the page reloads.
function quickFilters() {
  if (!QF.has(S.carId)) QF.set(S.carId, { series: "", group: "", hide: true, favorites: false, open: false, list: "", choices: startChoices(), ranges: {} });
  return QF.get(S.carId);
}

const FILTER_CATEGORIES = { country: "Countries", source: "Websites", color: "Color", fuel: "Fuel" };
// Every ad shows until you untick its country or website, so these lists start with everything ticked.
const TICKED_BY_DEFAULT = ["country", "source"];
// Except the UK. Those ads stay out until you tick it.
const HIDDEN_COUNTRY = "GB";
const startChoices = () => ({ country: Object.assign(new Set([HIDDEN_COUNTRY]), { skip: true }) });
const isStartChoice = (field, choice) => field === "country" && !!choice?.skip && choice.size === 1 && choice.has(HIDDEN_COUNTRY);
const FILTER_ICONS = {
  mileage: ICON.mileage, year: ICON.year, bhp: ICON.power, price: ICON.price, sale: ICON.tag,
  country: ICON.globe, source: ICON.site, color: '<i class="color-wheel" aria-hidden="true"></i>', fuel: ICON.fuel,
};
const FILTER_RANGES = { mileage: "Mileage (km)", year: "Build year", bhp: "Power (bhp)", price: "Price (€)" };
const COLOR_SWATCHES = {
  Beige: "#dcc69f", Black: "#24262b", Blue: "#3768be", Brown: "#805538", Gold: "#b99a45", Gray: "#838790",
  Green: "#43845a", Orange: "#e07830", Pink: "#d781ae", Purple: "#875bad", Red: "#c23e43", Silver: "#b5bdca",
  White: "#f2f0ea", Yellow: "#e5bf48",
};
const FILTER_OPTIONS = {
  sale: { auction: "Auctions", regular: "Regular sales" },
  color: Object.fromEntries([...Object.keys(COLOR_SWATCHES), "Unknown"].map((color) => [color, color])),
  fuel: { petrol: "Petrol", diesel: "Diesel", electric: "Electric", hybrid: "Hybrid", lpg: "LPG", cng: "CNG", hydrogen: "Hydrogen" },
};

function listingChoice(row, field, automatic = false) {
  if (field === "sale") return row.auction ? "auction" : "regular";
  if (field === "color" && !automatic) {
    const override = paintOverride(row);
    if (override) return override;
  }
  const raw = String(row[field] ?? "").trim();
  if (!raw || /^(?:unknown|n\/?a|unspecified|[-–—])$/i.test(raw)) return field === "color" ? "Unknown" : "";
  const value = raw.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  if (field === "country") return raw.toUpperCase();
  if (field === "source") return value;
  if (field === "color") return value === "grey" ? "Gray" : value.charAt(0).toUpperCase() + value.slice(1);
  if (field === "fuel") {
    if (/^[23]$|hybrid|\b[pm]hev\b/.test(value)) return "hybrid";
    if (/^l$|lpg|gpl|autogas/.test(value)) return "lpg";
    if (/cng|erdgas|gaz naturel/.test(value)) return "cng";
    if (/hydrogen|wasserstoff|waterstof|hydrogene/.test(value)) return "hydrogen";
    if (/^d$|diesel|gazole|gaso[ií]l/.test(value)) return "diesel";
    if (/^el?$|electr|elektr|\bbev\b/.test(value)) return "electric";
    if (/^b$|petrol|gasolin|benzin|essence|^super\b/.test(value)) return "petrol";
  }
  return "";
}

function listingNumber(value, min = 0) {
  if (typeof value !== "number" && !(typeof value === "string" && value.trim())) return null;
  const number = Number(value);
  return Number.isFinite(number) && number >= min ? number : null;
}

function listingRangeValue(row, field, rates) {
  if (field === "bhp") return powerBhp(row);
  if (field === "price") {
    const converted = listingNumber(row.price_eur, 1);
    const amount = listingNumber(row.price, 1);
    const currency = String(row.currency || "EUR").toUpperCase();
    const rate = currency === "EUR" ? 1 : listingNumber(rates?.[currency]);
    return converted ?? (amount != null && rate > 0 ? Math.round(amount * rate) : null);
  }
  return listingNumber(row[field], field === "mileage" ? 0 : 1);
}

// A choice is the set of ticked options, or of the unticked ones when it is marked "skip".
const isTicked = (choice, value) => choice.has(value) !== !!choice.skip;

function matchesViewFilters(row, choices, ranges, rates) {
  for (const [field, selected] of Object.entries(choices)) {
    const value = listingChoice(row, field);
    if (value && !isTicked(selected, value)) return false;
  }
  for (const [field, { min, max }] of Object.entries(ranges)) {
    const value = listingRangeValue(row, field, rates);
    if (value != null && (min != null && value < min || max != null && value > max)) return false;
  }
  return true;
}

function filterOptions(field) {
  const options = new Map(Object.entries(FILTER_OPTIONS[field] || {}));
  if (field === "country") {
    for (const [code, name] of Object.entries(S.state.countries || {})) options.set(code, name);
  }
  if (field === "source") {
    for (const site of S.state.sources || []) options.set(site.key, site.name);
  }
  if (["country", "source", "color"].includes(field)) {
    for (const row of S.listings) {
      const code = listingChoice(field === "country" ? correctedListing(row) : row, field);
      if (code && !options.has(code)) options.set(code, field === "source" ? row.source_name || code : code);
    }
  }
  // An option selected from an earlier collection must stay available to deselect.
  for (const code of quickFilters().choices[field] || []) if (!options.has(code)) options.set(code, code);
  return [...options].sort((a, b) => a[1].localeCompare(b[1]));
}

function paintSwatch(color, label) {
  const name = label ? `role="img" aria-label="${esc(label)}"` : 'aria-hidden="true"';
  if (!Object.hasOwn(COLOR_SWATCHES, color)) return `<span class="paint-swatch unknown" ${name}>?</span>`;
  return `<span class="paint-swatch" style="--paint: ${COLOR_SWATCHES[color]}" ${name}></span>`;
}

// Ads of the same car, from the raw scan. Cached until the listings are reloaded.
const SAME_CAR = new WeakMap();
function sameCar(id) {
  let map = SAME_CAR.get(S.listings);
  if (!map) SAME_CAR.set(S.listings, (map = sameCarAds(S.listings.filter((l) => l.active))));
  return map.get(id);
}
/** Every ad a label on this card is for, the ad itself first. */
const carAdIds = (listing) => [...new Set([listing.id, ...[...(sameCar(listing.id) || []), ...(listing.matches || [])].map((ad) => ad.id)])];
/** "AutoUncle and Gaspedaal": the sites of the other ads, or "" when the ad stands alone. */
function otherSites(ids) {
  const others = new Set(ids.slice(1));
  const names = [...new Set(S.listings.filter((l) => others.has(l.id)).map((l) => l.source_name || l.source))];
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0] || "";
}

// Corrections belong to one car in one saved search. Keep the scanner's value intact.
function paintOverride(row) {
  const colors = S.state?.color_overrides?.[S.carId];
  if (!colors) return null;
  const valid = (id) => Object.hasOwn(FILTER_OPTIONS.color, colors[id]);
  // An ad without its own color takes the one set on another ad of the same car.
  const id = valid(row.id) ? row.id : sameCar(row.id)?.find((ad) => valid(ad.id))?.id;
  return id ? colors[id] : null;
}

function localCorrections() {
  // Older installations saved just the color map. Keep those corrections on upgrade.
  try {
    const saved = JSON.parse(localStorage.getItem("listing-corrections") || "null");
    if (saved) return Object.fromEntries(SAVED.map((key) => [key, saved[key]]));
    return { color_overrides: JSON.parse(localStorage.getItem("listing-colors") || "{}") };
  } catch { return {}; }
}

// The ad's own values, completed by those of the same car's other ads. A name stays with its one ad.
function manualFields(row) {
  const byAd = S.state?.listing_overrides?.[S.carId];
  if (!byAd) return {};
  const fields = { ...byAd[row.id] };
  for (const ad of sameCar(row.id) || []) {
    for (const [key, value] of Object.entries(byAd[ad.id] || {})) {
      if (key !== "title" && !Object.hasOwn(fields, key)) fields[key] = value;
    }
  }
  // A corrected price holds only while each ad it was saved on still has the scanned price of that day.
  delete fields.price;
  delete fields.price_scan;
  const priced = (sameCar(row.id) || [row]).filter((ad) => byAd[ad.id]?.price != null);
  if (priced.length && priced.every((ad) => (ad.price ?? null) === (byAd[ad.id].price_scan ?? null))) {
    fields.price = byAd[row.id]?.price ?? byAd[priced[0].id].price;
  }
  return fields;
}

/** The scan plus what the same car's other ads state, without any manual value. */
function scannedListing(row) {
  const facts = sharedFacts(row, sameCar(row.id));
  return Object.keys(facts).length ? { ...row, ...facts } : row;
}

// Apply only display fields. The scan, original ad ID and history stay untouched.
function correctedListing(row) {
  const scanned = scannedListing(row), fields = manualFields(row);
  if (!Object.keys(fields).length) return scanned;
  const listing = { ...scanned };
  if (fields.title) {
    listing.bhp = powerBhp(row); // A display name should not change power inferred from the original ad.
    listing.title = listing.name = fields.title;
    listing.version = "";
    listing.ad_text = adText(row); // The seller's words stay in the tooltip and the search.
  }
  if (fields.price != null) {
    // Without a known rate, the ad's own conversion gives one.
    const rate = (row.currency || "EUR") === "EUR" ? 1 : S.state.rates?.[row.currency] || row.price_eur / row.price;
    listing.price = fields.price;
    listing.price_eur = rate > 0 && rate < Infinity ? Math.round(fields.price * rate) : null;
    // Earlier asking prices say nothing about a corrected one.
    delete listing.previous_price;
    delete listing.first_price;
    delete listing.first_price_eur;
  }
  if (fields.bhp != null) {
    listing.bhp = fields.bhp;
    listing.bhp_estimated = false;
    listing.power = "Manual engine power";
  }
  for (const key of ["mileage", "country", "year"]) {
    if (fields[key] != null) listing[key] = fields[key];
  }
  const list = car()?.series_list || [];
  const series = list.find((x) => x.key === fields.series);
  if (series) {
    listing.series = series.key;
    listing.series_estimated = false;
  }
  if (series || fields.group) {
    // A version belongs to one series. The scanned one only survives in the scanned series.
    const group = list.find((x) => x.key === listing.series)?.groups?.find((g) => g.key === fields.group);
    if (group) Object.assign(listing, { group: group.key, group_label: group.label, group_manual: !!fields.group });
    else if (listing.series !== scanned.series) Object.assign(listing, { group: null, group_label: null });
  }
  // The readable label also reads back as its key in listingChoice.
  if (Object.hasOwn(FILTER_OPTIONS.fuel, fields.fuel)) listing.fuel = FILTER_OPTIONS.fuel[fields.fuel];
  return listing;
}

// One read-modify-write for the whole form. A null value restores that field to the latest scan.
// ids are all ads of the car, the edited one first. Only that one takes the name.
async function saveCorrections(carId, ids, changes) {
  if (changes.color != null && !Object.hasOwn(FILTER_OPTIONS.color, changes.color)) throw new Error("Choose an exterior color.");
  const scans = new Map(S.listings.map((l) => [l.id, l.price ?? null]));
  function update(cfg) {
    const { color, ...details } = changes;
    for (const listingId of ids) {
      if (color !== undefined) {
        const colors = (cfg.color_overrides ||= {});
        if (color === null) {
          delete colors[carId]?.[listingId];
          if (!Object.keys(colors[carId] || {}).length) delete colors[carId];
        } else {
          (colors[carId] ||= {})[listingId] = color;
        }
      }
      const entries = Object.entries(details).filter(([key]) => key !== "title" || listingId === ids[0]);
      if (!entries.length) continue;
      const byCar = (cfg.listing_overrides ||= {});
      const ads = (byCar[carId] ||= {});
      const values = (ads[listingId] ||= {});
      for (const [key, value] of entries) {
        if (value === null) delete values[key];
        else values[key] = value;
      }
      // Each ad keeps its own scanned price, to notice when the seller changes it.
      if (details.price === null) delete values.price_scan;
      else if (details.price !== undefined) values.price_scan = scans.get(listingId) ?? null;
      if (!Object.keys(values).length) delete ads[listingId];
      if (!Object.keys(ads).length) delete byCar[carId];
    }
  }
  await editSaved((cfg) => {
    if (GH.on && !cfg.cars.some((c) => c.id === carId)) throw new Error("This saved search no longer exists.");
    update(cfg);
  });
}

/** Change what is saved for listings: in config.json on GitHub, or in this browser with the local server. */
async function editSaved(update) {
  let cfg;
  if (GH.on) {
    if (!GH.token) throw new Error("Add a GitHub token in Settings to edit a listing.");
    await ghUpdateConfig(update);
    cfg = GH.config;
  } else {
    cfg = localCorrections();
    update(cfg);
    localStorage.setItem("listing-corrections", JSON.stringify(cfg));
  }
  for (const key of SAVED) S.state[key] = cfg[key];
}

/* favorites and pins: lists of ad ids per saved search. A mark counts for every ad of the same car. */
const MARKS = {
  favorites: { icon: ICON.heart, name: "Favorite", add: "Add to favorites", remove: "Remove from favorites" },
  pins: { icon: ICON.pin, name: "Pin to the top", add: "Pin to the top", remove: "Unpin" },
};
const unsavedMarks = new Map(); // Shown at once, saved in the background.
let savingMarks = false;

/** A test for one kind of mark, for the search on screen. */
function marked(kind) {
  const ids = new Set(S.state[kind]?.[S.carId]);
  for (const mark of unsavedMarks.values()) {
    if (mark.kind === kind && mark.carId === S.carId) mark.on ? ids.add(mark.id) : ids.delete(mark.id);
  }
  return (l) => ids.size > 0 && carAdIds(l).some((id) => ids.has(id));
}

/** Pinned cars first. Both parts keep their order. */
function pinsFirst(rows) {
  const isPinned = marked("pins"), pinned = new Set(rows.filter(isPinned));
  return pinned.size ? [...pinned, ...rows.filter((l) => !pinned.has(l))] : rows;
}

function markButton(kind, title) {
  const { icon, name } = MARKS[kind];
  return `<button type="button" class="icon-btn mark" data-mark="${kind}" aria-label="${name}: ${esc(title)}">${icon}</button>`;
}

function paintMark(card, kind, on) {
  const button = $(`[data-mark="${kind}"]`, card);
  button.setAttribute("aria-pressed", String(on));
  button.title = on ? MARKS[kind].remove : MARKS[kind].add;
  if (kind === "pins") card.classList.toggle("pinned", on);
}

let onScreen = { base: [], unpinned: [], cards: [] }; // The listings behind the last render: before filtering, and the cards without and with pins.

function renderFavoriteCount() {
  const favorites = onScreen.base.filter(marked("favorites"));
  const n = S.groupMatches ? groupListings(favorites, paintOverride).length : favorites.length;
  const count = $("#favorite-count");
  count.textContent = nf.format(n);
  count.hidden = !n;
}

/** Update the cards in place. Building them again would shift the page under a finger halfway down the list. */
function showMarks(kind) {
  const grid = $("#results .grid");
  if (S.tab !== "listings" || !grid) return;
  if (kind === "favorites" && quickFilters().favorites) return updateResults();
  const test = marked(kind);
  const nodes = new Map([...grid.children].map((card) => [card.dataset.id, card]));
  const changed = new Set();
  for (const l of onScreen.cards) {
    const card = nodes.get(l.id), on = test(l);
    if (!card || ($(`[data-mark="${kind}"]`, card).getAttribute("aria-pressed") === "true") === on) continue;
    paintMark(card, kind, on);
    changed.add(card);
  }
  if (kind === "favorites") return renderFavoriteCount();
  if (!changed.size) return;
  const before = cardRects();
  onScreen.cards = pinsFirst(onScreen.unpinned);
  // Move only the cards that changed, from the end so that the one after it is always in place.
  let next = null;
  for (const l of [...onScreen.cards].reverse()) {
    const card = nodes.get(l.id);
    if (changed.has(card)) grid.insertBefore(card, next);
    next = card;
  }
  if (!reduceMotion.matches) moveCards(grid, before);
}

function toggleMark(kind, listing) {
  if (needToken()) return;
  const on = !marked(kind)(listing), carId = S.carId;
  for (const id of carAdIds(listing)) unsavedMarks.set(`${kind} ${carId} ${id}`, { kind, carId, id, on });
  showMarks(kind);
  const button = $(`#results .card[data-id="${CSS.escape(listing.id)}"] [data-mark="${kind}"]`);
  (button || $("#favorites")).focus({ preventScroll: true });
  if (kind === "pins") toast(on ? "Pinned to the top." : "Unpinned.");
  saveMarks();
}

// One write at a time. Marks set during a write go together in the next one.
async function saveMarks() {
  if (savingMarks) return;
  savingMarks = true;
  while (unsavedMarks.size) {
    const batch = [...unsavedMarks];
    let failed = null;
    try {
      await editSaved((cfg) => {
        for (const [, { kind, carId, id, on }] of batch) {
          if (GH.on && !cfg.cars.some((c) => c.id === carId)) continue;
          const all = (cfg[kind] ||= {}), ids = new Set(all[carId]);
          on ? ids.add(id) : ids.delete(id);
          if (ids.size) all[carId] = [...ids];
          else delete all[carId];
        }
      });
    } catch (err) { failed = err; }
    for (const [key, mark] of batch) if (unsavedMarks.get(key) === mark) unsavedMarks.delete(key);
    if (failed) {
      for (const kind of Object.keys(MARKS)) showMarks(kind);
      toast(failed.message);
    }
  }
  savingMarks = false;
}

function openPaintDialog(listing, title, source) {
  const locked = readOnly();
  const carId = S.carId, current = listingChoice(listing, "color");
  const dialog = $("#paint-dialog"), form = $("#paint-form"), error = $("#paint-error");
  const save = $("#paint-save"), restore = $("#paint-restore");
  const ids = carAdIds(listing), sites = otherSites(ids);
  $("#paint-listing").textContent = [title, source].filter(Boolean).join(" · ");
  $("#paint-note").textContent = locked ? "Add a GitHub token in Settings to edit this color."
    : GH.on ? (sites ? `Also changes this car on ${sites}. Changes are public on GitHub.` : "Changes apply only to this ad and are public on GitHub.")
    : sites ? `Also changes this car on ${sites}, in this browser only.` : "Changes apply only to this ad in this browser.";
  save.textContent = locked ? "Open settings" : "Save color";
  $("#paint-options").innerHTML = Object.keys(FILTER_OPTIONS.color).map((color) => `
    <label><input type="radio" name="paint" value="${color}" required ${locked ? "disabled" : ""} ${color === current ? "checked" : ""}>
      ${paintSwatch(color)}${color}</label>`).join("");
  restore.hidden = locked || !paintOverride(listing);
  error.textContent = "";

  async function apply(color) {
    if (save.disabled) return;
    save.disabled = restore.disabled = true;
    form.inert = true;
    save.textContent = "Saving…";
    error.textContent = "";
    try {
      await saveCorrections(carId, ids, { color });
      closeDialog(dialog);
      renderTab();
      const button = document.querySelector(`[data-listing="${CSS.escape(listing.id)}"]`);
      (button || $("#filter-toggle")).focus({ preventScroll: true });
      toast(color === null ? "Automatic color restored." : "Color saved.");
    } catch (err) {
      error.textContent = err.message;
    } finally {
      form.inert = false;
      save.disabled = restore.disabled = false;
      save.textContent = "Save color";
    }
  }

  dialog.oncancel = (event) => { if (form.inert) event.preventDefault(); };
  form.onsubmit = (event) => {
    event.preventDefault();
    if (locked) { closeDialog(dialog); openSettings(); return; }
    apply(form.elements.paint.value);
  };
  restore.onclick = () => apply(null);
  openDialog(dialog);
  form.querySelector("input:checked")?.focus();
}

function mountListingFilters() {
  const root = $("#listing-filters"), q = quickFilters();
  root.innerHTML = `
    <div class="filter-bar">
      <button type="button" id="filter-toggle" class="pill" aria-controls="filter-panel" aria-expanded="${q.open}">
        ${ICON.filter} Filters <span id="filter-count" class="num" hidden></span>${ICON.chev}
      </button>
      <button type="button" id="favorites" class="pill" aria-pressed="${q.favorites}" title="Show only favorites">
        ${ICON.heart} Favorites <span id="favorite-count" class="num" hidden></span>
      </button>
      <button type="button" id="filter-reset" class="btn btn-ghost sm" aria-label="Clear filters" hidden>Clear<span class="long-label">filters</span></button>
    </div>
    <div class="filter-drawer"><div>
    <form id="filter-panel" class="filter-panel" ${q.open ? "" : "inert"}>
      <div class="filter-fields">
        <div class="filter-row">${Object.entries(FILTER_RANGES).map(([field, label]) => `
          <div class="filter-field" role="group" aria-label="${label}" data-field="${field}"><span>${FILTER_ICONS[field]}${label}</span><div class="filter-range">
            ${["min", "max"].map((end) => `<input type="number" inputmode="numeric" min="0" step="1" name="${field}-${end}" data-range="${field}" data-end="${end}" aria-label="${end === "min" ? "Minimum" : "Maximum"} ${label.toLowerCase()}" placeholder="${end === "min" ? "Min" : "Max"}" autocomplete="off" value="${q.ranges[field]?.[end] ?? ""}">`).join("")}
          </div></div>`).join("")}</div>
        <div class="filter-row">
          <div class="filter-field" data-field="sale"><label for="filter-sale">${FILTER_ICONS.sale}Listing type</label>
            <select class="select" id="filter-sale" name="sale" autocomplete="off"><option value="">All</option>${Object.entries(FILTER_OPTIONS.sale).map(([value, label]) =>
              `<option value="${value}">${label}</option>`).join("")}</select></div>
          ${Object.entries(FILTER_CATEGORIES).map(([field, label]) => `
          <div class="filter-field" data-field="${field}"><span>${FILTER_ICONS[field]}${label}</span>
            <button type="button" data-list="${field}" aria-controls="filter-${field}"><span></span>${ICON.chev}</button></div>`).join("")}
        </div>
      </div>
      ${Object.entries(FILTER_CATEGORIES).map(([field, label]) =>
        `<div class="filter-options" id="filter-${field}" role="group" aria-label="${label}" hidden></div>`).join("")}
      <p class="muted small filter-note" hidden>Cars with an unknown mileage, year, power or price still show.</p>
    </form></div></div>`;
  const toggle = $("#filter-toggle", root), panel = $("#filter-panel", root);
  toggle.onclick = () => {
    q.open = !q.open;
    toggle.setAttribute("aria-expanded", String(q.open));
    panel.inert = !q.open;
    if (q.open) renderFilterPanel(panel, q);
  };
  $("#favorites", root).onclick = () => { q.favorites = !q.favorites; updateResults(); };
  $("#filter-reset", root).onclick = clearViewFilters;
  panel.onsubmit = (event) => event.preventDefault();
  panel.onclick = (event) => {
    const field = event.target.closest("[data-list]")?.dataset.list;
    if (!field) return;
    q.list = q.list === field ? "" : field;
    const height = panel.offsetHeight;
    for (const effect of panel.getAnimations()) effect.cancel();
    renderFilterPanel(panel, q);
    if (reduceMotion.matches) return;
    // The panel grows or shrinks to its new size, and takes the results below along.
    panel.animate({ height: [`${height}px`, `${panel.offsetHeight}px`] }, { duration: 220, easing: EASE_OUT });
    if (q.list) enter($(`#filter-${q.list}`, panel), { opacity: 0 }, 220);
  };
  panel.onchange = ({ target: input }) => {
    if (input.name === "sale") {
      if (input.value) q.choices.sale = new Set([input.value]);
      else delete q.choices.sale;
    } else if (input.type === "checkbox") {
      const field = input.dataset.selectAll || input.name, full = TICKED_BY_DEFAULT.includes(field);
      if (input.dataset.selectAll) q.choices[field] = new Set();
      else {
        // Unticking a country only leaves that one out, so a country that turns up later still shows.
        const choice = q.choices[field] ||= Object.assign(new Set(), { skip: full });
        if (input.checked === choice.skip) choice.delete(input.value);
        else choice.add(input.value);
      }
      const options = [...panel.querySelectorAll(`[name="${field}"]`)];
      if (input.dataset.selectAll ? input.checked : full ? options.every((option) => option.checked) : !q.choices[field].size) delete q.choices[field];
    } else return;
    updateResults();
  };
  panel.oninput = (event) => {
    const input = event.target;
    const { range, end } = input.dataset;
    if (!range) return;
    const bounds = q.ranges[range] ||= {};
    bounds[end] = input.validity.valid && Number.isFinite(input.valueAsNumber) ? input.valueAsNumber : null;
    if (bounds.min == null && bounds.max == null) delete q.ranges[range];
    renderTab();
  };
}

/** The flag, logo or paint dot that goes with an option. */
function choiceMark(field, value) {
  return field === "country" ? flag(value) : field === "source" ? siteLogo(value) : field === "color" ? paintSwatch(value) : "";
}

/** What a closed list shows: marks and words on the button, only words for a screen reader. */
function choiceSummary(field, options, picked) {
  const count = nf.format(options.length), marks = (list) => list.map(([value]) => choiceMark(field, value)).join("");
  if (!picked) return TICKED_BY_DEFAULT.includes(field) ? { text: `All ${count}` } : { text: "Any" };
  const on = options.filter(([value]) => isTicked(picked, value)), off = options.filter(([value]) => !isTicked(picked, value));
  const names = (list) => list.map(([, name]) => name).join(", ");
  if (!on.length) return { text: "None" };
  if (picked.skip && off.length < 4 && off.every(([value]) => flag(value))) {
    return { marks: marks(off), before: "All except", text: `All except ${names(off)}` };
  }
  const text = on.length === 1 ? names(on) : `${nf.format(on.length)} of ${count}`;
  return { marks: on.length < 5 ? marks(on) : "", after: text, text };
}

function renderFilterPanel(panel, q) {
  const rows = S.listings.filter((l) => l.active || S.showSold).map(correctedListing);
  for (const [field, label] of Object.entries(FILTER_CATEGORIES)) {
    const picked = q.choices[field], ticked = TICKED_BY_DEFAULT.includes(field);
    // Offer what the ads contain, not everything the tracker supports. A changed option stays, so you can change it back.
    const found = new Set(picked);
    for (const row of rows) found.add(listingChoice(row, field));
    const options = filterOptions(field).filter(([value]) => found.has(value));
    const area = $(`#filter-${field}`, panel), button = $(`[data-list="${field}"]`, panel);
    const html = (ticked ? `<label class="filter-choice all"><input type="checkbox" data-select-all="${field}" autocomplete="off">All ${label.toLowerCase()}</label>` : "") +
      options.map(([value, name]) => `<label class="filter-choice"><input type="checkbox" name="${field}" value="${esc(value)}" autocomplete="off">
        ${choiceMark(field, value)}<span class="clamp1">${esc(name)}</span></label>`).join("");
    if (area.dataset.options !== html) {
      area.innerHTML = html;
      area.dataset.options = html;
    }
    for (const input of area.querySelectorAll("[name]")) input.checked = picked ? isTicked(picked, input.value) : ticked;
    const all = $("[data-select-all]", area);
    if (all) {
      all.checked = !picked;
      all.indeterminate = !!picked && options.some(([value]) => isTicked(picked, value));
    }
    const summary = choiceSummary(field, options, picked);
    button.firstElementChild.innerHTML = summary.marks ? `${esc(summary.before || "")}<span class="marks">${summary.marks}</span><span class="clamp1">${esc(summary.after || "")}</span>` : `<span class="clamp1">${esc(summary.text)}</span>`;
    button.setAttribute("aria-label", `${label}: ${summary.text}`);
    button.title = summary.text;
    // A list with one option has nothing to choose.
    const useful = options.length > 1 || !!picked;
    button.parentElement.hidden = !useful;
    area.hidden = !useful || q.list !== field;
    button.setAttribute("aria-expanded", String(!area.hidden));
  }
  $("#filter-sale", panel).value = [...q.choices.sale || [""]][0];
  for (const node of panel.querySelectorAll("[data-field]")) {
    const { field } = node.dataset, choice = q.choices[field];
    node.classList.toggle("on", !!q.ranges[field] || !!choice && !isStartChoice(field, choice));
  }
  $(".filter-note", panel).hidden = !Object.keys(q.ranges).length;
}

function clearViewFilters() {
  const q = quickFilters();
  findListings.value = q.series = q.group = "";
  q.choices = startChoices();
  q.ranges = {};
  q.favorites = false;
  const panel = $("#filter-panel");
  for (const input of panel.querySelectorAll("[data-range]")) input.value = "";
  $("#filter-toggle").focus({ preventScroll: true });
  updateResults();
}

const SRC_DOMAIN = { youcar: "youcar.be", paruvendu: "paruvendu.fr", luxauto: "luxauto.lu", uksportscars: "uksportscars.com", autoscout24: "autoscout24.com", marktplaats: "marktplaats.nl", twodehands: "2dehands.be", mobilede: "mobile.de", gaspedaal: "gaspedaal.nl", autotrack: "autotrack.nl", kleinanzeigen: "kleinanzeigen.de", autouncle: "autouncle.nl", classictrader: "classic-trader.com", carandclassic: "carandclassic.com", classicdriver: "classicdriver.com", pistonheads: "pistonheads.com", collectingcars: "collectingcars.com", seloc: "seloc.org", lotusforsale: "lotusforsale.com", viabovag: "viabovag.nl", allonwhite: "allonwhite.co.uk", hiltonmoss: "hiltonandmoss.com", hofmanns: "hofmanns.co.uk" };

function siteLogo(key) {
  const domain = SRC_DOMAIN[key] || S.state.sources?.find((s) => s.key === key)?.domain;
  return domain ? `<img class="src-logo" loading="lazy" alt="" width="15" height="15" src="https://www.google.com/s2/favicons?domain=${domain}&sz=32">` : "";
}

/** Builds one selector button; `html` must already be escaped. */
function qfBtn(html, on, onclick, title = "") {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "chip" + (on ? " on" : "");
  b.innerHTML = html;
  b.title = title;
  b.setAttribute("aria-pressed", String(on));
  b.onclick = onclick;
  return b;
}

function renderTab() {
  const body = $("#tab-body");
  const c = car();
  if (!body || !c) return;
  $("#listing-filters").hidden = S.tab !== "listings";
  showPrices(c);
  if (S.tab === "history") return renderHistory(body);

  const P = presetFor(c.make, c.model);
  const excl = P?.exclude_match?.length ? P.exclude_match : null;
  const isOther = (l) => excl && matchesAny(listingText(l), excl);
  const listings = S.showSold ? S.listings : S.listings.filter((l) => l.active);
  const otherCount = excl ? listings.filter(isOther).length : 0;
  const q = quickFilters();
  const base = (excl && q.hide ? listings.filter((l) => !isOther(l)) : listings).map(correctedListing);
  const SL = c.series_list || [];
  if (q.series && q.series !== "_none" && !SL.some((x) => x.key === q.series)) q.series = q.group = "";
  const cnt = (rs, f) => rs.filter(f).length;
  const cur = SL.find((x) => x.key === q.series);
  const inSeries = q.series === "_none" ? base.filter((l) => !l.series) : q.series ? base.filter((l) => l.series === q.series) : base;
  const groups = (cur?.groups || []).map((g) => ({ ...g, count: cnt(inSeries, (l) => l.group === g.key) })).filter((g) => g.count);
  if (q.group && !groups.some((g) => g.key === q.group)) q.group = "";
  const terms = findListings.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const filterCount = Object.entries(q.choices).filter(([field, choice]) => !isStartChoice(field, choice)).length + Object.keys(q.ranges).length;
  const isFavorite = marked("favorites"), isPinned = marked("pins");
  // The country that starts unticked must not hide a car you pinned, or one of your favorites when you ask for those.
  const { country, ...others } = q.choices;
  const choicesFor = (l) => (isStartChoice("country", country) && (q.favorites || isPinned(l)) ? others : q.choices);
  const passes = (l) => (!q.favorites || isFavorite(l)) && matchesViewFilters(l, choicesFor(l), q.ranges, S.state.rates);
  const rows = inSeries.filter((l) => {
    if (q.group && l.group !== q.group) return false;
    if (!passes(l)) return false;
    if (!terms.length) return true;
    const text = [listingTitle(l), l.ad_text, l.title, l.version, l.year, l.mileage, powerBhp(l), l.source_name, l.city, S.state.countries?.[l.country],
      l.country, l.series, l.group_label, l.seller, listingChoice(l, "color"), l.fuel, l.auction ? "auction" : ""].join(" ").toLowerCase();
    return terms.every((term) => text.includes(term));
  });
  rows.sort(SORTERS[S.sort] || SORTERS.newest);
  const anyQf = !!(q.series || q.favorites || terms.length || filterCount);
  const filterMarker = $("#filter-count");
  filterMarker.textContent = filterCount;
  filterMarker.hidden = !filterCount;
  $("#filter-toggle").classList.toggle("filtered", !!filterCount);
  $("#filter-reset").hidden = !anyQf;
  $("#favorites").setAttribute("aria-pressed", String(q.favorites));
  onScreen = { base, unpinned: [], cards: [] };
  renderFavoriteCount();
  if (q.open) renderFilterPanel($("#filter-panel"), q);

  const prevScroll = [...body.querySelectorAll(".qf")].map((e) => e.scrollLeft);
  const seriesScroll = body.querySelector(".seg")?.scrollLeft || 0;
  body.innerHTML = `
    <div class="toolbar"><div class="qf-rows"><div class="qf" id="qf"></div><div class="qf" id="qf2"></div></div></div>
    <div id="results"></div>`;
  // Keep the switches and layout buttons mounted so their transitions and focus survive a filter change.
  if (!$("#show-sold")) $("#tabs-end").innerHTML = `
    <label class="switch"><input type="checkbox" id="show-sold" ${S.showSold ? "checked" : ""}><span class="track"></span><span class="cname">Show sold</span><span class="ccode">Sold</span></label>
    <select class="select select-quiet" id="sort" aria-label="Sort">
      <option value="newest">Newest first</option>
      <option value="price_asc">Price: low to high</option>
      <option value="price_desc">Price: high to low</option>
      <option value="mileage">Lowest mileage</option>
      <option value="year">Year: newest</option>
    </select>
    <div class="views" role="group" aria-label="Listing layout">
      ${Object.entries(VIEWS).map(([key, name]) => `<button class="icon-btn" data-view="${key}" aria-label="${name} view" title="${name} view" aria-pressed="${S.view === key}">${ICON[key]}</button>`).join("")}
    </div>`;
  const views = $("#tabs-end").querySelectorAll("[data-view]");
  for (const b of views) b.onclick = () => {
    if (S.view === b.dataset.view) return;
    const from = boxOf([...views].find((btn) => btn.getAttribute("aria-pressed") === "true"));
    S.view = b.dataset.view;
    localStorage.setItem("listing-view", S.view);
    for (const btn of views) btn.setAttribute("aria-pressed", String(btn === b));
    $("#results").dataset.layout = S.view;
    const edited = activeEditor?.form.closest(".card");
    if (edited) coverCard(edited, true);
    revealResults(); // cards of another size would slide over each other, so they fade in at their new place
    travel(from, b);
  };
  $("#results").dataset.layout = S.view;
  const qf = $("#qf"), qf2 = $("#qf2");
  const pick = (series, group = "") => () => { q.series = series; q.group = group; updateResults(); };
  if (SL.length) {
    const seg = document.createElement("div");
    seg.className = "seg";
    seg.setAttribute("role", "group");
    const add = (key, label, n) => {
      const name = /^Series \d+$/i.test(label)
        ? `<span class="long-label">${esc(label)}</span><span class="short-label">${esc(key)}</span>` : esc(label);
      const b = qfBtn(`${name} <span class="count">${n}</span>`, q.series === key, pick(key));
      b.setAttribute("aria-label", `${label} ${n}`);
      b.className = "seg-btn" + (q.series === key ? " on" : "");
      b.dataset.key = key;
      seg.appendChild(b);
    };
    add("", "All", base.length);
    for (const x of SL) add(x.key, x.label, cnt(base, (l) => l.series === x.key));
    const unk = cnt(base, (l) => !l.series);
    if (unk) add("_none", "Unknown", unk);
    qf.appendChild(seg);
    seg.scrollLeft = seriesScroll;
  }
  if (excl && !$("#exclude input")) {
    const model = P.key.split("|")[1];
    const t = document.createElement("label");
    t.className = "switch";
    t.title = `Hides parts, other ${P.key.split("|")[0]} models and similar results`;
    t.innerHTML = `<input type="checkbox" ${q.hide ? "checked" : ""}><span class="track"></span>Hide non-${esc(model)} <span class="muted num"></span>`;
    t.querySelector("input").onchange = (e) => { q.hide = e.target.checked; updateResults(); };
    $("#exclude").appendChild(t);
  }
  if (excl) $("#exclude .num").textContent = otherCount ? `(${otherCount})` : "";
  if (groups.length) {
    const cluster = (label, gs) => {
      if (label) qf2.insertAdjacentHTML("beforeend", `${qf2.children.length ? '<span class="divider"></span>' : ""}<span class="qf-label">${esc(label)}</span>`);
      for (const g of gs) qf2.appendChild(qfBtn(`${esc(g.label)} <span class="count">${g.count}</span>`, q.group === g.key, pick(q.series, q.group === g.key ? "" : g.key)));
    };
    const rv = groups.filter((g) => g.key.startsWith("s2-rover")), ty = groups.filter((g) => g.key.startsWith("s2-toy"));
    const rest = groups.filter((g) => !rv.includes(g) && !ty.includes(g));
    if (rv.length) cluster("Rover", rv);
    if (ty.length) cluster("Toyota", ty);
    if (rest.length) cluster(rv.length || ty.length ? "Other" : "", rest);
  }
  [qf, qf2].forEach((el, i) => {
    el.hidden = !el.children.length;
    el.scrollLeft = prevScroll[i] || 0;
    const fade = () => el.classList.toggle("fade-r", el.scrollLeft + el.clientWidth < el.scrollWidth - 4);
    el.onscroll = fade;
    requestAnimationFrame(fade);
  });
  qf.parentElement.parentElement.hidden = !qf.children.length && !qf2.children.length;
  $("#sort").value = S.sort;
  $("#sort").onchange = (e) => { S.sort = e.target.value; localStorage.setItem("sort", S.sort); updateResults(); };
  $("#show-sold").checked = S.showSold;
  $("#show-sold").onchange = (e) => { S.showSold = e.target.checked; updateResults(); };

  const out = $("#results");
  if (!S.listings.length && S.loading) {
    out.innerHTML = `<div class="grid">${'<div class="card sk-card"><div class="photo sk"></div><div class="body"><span class="sk sk-line w40"></span><span class="sk sk-line"></span><span class="sk sk-line w60"></span></div></div>'.repeat(6)}</div>`;
    return;
  }
  // Sold cars sit behind "Show sold". Say so when someone filters on auctions, or when a favorite is sold.
  const isPast = q.favorites ? (l) => !l.active : q.choices.sale?.has("auction") ? isResult : null;
  const past = !S.showSold && isPast ? S.listings.filter((l) => isPast(l) && passes(correctedListing(l))).length : 0;
  const pastName = q.favorites ? "sold favorite" : "past auction result";
  const pastButton = (cls = "") => past ? `<button class="${cls}" id="past-results">Show ${nf.format(past)} ${pastName}${past === 1 ? "" : "s"}</button>` : "";
  const showPast = () => { if (past) $("#past-results").onclick = () => { S.showSold = true; updateResults(); }; };
  if (!rows.length && q.favorites && !past && !S.listings.some(isFavorite)) {
    out.innerHTML = `<div class="empty"><div class="ico">${ICON.heart}</div><h2>No favorites yet</h2><p>Tap the heart on a listing to keep it here.</p><button class="btn btn-secondary" id="qf-clear">Show all listings</button></div>`;
    $("#qf-clear").onclick = clearViewFilters;
    return;
  }
  if (!rows.length) {
    const busy = S.state.refreshing || c.waiting || (c.source_status || []).some((s) => !s.pending && s.covered && srcState(s) == null);
    out.innerHTML = listings.length
      ? `<div class="empty"><div class="ico">${ICON.search}</div><h2>No matches</h2><p>None of the ${nf.format(listings.length)} listings match this selection.</p>${pastButton("btn btn-primary")}${anyQf ? '<button class="btn btn-secondary" id="qf-clear">Clear filters</button>' :
        `<button class="btn btn-secondary" id="show-country">Show ${esc(S.state.countries?.[HIDDEN_COUNTRY] || HIDDEN_COUNTRY)}</button>`}</div>`
      : busy
        ? `<div class="empty"><div class="ico">${ICON.search}</div><h2>Searching…</h2><p>Results appear after the scan.</p></div>`
        : `<div class="empty"><div class="ico">${ICON.car}</div><h2>Nothing for sale right now</h2></div>`;
    const clr = $("#qf-clear");
    if (clr) clr.onclick = clearViewFilters;
    const country = $("#show-country");
    if (country) country.onclick = () => { delete q.choices.country; updateResults(); };
    showPast();
    return;
  }
  const grouped = groupListings(rows, paintOverride).sort(SORTERS[S.sort] || SORTERS.newest);
  const unpinned = S.groupMatches ? grouped : rows, visible = pinsFirst(unpinned);
  onScreen = { base, unpinned, cards: visible };
  const narrowed = anyQf || rows.length < base.length;
  if (narrowed || grouped.length < rows.length) {
    out.insertAdjacentHTML("beforeend", `<div class="result-note">
      <span>${nf.format(rows.length)}${narrowed ? " of " + nf.format(base.length) : ""} ads${visible.length < rows.length ? " · " + nf.format(visible.length) + " cards" : ""}</span>
      ${pastButton()}
      ${grouped.length < rows.length ? `<button id="group-matches" title="Match ads from different sites in the same country by mileage, year and price, allowing small differences">${S.groupMatches ? "Show all ads" : "Group likely duplicates"}</button>` : ""}
    </div>`);
    showPast();
    const toggle = $("#group-matches");
    if (toggle) toggle.onclick = () => {
      S.groupMatches = !S.groupMatches;
      localStorage.setItem("group-matches", String(S.groupMatches));
      updateResults();
    };
  }
  const grid = document.createElement("div");
  grid.className = "grid";
  const now = Date.now() / 1000;
  // "New" only for listings that appeared after the first scan, not for everything found on day one
  const firstScan = (S.history[0]?.ts || c.created || 0) + 3600;
  for (const l of visible) {
    const card = listingCard(l, P, now, firstScan);
    paintMark(card, "favorites", isFavorite(l));
    paintMark(card, "pins", isPinned(l));
    grid.appendChild(card);
  }
  out.appendChild(grid);
}

const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const dateYearFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const timeFmt = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
/** Short state of an auction lot: "Ends 30 Dec", "Sale 17 Feb", "Sold 5 Dec". */
function saleText(l) {
  const at = l.sale_at && new Date(l.sale_at * 1000);
  const day = at && (at.getFullYear() === new Date().getFullYear() ? dateFmt : dateYearFmt).format(at);
  if (isResult(l)) return day ? `Sold ${day}` : "Sold";
  if (!l.active) return "Ended";
  if (l.sale_state === "available") return "Unsold, on offer";
  if (!day) return l.sale_state === "upcoming" ? "Upcoming sale" : "Live auction";
  return `${l.sale_state === "upcoming" ? "Sale" : "Ends"} ${day}`;
}
/** What the price of an auction lot stands for. */
function priceKind(l) {
  if (!l.auction) return "";
  if (l.price == null) return isResult(l) ? "Price not published" : l.estimate ? `Estimate ${l.estimate}` : l.sale_state === "live" ? "No bids yet" : "No estimate yet";
  if (l.price_type === "sold" || isResult(l)) return "Sale price";
  if (l.price_type === "estimate") return l.estimate && /\d.*[-–].*\d/.test(l.estimate) ? `Estimate ${l.estimate}` : "Low estimate";
  return "Current bid";
}
function whenText(l) {
  if (l.auction) return saleText(l);
  if (!l.first_seen) return "";
  const d = new Date(l.first_seen * 1000);
  // The year takes the place of the time, so the website name keeps its room.
  return "Found " + (d.getFullYear() === new Date().getFullYear() ? `${dateFmt.format(d)}, ${timeFmt.format(d)}` : dateYearFmt.format(d));
}

// Source feeds mix mechanical horsepower, metric horsepower and kilowatts.
function powerBhp(l) {
  if (Object.hasOwn(l, "bhp")) return listingNumber(l.bhp, 1);
  for (const raw of [l.power, l.version, l.title]) {
    const text = String(raw || "");
    const bhp = text.match(/\b(\d{1,4})\s*bhp\b/i);
    const metric = text.match(/\b(\d{1,4})\s*(?:ps|pk|cv|ch|pferde)\b/i);
    const kw = text.match(/\b(\d{1,4})\s*kw\b/i);
    const hp = text.match(/\b(\d{1,4})\s*hp\b/i);
    if (bhp) return +bhp[1];
    if (metric) return Math.round(+metric[1] * 0.98632);
    if (kw) return Math.round(+kw[1] * 1.34102);
    if (hp) return +hp[1];
  }
  return null;
}

function priceArrow(l) {
  if (l.auction) return ""; // bids only go up
  const previous = l.previous_price ?? l.first_price;
  if (previous == null || l.price == null || previous === l.price) return "";
  const down = previous > l.price;
  const label = `Price ${down ? "down" : "up"} ${money(Math.abs(l.price - previous), l.currency)} from ${money(previous, l.currency)}`;
  return `<span class="change ${down ? "down" : "up"}" role="img" aria-label="${esc(label)}" title="${esc(label)}">
    <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 16V4M4.5 9.5 10 4l5.5 5.5"/></svg></span>`;
}

/** The name to show: the one set by hand, else a short one built from the ad. */
function listingTitle(l) {
  if (l.name) return l.name;
  const c = car();
  return carName(l, c?.make, c?.model, presetFor(c?.make, c?.model)?.exclude_match);
}

// The form covers its card in the grid. Keep it alive through sorting, filtering, background updates and the other views.
let activeEditor = null;
const EDIT_FIELDS = {
  title: "Car name", series: "Series", group: "Version", year: "Build year", mileage: "Mileage (km)",
  bhp: "Bhp", price: "Price", color: "Color", fuel: "Fuel", country: "Country",
};

// The opaque form covers the card, so its content only has to be out of reach. Never hide it with a CSS :has() rule:
// Safari keeps such a rule after the form is gone and leaves the card blank.
function coverCard(card, covered) {
  card.classList.toggle("editing", covered);
  card.style.contentVisibility = "visible";
  for (const node of card.children) if (!node.matches(".listing-editor")) node.inert = covered && S.view === "grid";
}

function attachEditor(card) {
  $(".listing-editor.leaving", card)?.remove();
  card.append(activeEditor.form);
  coverCard(card, true);
}

function closeListingEditor() {
  const form = activeEditor?.form, card = form?.closest(".card");
  activeEditor = null;
  if (card) coverCard(card, false);
  if (!form) return;
  // The next editor uses the same ids.
  for (const node of form.querySelectorAll("[id]")) node.removeAttribute("id");
  leave(form, () => form.remove());
}

function openListingEditor(card, listing) {
  if (activeEditor?.form.inert) return;
  closeListingEditor();

  const carId = S.carId, id = listing.id, locked = readOnly();
  const original = S.listings.find((row) => row.id === id);
  const scanned = scannedListing(original);
  // The name the card would have without a manual one: it follows the manual series, version and figures.
  const shown = correctedListing(original);
  const unnamed = !shown.name ? shown : { ...shown, name: "", title: original.title, version: original.version,
    bhp: manualFields(original).bhp ?? original.bhp };
  const automatic = {
    title: listingTitle(unnamed), series: scanned.series || "", group: scanned.group || "", year: original.year,
    mileage: original.mileage, bhp: powerBhp(original), color: listingChoice(original, "color", true),
    fuel: listingChoice(scanned, "fuel"),
    country: scanned.country, price: original.price,
  };
  // The price check needs the scanned row, not the corrected card.
  const saved = { ...manualFields(original), color: paintOverride(listing) };
  const ids = carAdIds(listing), sites = otherSites(ids);
  const list = car()?.series_list || [];
  const groupsOf = (key) => list.find((x) => x.key === key)?.groups || [];
  const series = list.some((x) => x.key === saved.series) ? saved.series : automatic.series;
  const savedGroup = (key) => groupsOf(key).some((g) => g.key === saved.group) ? saved.group : null;
  const automaticGroup = (key) => (key === automatic.series && groupsOf(key).some((g) => g.key === automatic.group) ? automatic.group : "");
  // "Unknown" is only a choice where the scan does not know the answer either.
  const open = (known, options) => (known ? options : [["", "Unknown"], ...options]);
  const versions = (key) => open(automaticGroup(key), groupsOf(key).map((g) => [g.key, g.label]));
  const countries = new Map(filterOptions("country"));
  if (original.country && !countries.has(original.country)) countries.set(original.country, original.country);
  const choices = {
    series: open(list.some((x) => x.key === automatic.series), list.map((x) =>
      [x.key, x.key === automatic.series && scanned.series_estimated ? `${x.label} (estimated)` : x.label])),
    group: versions(series),
    color: Object.entries(FILTER_OPTIONS.color),
    fuel: open(automatic.fuel, Object.entries(FILTER_OPTIONS.fuel)),
    country: [["", "Unknown"], ...countries],
  };
  const values = {
    ...automatic, ...Object.fromEntries(Object.entries(saved).filter(([, value]) => value != null)),
    series, group: savedGroup(series) ?? automaticGroup(series),
  };
  if (!Object.hasOwn(FILTER_OPTIONS.fuel, values.fuel)) values.fuel = automatic.fuel;
  const currency = original.currency || "EUR";
  // A phone reads a typed "25.000" as 25, so only a car that cheap may take such a number.
  const minPrice = [automatic.price, values.price].some((price) => price != null && price < 100) ? 1 : 100;
  const absent = { series: !list.length, group: !list.some((x) => x.groups?.length) };
  // "Series 1 (estimated)" does not fit beside the version.
  const wide = { series: absent.group || scanned.series_estimated, group: scanned.series_estimated };
  const optionsHtml = (options, value) => options.map(([code, name]) =>
    `<option value="${esc(code)}" ${code === value ? "selected" : ""}>${esc(name)}</option>`).join("");
  const shownAutomatic = (key) => choices[key]?.find(([code]) => code === automatic[key])?.[1] ?? automatic[key] ?? "Unknown";
  const form = document.createElement("form");
  form.className = "listing-editor";
  form.tabIndex = -1; // Escape keeps working after a click beside the fields.
  form.setAttribute("aria-label", "Edit listing");
  form.innerHTML = `
    <div class="edit-fields">${Object.entries(EDIT_FIELDS).filter(([key]) => !absent[key]).map(([key, label]) => {
      const value = values[key] ?? "";
      const attrs = key === "title" ? 'type="text"' : 'type="number" inputmode="numeric" step="1" ' +
        (key === "year" ? 'min="1000" max="9999"' : key === "bhp" ? 'min="1"' : key === "price" ? `min="${minPrice}"` : 'min="0"');
      const shown = key !== "price" ? label : `${label} (${currency === "EUR" ? "€" : esc(currency)})`;
      const control = choices[key]
        ? `<select class="select" id="edit-${key}" name="${key}">${optionsHtml(choices[key], value)}</select>`
        : `<input id="edit-${key}" name="${key}" ${attrs} value="${esc(value)}" placeholder="–" autocomplete="off">`;
      return `<div class="edit-field${wide[key] ? " wide" : ""}" data-field="${key}">
        <div><label for="edit-${key}">${shown}</label>
          ${!locked && saved[key] != null ? `<button type="button" data-restore="${key}" aria-label="Restore automatic ${label.toLowerCase()}"
            title="Use ${esc(shownAutomatic(key) || "Unknown")} from the latest scan">${ICON.restore}</button>` : ""}
        </div>${control}
      </div>`;
    }).join("")}
      <p class="form-error" role="alert"></p>
      <p class="muted small">${locked ? "Add a GitHub token in Settings to edit this listing." :
        GH.on ? `${sites ? `Also changes this car on ${esc(sites)}, except the name.` : "Only this ad will change."} Edits are public on GitHub.` :
        sites ? `Also changes this car on ${esc(sites)} in this browser, except the name.` : "Edits apply to this ad in this browser."}</p>
    </div>
    <div class="edit-actions">
      <button type="button" class="btn btn-ghost edit-cancel">Cancel</button>
      ${locked ? '<button type="button" class="btn btn-primary edit-settings">Open settings</button>' :
        '<button type="submit" class="btn btn-primary">Save changes</button>'}
    </div>`;

  const controls = [...form.querySelectorAll("input, select")], error = $(".form-error", form);
  const initial = new Map(controls.map((input) => [input.name, input.value.trim()]));
  const restore = new Set(), touched = new Set();
  const pickedSeries = form.elements.namedItem("series"), version = form.elements.namedItem("group");
  // The versions on offer are those of the series now picked in the form.
  const showVersions = () => {
    if (!version) return;
    const key = pickedSeries.value;
    version.innerHTML = optionsHtml(versions(key), savedGroup(key) ?? automaticGroup(key));
    version.disabled = locked || !key;
    restore.delete("group");
    touched.delete("group");
  };
  if (version) version.disabled = !series;
  const cancel = () => {
    const button = $(".edit-listing", form.closest(".card"));
    closeListingEditor();
    button.focus({ preventScroll: true });
  };
  for (const button of form.querySelectorAll("[data-restore]")) {
    button.onclick = () => {
      const key = button.dataset.restore;
      const input = form.elements.namedItem(key);
      if (key === "series") {
        input.value = automatic.series;
        showVersions();
      } else input.value = key === "group" ? automaticGroup(pickedSeries.value) : automatic[key] ?? "";
      restore.add(key);
      button.hidden = true;
      input.focus();
    };
  }
  form.oninput = (event) => {
    restore.delete(event.target.name);
    touched.add(event.target.name);
    if (event.target === pickedSeries) showVersions();
  };
  form.onkeydown = (event) => { if (event.key === "Escape") cancel(); };
  $(".edit-cancel", form).onclick = cancel;
  if (locked) {
    for (const input of controls) input.disabled = true;
    $(".edit-settings", form).onclick = () => { cancel(); openSettings(); };
  }
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (locked || form.inert) return;
    const changes = {};
    for (const input of controls) {
      const key = input.name, value = input.value.trim();
      if (restore.has(key)) changes[key] = null;
      else if (key === "group") {
        // Only a picked version is stored. A saved one of another series is dropped.
        if (touched.has(key) && value !== initial.get(key)) changes[key] = value || null;
        else if (saved.group && !savedGroup(pickedSeries.value)) changes[key] = null;
      } else if (value !== initial.get(key)) {
        if (key === "country") changes[key] = value;
        else if (!value) changes[key] = null;
        else changes[key] = input.type === "number" ? input.valueAsNumber : value;
      }
    }
    if (!Object.keys(changes).length) return cancel();
    const submit = $("button[type=submit]", form);
    error.textContent = "";
    form.inert = true;
    submit.textContent = "Saving…";
    try {
      await saveCorrections(carId, ids, changes);
      if (activeEditor?.form === form) closeListingEditor();
      if (S.carId === carId && S.tab === "listings") {
        renderTab();
        const updated = document.querySelector(`[data-listing="${CSS.escape(id)}"]`)?.closest(".card");
        if (updated) coverCard(updated, false);
        (updated?.querySelector(".edit-listing") || $("#filter-toggle"))?.focus({ preventScroll: true });
      }
      toast("Listing saved.");
    } catch (err) {
      error.textContent = err.message;
      error.scrollIntoView({ block: "nearest" });
    } finally {
      form.inert = form.classList.contains("leaving");
      submit.textContent = "Save changes";
    }
  };
  activeEditor = { carId, id, form };
  attachEditor(card);
  // A car without a series most likely needs one, and a select does not open a phone's keyboard.
  const first = locked ? $(".edit-settings", form) : pickedSeries && !series ? pickedSeries : form.elements.namedItem("title");
  // A card that is taller than the window can leave the first control out of view.
  for (const node of [card, first]) node.scrollIntoView({ block: "nearest" });
  first.focus({ preventScroll: true });
  enter(form, { opacity: 0, transform: "scale(.985)" }, 180); // after the scroll has measured it
}

// A photo fades in the first time it loads. Later renders show it at once.
const shownPhotos = new Set();
function fadeInOnce(img, url) {
  if (shownPhotos.has(url)) return;
  if (img.complete && img.naturalWidth) return void shownPhotos.add(url);
  img.onload = () => {
    if (!shownPhotos.has(url)) enter(img, { opacity: 0 }, 250);
    shownPhotos.add(url);
  };
}

function listingCard(l, P, now, firstScan = 0) {
  const seen = l.matches ? Math.min(l.first_seen, ...l.matches.map(m => m.first_seen)) : l.first_seen;
  const isNew = now - seen < 86400 && seen > firstScan;
  const bhp = powerBhp(l);
  const color = listingChoice(l, "color");
  const paintLabel = color + (paintOverride(l) ? " (manual)" : color !== "Unknown" && l.color_estimated ? " (estimated)" : "");
  const estimatedPower = bhp != null && l.bhp_estimated;
  const specs = [estimatedPower ? "Estimated engine power" : l.power, l.fuel].filter(Boolean).join(" · ");
  const title = listingTitle(l);
  const band = typicalBand(P, l);
  const country = S.state.countries?.[l.country] || l.country || "";
  const place = [country, l.city].filter(Boolean).join(" · ");
  const src = l.source === "mobilede" && l.id.startsWith("autouncle:")
    ? "mobile.de via AutoUncle" : l.source_name || l.source || "";
  const kind = priceKind(l);
  const alt = l.price_eur != null && l.currency !== "EUR" && l.price != null;
  const card = document.createElement("article");
  card.className = "card" + (l.active ? "" : " sold");
  card.dataset.id = l.id;
  card.innerHTML = `
    <a class="photo" href="${esc(l.url)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">
      ${l.image ? `<img loading="lazy" decoding="async" src="${esc(l.image)}" alt="" referrerpolicy="no-referrer">` : ""}
      <span class="noimg" ${l.image ? "hidden" : ""}>${ICON.photo}</span>
    </a>
    <div class="loc" title="${esc(place)}">${flag(l.country)}<span class="clamp1">${esc(place)}</span></div>
    <div class="badges">
      ${l.auction ? `<span class="badge auction">${ICON.gavel}<span>Auction</span></span>` : ""}
      ${!l.active ? `<span class="badge">${l.auction && !isResult(l) ? "Ended" : "Sold"}</span>` : isNew ? '<span class="badge new">New</span>' : ""}
      ${band && l.price_eur && (!l.auction || isResult(l)) && (l.price_eur < band.lo || l.price_eur > band.hi) ?
        `<span class="badge" title="Typical ${esc(band.label)} asking price ${eur(band.lo)}–${eur(band.hi)}">${l.price_eur < band.lo ? "Below" : "Above"} typical</span>` : ""}
    </div>
    <div class="marks">${markButton("pins", title)}${markButton("favorites", title)}</div>
    <button class="icon-btn hist" data-hist title="Price history" aria-label="Price history for ${esc(title)}">${ICON.chart}</button>
    <div class="photo-paint" data-label="${esc(paintLabel)}">${paintSwatch(color, `Exterior color: ${paintLabel}`)}
      <button type="button" data-listing="${esc(l.id)}" aria-haspopup="dialog" aria-label="Edit exterior color for ${esc(title)}, ${esc(paintLabel)}"></button>
    </div>
    <div class="listing-heading">
      <span class="title clamp1" title="${esc(l.ad_text || adText(l) || title)}">${esc(title)}</span>
      <button type="button" class="icon-btn sm edit-listing" title="Edit listing"
        aria-label="Edit listing for ${esc(title)}">${ICON.edit}</button>
    </div>
    <div class="byline">
      <span class="source" title="${esc(src)}">${siteLogo(l.source)}<a class="clamp1" href="${esc(l.url)}" target="_blank" rel="noopener" aria-label="View listing on ${esc(src)}">${esc(src)}</a>
        ${l.matches ? `<button class="more-ads" title="Possible matches on ${esc(l.matches.map(m => m.source_name).join(", "))}" aria-label="Show ${l.matches.length} other matching ad${l.matches.length === 1 ? "" : "s"}">+${l.matches.length}</button>` : ""}</span>
      ${l.first_seen ? `<span class="when" title="${l.auction ? "Auction date" : "First seen by the tracker"}">${ICON.clock}<span class="clamp1">${esc(whenText(l))}</span></span>` : ""}
    </div>
    <div class="facts">
      <span title="Build year" aria-label="Build year ${esc(l.year || "unknown")}">${ICON.year}${esc(l.year || "–")}</span>
      <span title="Mileage">${ICON.mileage}${l.mileage == null ? "–" : nf.format(l.mileage)} km</span>
      <span title="${esc(specs || "Engine power")}">${ICON.power}${estimatedPower ? "≈" : ""}${bhp ?? "–"} bhp</span>
    </div>
    <div class="price-row">
      <span class="price">${esc(l.price_eur != null ? eur(l.price_eur) : money(l.price, l.currency))}${priceArrow(l)}</span>
      ${alt ? `<span class="price-alt">${esc(money(l.price, l.currency))}</span>` : ""}
      ${kind ? `<span class="price-kind clamp1" title="${esc(kind)}">${esc(kind)}</span>` : ""}
    </div>
    <a class="btn visit" href="${esc(l.url)}" target="_blank" rel="noopener" aria-label="View listing for ${esc(title)}"><span>View listing</span>${ICON.arrow}</a>`;
  $(".edit-listing", card).onclick = () => openListingEditor(card, l);
  for (const btn of card.querySelectorAll("[data-mark]")) btn.onclick = () => toggleMark(btn.dataset.mark, l);
  $("[data-listing]", card).onclick = () => openPaintDialog(l, title, src);
  if (activeEditor?.carId === S.carId && activeEditor.id === l.id) attachEditor(card);
  const img = card.querySelector(".photo img");
  const logo = card.querySelector(".src-logo");
  if (logo) logo.onerror = () => { logo.hidden = true; };
  if (img) img.onerror = () => { img.remove(); card.querySelector(".noimg").hidden = false; };
  if (img) fadeInOnce(img, l.image);
  for (const btn of card.querySelectorAll("[data-hist], .more-ads")) btn.onclick = () => openListingHistory(l);
  return card;
}

/* ------------------------------------------------------------------ price history */
const eurShort = (v) => (Math.abs(v) >= 10000 ? `€${nf.format(Math.round(v / 1000))}k` : eur(v));
const tipRow = (k, v) => `<div class="tr"><span>${esc(k)}</span><span>${esc(v)}</span></div>`;

function renderHistory(body) {
  const snaps = S.history;
  if (S.loading && !snaps.length) {
    body.innerHTML = `<div class="chart-card"><span class="sk sk-line w40" style="margin:0 0 10px"></span><span class="sk" style="height:240px"></span></div>`;
    return;
  }
  if (snaps.length < 2) {
    body.innerHTML = `<div class="empty"><div class="ico">${ICON.chart}</div><h2>History is building up</h2><p>A data point is saved with each full scan, at most once an hour. Come back after a few scans to see how prices move.${snaps.length === 1 ? ` First point saved ${esc(fmtDate(snaps[0].ts))}.` : ""}</p></div>`;
    return;
  }
  const first = snaps[0], last = snaps[snaps.length - 1];
  const d = last.median != null && first.median != null ? last.median - first.median : 0;
  const dc = last.count - first.count;
  body.innerHTML = `
    <div class="chart-card">
      <div class="chart-head">
        <div><h3>Market price</h3><div class="sub muted small">Median asking price of listings for sale, in euros</div></div>
        <div class="kpi"><div class="v">${esc(eur(last.median))}</div><div class="d ${d < 0 ? "down" : ""}">${d ? `${d < 0 ? "↓" : "↑"} ${esc(eur(Math.abs(d)))}` : "No change"} since ${esc(fmtDate(first.ts, false))}</div></div>
      </div>
      <div id="market-chart"></div>
      <div class="legend"><span><i></i>Median</span><span><i class="l2"></i>Average</span><span><i class="band"></i>Lowest to highest</span></div>
      <details class="table-toggle"><summary>Show as table</summary>
        <div class="table-wrap"><table class="data-table"><thead><tr><th>Date</th><th>Listings</th><th>Median</th><th>Average</th><th>Lowest</th><th>Highest</th></tr></thead>
        <tbody>${[...snaps].reverse().map((s) => `<tr><td>${esc(fmtDate(s.ts))}</td><td>${s.count}</td><td>${eur(s.median)}</td><td>${eur(s.avg)}</td><td>${eur(s.min)}</td><td>${eur(s.max)}</td></tr>`).join("")}</tbody></table></div>
      </details>
    </div>
    <div class="chart-card">
      <div class="chart-head">
        <div><h3>Listings for sale</h3><div class="sub muted small">Number of listings at each scan</div></div>
        <div class="kpi"><div class="v">${nf.format(last.count)}</div><div class="d">${dc ? `${dc < 0 ? "↓" : "↑"} ${nf.format(Math.abs(dc))}` : "No change"} since ${esc(fmtDate(first.ts, false))}</div></div>
      </div>
      <div id="count-chart"></div>
    </div>`;
  lineChart($("#market-chart"), snaps.map((s) => ({ x: s.ts, y: s.median, y2: s.avg, lo: s.min, hi: s.max, raw: s })), {
    fmt: eurShort,
    tip: (p) => `<b>${esc(fmtDate(p.x))}</b>${tipRow("Median", eur(p.raw.median))}${tipRow("Average", eur(p.raw.avg))}${tipRow("Range", `${eur(p.raw.min)} – ${eur(p.raw.max)}`)}${tipRow("Listings", String(p.raw.count))}`,
  });
  lineChart($("#count-chart"), snaps.map((s) => ({ x: s.ts, y: s.count })), {
    fmt: (v) => nf.format(Math.round(v)), height: 160, zero: true,
    tip: (p) => `<b>${esc(fmtDate(p.x))}</b>${tipRow("Listings", String(p.y))}`,
  });
}

function niceTicks(min, max, n = 4) {
  const pad = Math.max(Math.abs(max), Math.abs(min)) * 0.05;
  if (max - min < pad / 2) { min -= pad || 1; max += pad || 1; }
  const step0 = (max - min) / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(v);
  return out;
}

/** Line chart with optional band (lo/hi), dashed second line (y2), step mode, crosshair + tooltip (mouse and touch). */
function lineChart(el, pts, o = {}) {
  const W = el.clientWidth || 700, H = o.height || 240;
  const m = { l: 52, r: 12, t: 10, b: 26 };
  const xs = pts.map((p) => p.x);
  const ys = pts.flatMap((p) => [p.y, p.y2, p.lo, p.hi]).filter((v) => v != null);
  let x0 = Math.min(...xs), x1 = Math.max(...xs);
  if (o.extendTo && o.extendTo > x1) x1 = o.extendTo;
  if (x0 === x1) { x0 -= 3600; x1 += 3600; }
  const ticks = niceTicks(o.zero ? 0 : Math.min(...ys), Math.max(...ys));
  const y0 = ticks[0], y1 = ticks[ticks.length - 1];
  const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (W - m.l - m.r);
  const Y = (v) => H - m.b - ((v - y0) / (y1 - y0 || 1)) * (H - m.t - m.b);
  const path = (key) => {
    let d = "";
    pts.forEach((p, i) => {
      if (p[key] == null) return;
      if (!d) d = `M${X(p.x)},${Y(p[key])}`;
      else d += o.step ? `H${X(p.x)}V${Y(p[key])}` : `L${X(p.x)},${Y(p[key])}`;
      if (o.step && i === pts.length - 1 && o.extendTo) d += `H${X(x1)}`;
    });
    return d;
  };
  const span = x1 - x0;
  const nx = W < 480 || span < 3 * 3600 ? 3 : 5;
  const xt = Array.from({ length: nx }, (_, i) => x0 + (i / (nx - 1)) * span);
  const xfmt = (v) => new Date(v * 1000).toLocaleString("en-GB", span < 2 * 86400 ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" });
  let band = "";
  if (pts.some((p) => p.lo != null)) {
    band = `M${pts.map((p) => `${X(p.x)},${Y(p.hi)}`).join("L")}L${[...pts].reverse().map((p) => `${X(p.x)},${Y(p.lo)}`).join("L")}Z`;
  }
  el.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" style="height:${H}px" role="img" aria-label="Chart, see the table for values">
    ${ticks.map((t, i) => `<line class="grid-line ${i === 0 ? "base" : ""}" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${m.l - 10}" y="${Y(t) + 4}" text-anchor="end">${esc(o.fmt(t))}</text>`).join("")}
    ${xt.map((t, i) => `<text x="${X(t)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === nx - 1 ? "end" : "middle"}">${esc(xfmt(t))}</text>`).join("")}
    ${band ? `<path class="band" d="${band}"/>` : ""}
    ${pts.some((p) => p.y2 != null) ? `<path class="line-2" d="${path("y2")}"/>` : ""}
    <path class="line" d="${path("y")}"/>
    ${pts.length <= 30 ? pts.map((p) => `<circle class="dot" cx="${X(p.x)}" cy="${Y(p.y)}" r="3.5"/>`).join("") : ""}
    <line class="cross" y1="${m.t}" y2="${H - m.b}" x1="-10" x2="-10"/>
    <circle class="dot hover-dot" r="5" cx="-10" cy="-10"/>
    <rect x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}" fill="transparent" class="hit"/>
  </svg>`;
  const svg = el.querySelector("svg"), cross = svg.querySelector(".cross"), hd = svg.querySelector(".hover-dot");
  const tip = $("#tooltip");
  const hit = svg.querySelector(".hit");
  const move = (e) => {
    const r = svg.getBoundingClientRect();
    const mx = ((e.clientX - r.left) / r.width) * W;
    let best = pts[0];
    for (const p of pts) if (Math.abs(X(p.x) - mx) < Math.abs(X(best.x) - mx)) best = p;
    cross.setAttribute("x1", X(best.x)); cross.setAttribute("x2", X(best.x));
    hd.setAttribute("cx", X(best.x)); hd.setAttribute("cy", Y(best.y));
    svg.classList.add("hovering");
    tip.innerHTML = o.tip(best);
    tip.classList.add("show");
    const px = r.left + (X(best.x) / W) * r.width;
    const tx = Math.max(8, Math.min(px + 14, window.innerWidth - tip.offsetWidth - 8));
    tip.style.left = tx + "px";
    tip.style.top = Math.max(8, e.clientY - tip.offsetHeight - 14) + "px";
  };
  const leave = () => {
    tip.classList.remove("show");
    svg.classList.remove("hovering");
    cross.setAttribute("x1", -10); cross.setAttribute("x2", -10); hd.setAttribute("cx", -10);
  };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerdown", move);
  hit.addEventListener("pointerleave", leave);
  hit.addEventListener("pointercancel", leave);
}

async function openListingHistory(l) {
  const dlg = $("#history-dialog");
  const title = listingTitle(l);
  $("#history-title").textContent = title;
  $("#history-title").title = title;
  const body = $("#history-body");
  body.innerHTML = `<span class="sk sk-line w60" style="margin:0 0 14px"></span><span class="sk" style="height:220px"></span>`;
  openDialog(dlg);
  dlg.focus();
  let prices;
  try { ({ prices } = await api(`cars/${l.car_id}/listings/${encodeURIComponent(l.id)}/history`)); }
  catch (err) { body.innerHTML = `<p class="muted small">Could not load the price history. ${esc(err.message)}</p>`; return; }
  prices = prices || [];
  const first = prices[0], last = prices[prices.length - 1];
  const change = last && first ? last.price - first.price : 0;
  body.innerHTML = `
    <p class="hist-meta">${flag(l.country)} ${esc(l.source_name)} · listed since ${esc(fmtDate(l.first_seen, false))} · ${prices.length} price${prices.length === 1 ? "" : "s"} recorded
    ${change ? ` · <span style="color:var(${change < 0 ? "--good" : "--bad"})">${change < 0 ? "↓" : "↑"} ${esc(money(Math.abs(change), l.currency))}</span>` : ""}</p>
    ${l.matches ? `<div class="other-ads"><strong>Possible matches</strong>
      <p class="muted small">Same country, with matching or very close year, kilometres and asking price. Each ad keeps its own history.</p>
      ${l.matches.map(m => `<a href="${esc(m.url)}" target="_blank" rel="noopener noreferrer">${esc(m.source_name)}${m.price !== l.price ? ` · ${esc(money(m.price, m.currency))}` : ""} ${ICON.arrow}</a>`).join("")}</div>` : ""}
    <div id="listing-chart"></div>
    ${l.auction ? `<p class="muted small">Auction · ${esc(saleText(l))}${l.estimate ? ` · Estimate ${esc(l.estimate)}` : ""}. Bids and estimates are not part of the market price.</p>` : ""}
    ${prices.length < 2 ? `<p class="muted small">${prices.length ? "No price changes yet. Every change is recorded from now on." : "No price published yet."}</p>` : ""}
    <details class="table-toggle"><summary>Show as table</summary>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Date</th><th>Price</th></tr></thead>
      <tbody>${[...prices].reverse().map((p) => `<tr><td>${esc(fmtDate(p.ts))}</td><td>${esc(money(p.price, l.currency))}</td></tr>`).join("")}</tbody></table></div>
    </details>
    <div class="dialog-actions" style="border:0;padding-top:4px"><span class="spacer"></span><a class="btn btn-primary" href="${esc(l.url)}" target="_blank" rel="noopener">View listing ${ICON.arrow}</a></div>`;
  if (prices.length) {
    lineChart($("#listing-chart"), prices.map((p) => ({ x: p.ts, y: p.price })), {
      step: true, extendTo: Math.max(l.last_seen || 0, last.ts), height: 210, fmt: (v) => money(v, l.currency),
      tip: (p) => `<b>${esc(fmtDate(p.x))}</b>${tipRow("Price", money(p.y, l.currency))}`,
    });
  }
}

/* ------------------------------------------------------------------ car dialog */
function openCarDialog(c) {
  if (needToken()) return;
  S.editing = c;
  const form = $("#car-form");
  form.reset();
  $("#form-error").textContent = "";
  $("#dialog-title").textContent = c ? "Edit search" : "Add a car";
  $("#delete-car").hidden = !c;
  for (const k of ["make", "model", "label"]) form.elements[k].value = c?.[k] || "";
  openDialog($("#car-dialog"));
  form.elements.make.focus();
}

$("#car-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const el = e.target.elements;
  const body = { make: el.make.value, model: el.model.value, label: el.label.value };
  try {
    $("#save-car").disabled = true;
    if (S.editing) {
      await api(`cars/${S.editing.id}`, { method: "PUT", body });
    } else {
      const r = await api("cars", { method: "POST", body });
      S.carId = r.id;
      findListings.value = "";
      localStorage.setItem("car", r.id);
    }
    closeDialog($("#car-dialog"));
    S.listings = [];
    await refreshState();
    if (GH.on) afterWrite(); else schedulePoll(1500);
  } catch (err) {
    $("#form-error").textContent = err.message;
  } finally {
    $("#save-car").disabled = false;
  }
});

$("#delete-car").onclick = async () => {
  const c = S.editing;
  if (!c) return;
  const btn = $("#delete-car");
  if (btn.dataset.confirm !== "1") {
    btn.dataset.confirm = "1";
    btn.textContent = "Click again to remove";
    setTimeout(() => { btn.dataset.confirm = ""; btn.textContent = "Remove car"; }, 3000);
    return;
  }
  btn.dataset.confirm = "";
  btn.textContent = "Remove car";
  try { await api(`cars/${c.id}`, { method: "DELETE" }); } catch (err) { $("#form-error").textContent = err.message; return; }
  closeDialog($("#car-dialog"));
  QF.delete(c.id);
  S.carId = null;
  localStorage.removeItem("car");
  await refreshState();
  if (GH.on) toast("Saved. The car is removed.");
};

document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = () => closeDialog(b.closest("dialog"))));
document.querySelectorAll("dialog").forEach((d) => {
  d.addEventListener("click", (e) => { if (e.target === d && !d.querySelector("form[inert]")) closeDialog(d); });
  // Close on Escape ourselves, so the fade starts in the same frame.
  d.addEventListener("cancel", (e) => {
    if (!e.cancelable || d.querySelector("form[inert]")) return;
    e.preventDefault();
    closeDialog(d);
  });
  // The browser can also close a dialog by itself.
  d.addEventListener("close", () => { if (!closedHere.delete(d) && !d.open) leave(d); });
});

/* ------------------------------------------------------------------ polling */
/** Show a toast for an error only once until it changes (polling must not spam). */
function toastOnce(msg) {
  if (msg && msg !== S.lastErr) toast(msg);
  S.lastErr = msg || "";
}

let pollTimer = null;
function schedulePoll(ms) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(refreshState, ms ?? (S.state?.refreshing ? (GH.on ? 20000 : 4000) : GH.on ? 60000 : 30000));
}

async function refreshState() {
  try {
    const prev = S.state;
    S.state = await api("state");
    S.lastErr = "";
    const wasRefreshing = S.lastRefreshing;
    S.lastRefreshing = S.state.refreshing;
    renderTop();
    renderSidebar();
    const sig = (st) => JSON.stringify(st?.cars.find((c) => c.id === S.carId) || null);
    if (!prev || prev.generated !== S.state.generated || sig(prev) !== sig(S.state) || wasRefreshing !== S.state.refreshing) {
      const dialogOpen = document.querySelector("dialog[open]");
      if (!dialogOpen) renderMain();
      await loadCarData(!prev);
    } else if (car()) {
      if (!document.querySelector("dialog[open]")) renderSourceStatus(car());
      const corrections = (st) => JSON.stringify(SAVED.map((key) => st[key]?.[S.carId]));
      if (corrections(prev) !== corrections(S.state)) S.tab === "listings" ? renderTab() : showPrices(car());
    }
  } catch (e) {
    console.error(e);
    const u = $("#updated");
    u.hidden = false;
    u.classList.remove("busy");
    u.textContent = GH.on ? "Could not update" : "Server not reachable";
    u.title = e.message;
    toastOnce(e.message);
    if (!S.state) {
      $("#main").innerHTML = `<div class="empty"><div class="ico">${ICON.search}</div><h2>Could not load your cars</h2><p>${esc(e.message)}</p>${GH.on ? '<button class="btn btn-secondary" id="err-settings">Open settings</button>' : ""}</div>`;
      $("#car-list").innerHTML = "";
      const b = $("#err-settings");
      if (b) b.onclick = openSettings;
    }
  }
  schedulePoll();
}

presetsReady.finally(refreshState);
setInterval(() => S.state && renderTop(), 30000);
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { if (S.tab === "history" && car()) renderTab(); }, 200);
});
