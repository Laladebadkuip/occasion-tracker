"use strict";

/* ------------------------------------------------------------------ helpers */
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = new Intl.NumberFormat("en-GB");
const SYMBOL = { EUR: "€", GBP: "£", CHF: "CHF ", USD: "$", SEK: "SEK ", DKK: "DKK " };
const money = (v, cur = "EUR") => (v == null ? "–" : `${SYMBOL[cur] ?? cur + " "}${nf.format(Math.round(v))}`);
const eur = (v) => money(v, "EUR");
const flag = (iso) => (iso && /^[A-Z]{2}$/.test(iso) ? String.fromCodePoint(...[...iso].map((c) => 127397 + c.charCodeAt(0))) : "");
const KIND_LABEL = { marketplace: "Marketplaces", aggregator: "Aggregators", classic: "Classic & enthusiast", dealer: "Specialist dealers", "": "Other" };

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
  config: null, stateJson: null, meta: null, hist: new Map(), graceUntil: 0,
  get token() { return localStorage.getItem("ot_token") || ""; },
  get owner() {
    return localStorage.getItem("ot_owner") || (location.hostname.endsWith(".github.io") ? location.hostname.split(".")[0] : "");
  },
  get repo() { return localStorage.getItem("ot_repo") || location.pathname.split("/")[1] || ""; },
};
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
    const r = await fetch("meta.json");
    if (r.ok) GH.meta = await r.json();
  } catch (e) { /* optional */ }
  return GH.meta || {};
}

async function ghState() {
  const [cfg, st, meta, refreshing] = await Promise.all([ghRead("config.json"), ghRead("state.json"), ghMeta(), ghIsRefreshing()]);
  GH.config = cfg || { interval: "hour", cars: [] };
  if (!st || st.generated !== GH.stateJson?.generated) GH.hist.clear();
  GH.stateJson = st;
  const byId = new Map((st?.cars || []).map((c) => [c.id, c]));
  const cars = (GH.config.cars || []).map((c) => {
    const s = byId.get(c.id);
    const base = { ...c, name: c.label || [c.make, c.model].filter(Boolean).join(" ") || "Car", filters: c.filters || {} };
    if (s) return { ...s, ...base, active: s.active ?? 0, median_price: s.median_price ?? null, min_price: s.min_price ?? null, source_status: s.source_status || [], has_error: !!s.has_error };
    return { ...base, active: 0, median_price: null, min_price: null, source_status: [], has_error: false, waiting: true, last_run: null };
  });
  const pick = (k) => st?.[k] && (Array.isArray(st[k]) ? st[k].length : Object.keys(st[k]).length) ? st[k] : meta[k] || (k === "sources" ? [] : {});
  return {
    interval: GH.config.interval === "minute" ? "15min" : GH.config.interval || "hour",
    last_refresh: st?.last_refresh || st?.generated || null,
    generated: st?.generated || null,
    refreshing, cars,
    countries: pick("countries"), sources: pick("sources"), fuels: pick("fuels"), gears: pick("gears"), rates: pick("rates"),
  };
}

async function ghHistory(carId) {
  if (!GH.hist.has(carId)) GH.hist.set(carId, (await ghRead(`history/${carId}.json`)) || { snapshots: [], prices: {} });
  return GH.hist.get(carId);
}

function ghCleanCar(b, id) {
  return { id, make: (b.make || "").trim(), model: (b.model || "").trim(), label: (b.label || "").trim(), countries: b.countries || [], sources: b.sources || [], filters: b.filters || {} };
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
    await ghUpdateConfig((cfg) => { cfg.cars = cfg.cars.filter((c) => c.id !== id); });
    return { ok: true };
  }
  if (seg[0] === "cars" && seg[2] === "listings" && seg.length === 3) {
    const rows = GH.stateJson?.listings?.[seg[1]] || [];
    const all = new URLSearchParams(query).get("show") === "all";
    return { listings: all ? rows : rows.filter((l) => l.active) };
  }
  if (seg[0] === "cars" && seg[2] === "history" && seg.length === 3) return { snapshots: (await ghHistory(seg[1])).snapshots || [] };
  if (seg[0] === "cars" && seg[2] === "listings" && seg[4] === "history") {
    return { prices: (await ghHistory(seg[1])).prices?.[decodeURIComponent(seg[3])] || [] };
  }
  throw new Error(`Not available here: ${path}`);
}

async function api(path, opts = {}) {
  await modeReady;
  return GH.on ? ghApi(path, opts) : localApi(path, opts);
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
  $("#settings-dialog").showModal();
}
$("#settings").onclick = openSettings;
$("#settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target.elements;
  const set = (k, v) => (v.trim() ? localStorage.setItem(k, v.trim()) : localStorage.removeItem(k));
  set("ot_token", f.token.value); set("ot_owner", f.owner.value); set("ot_repo", f.repo.value);
  $("#settings-dialog").close();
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

/* ------------------------------------------------------------------ state */
const S = {
  state: null,
  carId: Number(localStorage.getItem("car")) || null,
  tab: location.hash === "#history" ? "history" : "listings",
  sort: localStorage.getItem("sort") || "newest",
  showSold: false,
  listings: [],
  history: [],
  editing: null,
  lastRefreshing: false,
};
const car = () => S.state?.cars.find((c) => c.id === S.carId);

/* ------------------------------------------------------------------ top bar */
$("#theme").onclick = () => {
  const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  localStorage.setItem("theme", t);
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
    if (GH.on) afterWrite(); else schedulePoll(1500);
  } catch (err) { toast(err.message); }
};
$("#add-car").onclick = () => openCarDialog(null);

function renderTop() {
  const st = S.state;
  $("#interval").value = st.interval;
  $("#updated").textContent = st.refreshing ? "Refreshing…" : `Updated ${ago(st.last_refresh || Math.max(0, ...st.cars.map((c) => c.last_run || 0)) || null)}`;
  $("#refresh").title = readOnly() ? "Add a GitHub token in Settings to refresh" : "Refresh now";
  $("#refresh").classList.toggle("spinning", !!st.refreshing);
}

/* ------------------------------------------------------------------ sidebar */
function renderSidebar() {
  const nav = $("#car-list");
  nav.innerHTML = "";
  for (const c of S.state.cars) {
    const b = document.createElement("button");
    b.className = "car-item" + (c.id === S.carId ? " active" : "");
    b.innerHTML = `<span class="name"></span><span style="display:flex;align-items:center;gap:8px">${c.has_error ? '<span class="err" title="A site had a problem"></span>' : ""}<span class="count">${c.active}</span></span>`;
    b.querySelector(".name").textContent = c.name;
    b.onclick = () => selectCar(c.id);
    nav.appendChild(b);
  }
  if (!S.state.cars.length) nav.innerHTML = '<p class="muted small" style="padding:0 12px">No cars yet.</p>';
}

async function selectCar(id) {
  S.carId = id;
  localStorage.setItem("car", id);
  S.listings = [];
  S.history = [];
  renderSidebar();
  renderMain();
  await loadCarData();
}

async function loadCarData() {
  const c = car();
  if (!c) return;
  const [l, h] = await Promise.all([
    api(`cars/${c.id}/listings?show=${S.showSold ? "all" : "active"}`),
    api(`cars/${c.id}/history`),
  ]);
  if (S.carId !== c.id) return;
  S.listings = l.listings;
  S.history = h.snapshots;
  renderMain();
}

/* ------------------------------------------------------------------ main */
function renderMain() {
  const main = $("#main");
  const c = car();
  const st0 = S.state;
  if (!S.state.cars.length) {
    const noMeta = !st0.sources.length;
    main.innerHTML = `<div class="empty"><h2>Add your first car</h2><p>Pick a make and model, choose countries and sites, and every active listing shows up here.${noMeta ? " The list of sites appears after the first scan." : ""}</p><button class="btn btn-primary" id="empty-add">+ Add car</button></div>`;
    $("#empty-add").onclick = () => openCarDialog(null);
    return;
  }
  if (!c) return selectCar(S.state.cars[0].id);

  const st = S.state;
  const filt = describeFilters(c.filters);
  main.innerHTML = `
    <div class="car-head">
      <div><h1 id="car-title"></h1><div class="sub muted small" id="car-sub"></div></div>
      <div class="head-actions">
        <button class="btn btn-ghost small" id="edit-car">Edit search</button>
      </div>
    </div>
    <div class="stats">
      <div class="stat"><div class="label">Active listings</div><div class="value">${nf.format(c.active)}</div></div>
      <div class="stat"><div class="label">Median price</div><div class="value">${eur(c.median_price)}</div></div>
      <div class="stat"><div class="label">Lowest price</div><div class="value">${eur(c.min_price)}</div></div>
    </div>
    <div class="toolbar"><div class="chips" id="country-chips"></div></div>
    <div class="source-status" id="source-status"></div>
    <div class="toolbar">
      <div class="tabs">
        <button class="tab ${S.tab === "listings" ? "active" : ""}" data-tab="listings">Listings</button>
        <button class="tab ${S.tab === "history" ? "active" : ""}" data-tab="history">Price history</button>
      </div>
      <span class="spacer"></span>
      <label class="toggle" ${S.tab !== "listings" ? "hidden" : ""}><input type="checkbox" id="show-sold" ${S.showSold ? "checked" : ""}> Show sold</label>
      <select class="select" id="sort" ${S.tab !== "listings" ? "hidden" : ""}>
        <option value="newest">Newest</option>
        <option value="price_asc">Price low to high</option>
        <option value="price_desc">Price high to low</option>
        <option value="mileage">Mileage</option>
        <option value="year">Year (newest)</option>
      </select>
    </div>
    <div id="tab-body"></div>`;
  $("#car-title").textContent = c.name;
  $("#car-sub").textContent = filt ? `Filters: ${filt}` : "No filters, showing everything";
  $("#edit-car").onclick = () => openCarDialog(c);

  // country chips toggle immediately
  const cc = $("#country-chips");
  for (const [iso, name] of Object.entries(st.countries)) {
    const on = c.countries.includes(iso);
    const b = chip(`${flag(iso)} ${name}`, on);
    b.title = on ? `Stop searching in ${name}` : `Also search in ${name}`;
    b.onclick = async () => {
      if (needToken()) return;
      const next = on ? c.countries.filter((x) => x !== iso) : [...c.countries, iso];
      if (!next.length) return;
      b.disabled = true;
      try { await api(`cars/${c.id}`, { method: "PUT", body: { ...carBody(c), countries: next } }); } catch (err) { toast(err.message); b.disabled = false; return; }
      await refreshState();
      if (GH.on) afterWrite(); else schedulePoll(1500);
    };
    cc.appendChild(b);
  }

  renderSourceStatus(c);

  main.querySelectorAll(".tab").forEach((t) => (t.onclick = () => { S.tab = t.dataset.tab; renderMain(); }));
  $("#sort").value = S.sort;
  $("#sort").onchange = (e) => { S.sort = e.target.value; localStorage.setItem("sort", S.sort); renderTab(); };
  $("#show-sold").onchange = (e) => { S.showSold = e.target.checked; loadCarData(); };
  renderTab();
}

function renderSourceStatus(c) {
  const el = $("#source-status");
  if (!el) return;
  el.innerHTML = "";
  if (c.waiting) {
    el.innerHTML = '<span class="waiting">Waiting for the first scan (usually 1-3 minutes)</span>';
    return;
  }
  for (const s of c.source_status) {
    const span = document.createElement("span");
    const b = document.createElement("b");
    b.textContent = s.name;
    span.appendChild(b);
    let text;
    if (!s.covered) { text = " not in selected countries"; span.className = "dim"; }
    else if (s.error) { text = ` ${s.error}`; span.className = "err"; }
    else if (s.last_run == null) text = S.state.refreshing ? " searching…" : " waiting";
    else text = ` ${nf.format(s.count || 0)} listing${s.count === 1 ? "" : "s"} · ${ago(s.last_run)}`;
    span.appendChild(document.createTextNode(text));
    el.appendChild(span);
  }
}

function renderTab() {
  const body = $("#tab-body");
  if (!body) return;
  if (S.tab === "history") return renderHistory(body);
  const c = car();
  let rows = [...S.listings];
  const key = { price_asc: (a, b) => (a.price_eur ?? 1e12) - (b.price_eur ?? 1e12), price_desc: (a, b) => (b.price_eur ?? -1) - (a.price_eur ?? -1),
    mileage: (a, b) => (a.mileage ?? 1e12) - (b.mileage ?? 1e12), year: (a, b) => (b.year ?? 0) - (a.year ?? 0),
    newest: (a, b) => b.first_seen - a.first_seen }[S.sort];
  rows.sort(key);
  if (!rows.length) {
    const busy = S.state.refreshing || c.waiting || c.source_status.some((s) => s.covered && s.last_run == null);
    body.innerHTML = busy
      ? `<div class="empty"><h2>Searching…</h2><p>Looking through the selected sites. This can take a minute.</p></div>`
      : `<div class="empty"><h2>No active listings</h2><p>Nothing matches right now. Try more countries or sites, or loosen the filters.</p></div>`;
    return;
  }
  const grid = document.createElement("div");
  grid.className = "grid";
  const now = Date.now() / 1000;
  for (const l of rows) {
    const drop = l.first_price && l.price < l.first_price ? l.first_price - l.price : 0;
    const isNew = now - l.first_seen < 86400;
    const meta = [l.year, l.mileage != null ? `${nf.format(l.mileage)} km` : null, l.fuel, l.gear].filter(Boolean).join(" · ");
    const card = document.createElement("article");
    card.className = "card";
    card.innerHTML = `
      <a class="photo" href="${esc(l.url)}" target="_blank" rel="noopener">
        ${l.image ? `<img loading="lazy" src="${esc(l.image)}" alt="" referrerpolicy="no-referrer">` : ""}
        <span class="noimg" ${l.image ? "hidden" : ""}>No photo</span>
        <span class="badges">
          ${!l.active ? '<span class="badge sold">Sold</span>' : ""}
          ${isNew && l.active ? '<span class="badge new">New</span>' : ""}
          ${drop ? `<span class="badge drop">↓ ${esc(money(drop, l.currency))}</span>` : ""}
        </span>
      </a>
      <div class="body">
        <div class="price">${esc(money(l.price, l.currency))}${l.currency !== "EUR" && l.price_eur ? `<span class="eur">≈ ${esc(eur(l.price_eur))}</span>` : ""}${drop ? `<s>${esc(money(l.first_price, l.currency))}</s>` : ""}</div>
        <div class="title"></div>
        <div class="meta"></div>
        <div class="loc"><span class="place"></span><span class="src"></span></div>
        <div class="actions">
          <a class="btn btn-primary" href="${esc(l.url)}" target="_blank" rel="noopener">View listing
            <svg viewBox="0 0 24 24"><path d="M7 17L17 7M9 7h8v8"/></svg></a>
          <button class="btn btn-ghost" data-hist>Price history</button>
        </div>
      </div>`;
    const title = [l.title, l.version].filter(Boolean).join(" ");
    card.querySelector(".title").textContent = title;
    card.querySelector(".title").title = title;
    card.querySelector(".meta").textContent = meta || " ";
    card.querySelector(".place").textContent = [flag(l.country), l.city || l.seller].filter(Boolean).join(" ");
    card.querySelector(".src").textContent = l.source_name || "";
    const img = card.querySelector("img");
    if (img) img.onerror = () => { img.remove(); card.querySelector(".noimg").hidden = false; };
    card.querySelector("[data-hist]").onclick = () => openListingHistory(l);
    grid.appendChild(card);
  }
  body.innerHTML = "";
  body.appendChild(grid);
}

/* ------------------------------------------------------------------ price history */
function renderHistory(body) {
  const snaps = S.history;
  if (snaps.length < 2) {
    body.innerHTML = `<div class="empty"><h2>History is building up</h2><p>A data point is saved with each full scan (at most once an hour). Come back after a few scans to see how prices move.${snaps.length === 1 ? ` First point saved ${esc(fmtDate(snaps[0].ts))}.` : ""}</p></div>`;
    return;
  }
  body.innerHTML = `
    <div class="chart-card">
      <h3>Market price over time</h3>
      <div class="sub muted small">Median asking price of active listings, in euros</div>
      <div id="market-chart"></div>
      <div class="legend"><span><i></i>Median</span><span><i class="l2"></i>Average</span><span><i class="band"></i>Lowest to highest</span></div>
      <details class="table-toggle"><summary>Show as table</summary>
        <table class="data-table"><thead><tr><th>Date</th><th>Listings</th><th>Median</th><th>Average</th><th>Lowest</th><th>Highest</th></tr></thead>
        <tbody>${[...snaps].reverse().map((s) => `<tr><td>${esc(fmtDate(s.ts))}</td><td>${s.count}</td><td>${eur(s.median)}</td><td>${eur(s.avg)}</td><td>${eur(s.min)}</td><td>${eur(s.max)}</td></tr>`).join("")}</tbody></table>
      </details>
    </div>
    <div class="chart-card">
      <h3>Listings over time</h3>
      <div class="sub muted small">Number of active listings at each scan</div>
      <div id="count-chart"></div>
    </div>`;
  lineChart($("#market-chart"), snaps.map((s) => ({ x: s.ts, y: s.median, y2: s.avg, lo: s.min, hi: s.max, raw: s })), {
    fmt: eur,
    tip: (p) => `<b>${esc(fmtDate(p.x))}</b><br>Median ${eur(p.raw.median)}<br>Average ${eur(p.raw.avg)}<br>Range ${eur(p.raw.min)} – ${eur(p.raw.max)}<br>${p.raw.count} listings`,
  });
  lineChart($("#count-chart"), snaps.map((s) => ({ x: s.ts, y: s.count })), {
    fmt: (v) => nf.format(Math.round(v)), height: 160, zero: true,
    tip: (p) => `<b>${esc(fmtDate(p.x))}</b><br>${p.y} listings`,
  });
}

function niceTicks(min, max, n = 4) {
  if (min === max) { min -= 1; max += 1; }
  const step0 = (max - min) / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(v);
  return out;
}

/** Line chart with optional band (lo/hi), dashed second line (y2), step mode, crosshair + tooltip. */
function lineChart(el, pts, o = {}) {
  const W = el.clientWidth || 700, H = o.height || 260;
  const m = { l: 64, r: 16, t: 12, b: 28 };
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
  const xt = [0, 0.25, 0.5, 0.75, 1].map((f) => x0 + f * span);
  const xfmt = (v) => new Date(v * 1000).toLocaleString("en-GB", span < 2 * 86400 ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" });
  let band = "";
  if (pts.some((p) => p.lo != null)) {
    band = `M${pts.map((p) => `${X(p.x)},${Y(p.hi)}`).join("L")}L${[...pts].reverse().map((p) => `${X(p.x)},${Y(p.lo)}`).join("L")}Z`;
  }
  el.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" style="height:${H}px" role="img" aria-label="Price chart">
    ${ticks.map((t) => `<line class="grid-line" x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/><text x="${m.l - 10}" y="${Y(t) + 4}" text-anchor="end">${esc(o.fmt(t))}</text>`).join("")}
    ${xt.map((t, i) => `<text x="${X(t)}" y="${H - 8}" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${esc(xfmt(t))}</text>`).join("")}
    ${band ? `<path class="band" d="${band}"/>` : ""}
    ${pts.some((p) => p.y2 != null) ? `<path class="line-2" d="${path("y2")}"/>` : ""}
    <path class="line" d="${path("y")}"/>
    ${pts.length <= 40 ? pts.map((p) => `<circle class="dot" cx="${X(p.x)}" cy="${Y(p.y)}" r="4"/>`).join("") : ""}
    <line class="cross" y1="${m.t}" y2="${H - m.b}" x1="-10" x2="-10"/>
    <circle class="dot hover-dot" r="5" cx="-10" cy="-10"/>
    <rect x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}" fill="transparent" class="hit"/>
  </svg>`;
  const svg = el.querySelector("svg"), cross = svg.querySelector(".cross"), hd = svg.querySelector(".hover-dot");
  const tip = $("#tooltip");
  const hit = svg.querySelector(".hit");
  hit.addEventListener("mousemove", (e) => {
    const r = svg.getBoundingClientRect();
    const mx = ((e.clientX - r.left) / r.width) * W;
    let best = pts[0];
    for (const p of pts) if (Math.abs(X(p.x) - mx) < Math.abs(X(best.x) - mx)) best = p;
    cross.setAttribute("x1", X(best.x)); cross.setAttribute("x2", X(best.x));
    hd.setAttribute("cx", X(best.x)); hd.setAttribute("cy", Y(best.y));
    svg.classList.add("hovering");
    tip.innerHTML = o.tip(best);
    tip.classList.add("show");
    const tx = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    tip.style.left = tx + "px";
    tip.style.top = e.clientY - tip.offsetHeight - 12 + "px";
  });
  hit.addEventListener("mouseleave", () => {
    tip.classList.remove("show");
    svg.classList.remove("hovering");
    cross.setAttribute("x1", -10); cross.setAttribute("x2", -10); hd.setAttribute("cx", -10);
  });
}

async function openListingHistory(l) {
  const dlg = $("#history-dialog");
  $("#history-title").textContent = [l.title, l.version].filter(Boolean).join(" ");
  const body = $("#history-body");
  body.innerHTML = `<p class="muted small">Loading…</p>`;
  dlg.showModal();
  const { prices } = await api(`cars/${l.car_id}/listings/${encodeURIComponent(l.id)}/history`);
  const first = prices[0], last = prices[prices.length - 1];
  const change = last && first ? last.price - first.price : 0;
  body.innerHTML = `
    <p class="muted small" style="margin:0 0 12px">${esc(l.source_name)} · listed since ${esc(fmtDate(l.first_seen, false))} · ${prices.length} price${prices.length === 1 ? "" : "s"} recorded
    ${change ? ` · <span style="color:var(${change < 0 ? "--good" : "--bad"})">${change < 0 ? "↓" : "↑"} ${esc(money(Math.abs(change), l.currency))}</span>` : ""}</p>
    <div id="listing-chart"></div>
    ${prices.length < 2 ? `<p class="muted small">No price changes yet. Every change is recorded from now on.</p>` : ""}
    <details class="table-toggle"><summary>Show as table</summary>
      <table class="data-table"><thead><tr><th>Date</th><th>Price</th></tr></thead>
      <tbody>${[...prices].reverse().map((p) => `<tr><td>${esc(fmtDate(p.ts))}</td><td>${esc(money(p.price, l.currency))}</td></tr>`).join("")}</tbody></table>
    </details>`;
  if (prices.length) {
    lineChart($("#listing-chart"), prices.map((p) => ({ x: p.ts, y: p.price })), {
      step: true, extendTo: Math.max(l.last_seen, last.ts), height: 220, fmt: (v) => money(v, l.currency),
      tip: (p) => `<b>${esc(fmtDate(p.x))}</b><br>${esc(money(p.y, l.currency))}`,
    });
  }
}

/* ------------------------------------------------------------------ car dialog */
function chip(label, on) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "chip" + (on ? " on" : "");
  b.textContent = label;
  return b;
}
function chipGroup(el, entries, selected, opts = {}) {
  el.innerHTML = "";
  for (const [value, label, title] of entries) {
    const b = chip(label, selected.includes(value));
    b.dataset.value = value;
    if (title) b.title = title;
    b.onclick = () => b.classList.toggle("on");
    el.appendChild(b);
  }
}
const picked = (el) => [...el.querySelectorAll(".chip.on")].map((b) => b.dataset.value);

function describeFilters(f = {}) {
  const st = S.state, out = [];
  if (f.year_from || f.year_to) out.push(f.year_from && f.year_to ? `${f.year_from}–${f.year_to}` : f.year_from ? `from ${f.year_from}` : `up to ${f.year_to}`);
  if (f.price_from || f.price_to) out.push(f.price_from && f.price_to ? `${eur(f.price_from)}–${eur(f.price_to)}` : f.price_from ? `from ${eur(f.price_from)}` : `up to ${eur(f.price_to)}`);
  if (f.km_to) out.push(`max ${nf.format(f.km_to)} km`);
  if (f.fuel?.length) out.push(f.fuel.map((x) => st.fuels[x]).join(", "));
  if (f.gear?.length) out.push(f.gear.map((x) => st.gears[x]).join(", "));
  if (f.keyword) out.push(`"${f.keyword}"`);
  return out.join(" · ");
}

function carBody(c) {
  return { make: c.make, model: c.model, label: c.label, countries: c.countries, sources: c.sources, filters: c.filters };
}

function openCarDialog(c) {
  if (needToken()) return;
  S.editing = c;
  const st = S.state, form = $("#car-form");
  form.reset();
  $("#form-error").textContent = "";
  $("#dialog-title").textContent = c ? "Edit search" : "Add a car";
  $("#delete-car").hidden = !c;
  const f = c?.filters || {};
  for (const k of ["make", "model", "label"]) form.elements[k].value = c?.[k] || "";
  for (const k of ["year_from", "year_to", "price_from", "price_to", "km_to", "keyword"]) form.elements[k].value = f[k] ?? "";
  chipGroup($("#form-countries"), Object.entries(st.countries).map(([k, v]) => [k, `${flag(k)} ${v}`]), c?.countries || ["NL", "BE", "DE"]);
  chipGroup($("#form-fuel"), Object.entries(st.fuels), f.fuel || []);
  chipGroup($("#form-gear"), Object.entries(st.gears), f.gear || []);

  const groups = $("#form-sources");
  groups.innerHTML = "";
  const byKind = {};
  for (const s of st.sources) (byKind[s.kind || ""] ||= []).push(s);
  const order = ["marketplace", "aggregator", "classic", "dealer", ""];
  const selected = c?.sources || st.sources.map((s) => s.key);
  for (const kind of order.filter((k) => byKind[k]).concat(Object.keys(byKind).filter((k) => !order.includes(k)))) {
    const g = document.createElement("div");
    g.className = "source-group";
    g.innerHTML = `<div class="kind"></div><div class="chips"></div>`;
    g.querySelector(".kind").textContent = KIND_LABEL[kind] || kind;
    chipGroup(g.querySelector(".chips"), byKind[kind].map((s) => [s.key, s.name, `${s.notes || ""}\nCountries: ${s.countries.join(", ")}`.trim()]), selected);
    groups.appendChild(g);
  }
  $("#filter-details").open = Object.keys(f).length > 0;
  $("#car-dialog").showModal();
  form.elements.make.focus();
}

$("#car-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target, el = form.elements;
  const num = (k) => (el[k].value === "" ? null : Number(el[k].value));
  const body = {
    make: el.make.value, model: el.model.value, label: el.label.value,
    countries: picked($("#form-countries")),
    sources: [...$("#form-sources").querySelectorAll(".chip.on")].map((b) => b.dataset.value),
    filters: {
      year_from: num("year_from"), year_to: num("year_to"), price_from: num("price_from"), price_to: num("price_to"),
      km_to: num("km_to"), keyword: el.keyword.value, fuel: picked($("#form-fuel")), gear: picked($("#form-gear")),
    },
  };
  if (!body.countries.length) return ($("#form-error").textContent = "Pick at least one country.");
  if (!body.sources.length) return ($("#form-error").textContent = "Pick at least one site.");
  try {
    $("#save-car").disabled = true;
    if (S.editing) {
      await api(`cars/${S.editing.id}`, { method: "PUT", body });
    } else {
      const r = await api("cars", { method: "POST", body });
      S.carId = r.id;
      localStorage.setItem("car", r.id);
    }
    $("#car-dialog").close();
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
  $("#car-dialog").close();
  S.carId = null;
  localStorage.removeItem("car");
  await refreshState();
  if (GH.on) toast("Saved. The car is removed.");
};

document.querySelectorAll("[data-close]").forEach((b) => (b.onclick = () => b.closest("dialog").close()));
document.querySelectorAll("dialog").forEach((d) => d.addEventListener("click", (e) => { if (e.target === d) d.close(); }));

/* ------------------------------------------------------------------ polling */
let pollTimer = null;
function schedulePoll(ms) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(refreshState, ms ?? (S.state?.refreshing ? (GH.on ? 20000 : 4000) : GH.on ? 60000 : 30000));
}

async function refreshState() {
  try {
    const prev = S.state;
    S.state = await api("state");
    const wasRefreshing = S.lastRefreshing;
    S.lastRefreshing = S.state.refreshing;
    renderTop();
    renderSidebar();
    const sig = (st) => JSON.stringify(st?.cars.find((c) => c.id === S.carId) || null);
    if (!prev || sig(prev) !== sig(S.state) || wasRefreshing !== S.state.refreshing) {
      const dialogOpen = document.querySelector("dialog[open]");
      if (!dialogOpen) renderMain();
      await loadCarData();
    } else if (!document.querySelector("dialog[open]") && car()) {
      renderSourceStatus(car());
    }
  } catch (e) {
    console.error(e);
    $("#updated").textContent = GH.on ? e.message : "Server not reachable";
    if (GH.on) toast(e.message);
  }
  schedulePoll();
}

refreshState();
setInterval(() => S.state && renderTop(), 30000);
