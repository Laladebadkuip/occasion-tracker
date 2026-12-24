"""Occasion Tracker: a private dashboard for used car listings.

Run:  python3 server.py      then open http://localhost:8642
"""
import json
import os
import sqlite3
import statistics
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import classify  # noqa: E402
import exterior  # noqa: E402
from matching import complete_matches  # noqa: E402
import vehicle_specs  # noqa: E402
import elise_text  # noqa: E402
import sources  # noqa: E402
from sources.autowereld import photo_url as autowereld_photo  # noqa: E402
import supplement  # noqa: E402
from sources.base import FetchError, classify_error  # noqa: E402

DB_PATH = os.environ.get("OT_DB", os.path.join(HERE, "tracker.db"))
PORT = int(os.environ.get("OT_PORT", "8642"))
INTERVALS = {"minute": 60, "hour": 3600, "day": 86400, "manual": None}
FULL_SCAN_EVERY = 3600       # deep scan (all pages) at most hourly, even on the 1-minute setting
QUICK_PAGES = 1              # frequent refreshes only check the newest page per source
FULL_PAGES = 20
STALE_AFTER = 2 * 86400      # if a scan was capped, mark a listing sold once unseen this long

# Approximate fixed exchange rates to EUR, only used for stats and the "≈ €" hint on cards.
TO_EUR = {"EUR": 1.0, "GBP": 1.17, "CHF": 1.06, "USD": 0.92, "SEK": 0.087, "DKK": 0.134,
          "PLN": 0.224, "HUF": 0.00273, "RON": 0.187, "BGN": 0.5113}
RESULTS_EVERY = 20 * 3600    # past auction results rarely change, so read the whole last year about once a day
RESULT_DAYS = 365

FUELS = {"B": "Petrol", "D": "Diesel", "E": "Electric", "2": "Hybrid (petrol)", "3": "Hybrid (diesel)", "L": "LPG"}
GEARS = {"A": "Automatic", "M": "Manual", "S": "Semi-automatic"}

_running = threading.Event()
_run_lock = threading.Lock()


def to_eur(price, currency):
    if price is None:
        return None
    return round(price * TO_EUR.get((currency or "EUR").upper(), 1.0))


def db():
    con = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def _add_column(con, table, col, decl):
    cols = [r["name"] for r in con.execute(f"PRAGMA table_info({table})")]
    if col not in cols:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS cars (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        make TEXT NOT NULL, model TEXT, label TEXT,
        countries TEXT, filters TEXT, custom_url TEXT,
        created REAL, last_run REAL, last_full REAL, last_error TEXT, total_results INTEGER);
    CREATE TABLE IF NOT EXISTS car_sources (
        car_id INTEGER, source TEXT, last_run REAL, last_error TEXT, count INTEGER, total INTEGER,
        PRIMARY KEY (car_id, source));
    CREATE TABLE IF NOT EXISTS listings (
        car_id INTEGER, id TEXT, url TEXT, title TEXT, version TEXT,
        price INTEGER, first_price INTEGER, mileage INTEGER, year INTEGER,
        fuel TEXT, gear TEXT, power TEXT, image TEXT, country TEXT, city TEXT, seller TEXT,
        first_seen REAL, last_seen REAL, active INTEGER DEFAULT 1,
        PRIMARY KEY (car_id, id));
    CREATE TABLE IF NOT EXISTS prices (car_id INTEGER, listing_id TEXT, ts REAL, price INTEGER);
    CREATE TABLE IF NOT EXISTS snapshots (
        car_id INTEGER, ts REAL, count INTEGER, avg INTEGER, median INTEGER, min INTEGER, max INTEGER);
    CREATE INDEX IF NOT EXISTS ix_prices ON prices(car_id, listing_id, ts);
    CREATE INDEX IF NOT EXISTS ix_snap ON snapshots(car_id, ts);
    """)
    _add_column(con, "cars", "sources", "TEXT")
    _add_column(con, "car_sources", "state", "TEXT")
    _add_column(con, "car_sources", "via", "TEXT")
    _add_column(con, "listings", "source", "TEXT")
    _add_column(con, "listings", "currency", "TEXT DEFAULT 'EUR'")
    _add_column(con, "listings", "price_eur", "INTEGER")
    _add_column(con, "listings", "listed_at", "REAL")
    _add_column(con, "listings", "series_hint", "TEXT")
    _add_column(con, "listings", "series_checked", "REAL")
    _add_column(con, "listings", "specs_checked", "REAL")
    if "color_rank" not in {r["name"] for r in con.execute("PRAGMA table_info(listings)")}:
        con.execute("ALTER TABLE listings ADD COLUMN color_rank INTEGER DEFAULT 0")
        # Revisit old tags once, even if an older parser checked the page recently.
        con.execute("UPDATE listings SET specs_checked=NULL")
    for key, decl in (("detail_bhp", "INTEGER"), ("drive", "TEXT"), ("color", "TEXT"),
                      ("color_estimated", "INTEGER DEFAULT 0"), ("color_checked", "REAL"),
                      ("skip_estimate", "INTEGER DEFAULT 0")):
        _add_column(con, "listings", key, decl)
    _add_column(con, "car_sources", "results_at", "REAL")
    for key, decl in (("auction", "INTEGER DEFAULT 0"), ("sale_state", "TEXT"), ("sale_at", "REAL"),
                      ("price_type", "TEXT"), ("estimate", "TEXT")):
        _add_column(con, "listings", key, decl)
    if not get_setting(con, "auctions_tagged"):
        # Ads saved before the auction tag named the sale type in their version.
        con.execute("""UPDATE listings SET auction=1, sale_state='live',
                       price_type=CASE WHEN version LIKE 'Auction (estimate)%' THEN 'estimate' ELSE 'bid' END
                       WHERE version LIKE 'Auction%' OR url LIKE '%/auctions/%'""")
        set_setting(con, "auctions_tagged", 1)
    if not get_setting(con, "named_paint_checked"):
        # Recheck old silver/gray classifications and ambiguous finishes once.
        con.execute("""UPDATE listings SET specs_checked=NULL WHERE active=1 AND
                       (color IN ('Silver','Gray') OR COALESCE(color,'')='')""")
        set_setting(con, "named_paint_checked", 1)
    if not get_setting(con, "exige_power_checked"):
        # An Exige's own name used to count as a modification. The next scan sets real ones again.
        con.execute("""UPDATE listings SET skip_estimate=0 WHERE car_id IN
                       (SELECT id FROM cars WHERE lower(make)='lotus' AND lower(model)='exige')""")
        set_setting(con, "exige_power_checked", 1)
    if not get_setting(con, "localized_paint_checked"):
        con.execute("""UPDATE listings SET specs_checked=NULL WHERE active=1 AND
                       (color_estimated=1 OR COALESCE(color,'')='' OR color_rank<=?)""", (exterior.TITLE,))
        set_setting(con, "localized_paint_checked", 1)
    if not get_setting(con, "stored_text_paint_checked"):
        # Read the title and version already stored for ads without a color, with the same rules as a scan.
        for cid, lid, title, version in con.execute(
                "SELECT car_id, id, title, version FROM listings WHERE COALESCE(color,'')='' AND color_rank=0").fetchall():
            color = exterior.color_from_text({"title": title or "", "version": version or ""})
            if color:
                con.execute("""UPDATE listings SET color=?, color_estimated=1, color_rank=?
                               WHERE car_id=? AND id=? AND COALESCE(color,'')='' AND color_rank=0""",
                            (color, exterior.TITLE, cid, lid))
        set_setting(con, "stored_text_paint_checked", 1)
    con.commit()
    con.close()


def get_setting(con, key, default=None):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(con, key, value):
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)))
    con.commit()


def car_dict(row):
    d = dict(row)
    # View preferences from earlier versions must never limit a scheduled scan.
    d.update(countries=list(sources.COUNTRY_NAMES), filters={}, sources=list(sources.SOURCES), custom_url=None)
    d["name"] = d["label"] or " ".join(x for x in [d["make"], d["model"]] if x)
    return d


# ---------------------------------------------------------------- scraping

def market(con, cid):
    """(sorted asking prices in EUR, number of cars on offer). Bids and estimates are not asking prices."""
    rows = con.execute("SELECT price_eur, auction FROM listings WHERE car_id=? AND active=1", (cid,)).fetchall()
    prices = sorted(r["price_eur"] for r in rows if r["price_eur"] and not r["auction"])
    return prices, len(prices) + sum(bool(r["auction"]) for r in rows)


def active_sources(car):
    """[(module, countries)] for each enabled source covering at least one enabled country."""
    out = []
    for key in car["sources"]:
        mod = sources.SOURCES.get(key)
        if not mod:
            continue
        cs = [c for c in car["countries"] if c in mod.COUNTRIES]
        if cs:
            out.append((mod, cs))
    return out


def _run_source(mod, car, countries, full, results=False):
    try:
        res = mod.search(dict(car, results=results), countries, FULL_PAGES if full else QUICK_PAGES)
        # An auction lot may have no bid, or an undisclosed result. Other ads need a price.
        items = sources.apply_filters(car, [l for l in res.listings if l.get("price") or l.get("auction")])
        return mod.KEY, items, res.total, bool(res.complete), None, None, res.unavailable_countries
    except FetchError as e:
        return mod.KEY, None, None, False, str(e), classify_error(e), ()
    except Exception as e:
        traceback.print_exc()
        return mod.KEY, None, None, False, f"Unexpected error: {e.__class__.__name__}: {e}", "broken", ()


def annotate_listing(car, row):
    """Add the same filter data to the hosted snapshot and the local API."""
    if row.get("source") == "autowereld":
        row["image"] = autowereld_photo(row.get("image"))
    row.update(classify.classify(car["make"], car["model"], row))
    known = dict(row, make=car["make"], model=car["model"])
    values = vehicle_specs.specs(known)
    detail = vehicle_specs.believable(known, row.pop("detail_bhp", None))
    skip = row.get("skip_estimate", False)
    if values["bhp_estimated"] or values["bhp"] is None:
        if detail or skip:
            values.update(bhp=detail, bhp_estimated=False)
    row.update(values)
    row.pop("specs_checked", None)
    row.pop("color_checked", None)
    row["color"] = row.get("color") or ""
    row["color_estimated"] = bool(row.get("color_estimated"))
    if not row.get("auction"):
        for key in ("auction", "sale_state", "sale_at", "price_type", "estimate"):
            row.pop(key, None)


def _listing_paint(it, row, image_changed):
    """Keep stronger evidence for the same ad through price, title and photo edits."""
    color = exterior.explicit_paint(it["color"]) if "color" in it else exterior.color_from_text(it)
    rank = it.get("color_rank", exterior.FEED if it.get("color") else exterior.TITLE)
    if type(rank) is not int or not exterior.TITLE <= rank <= exterior.FEED:
        rank = exterior.TITLE
    same = row and row["url"] == it["url"] and row["year"] == it["year"]
    if same and row["color_rank"] == exterior.TITLE and (
            row["title"] != it["title"] or row["version"] != it["version"]):
        same = False
    # An empty tagged field represents a stated multi-color finish.
    if (color or ("color" in it and rank >= exterior.FEED)) and (not same or rank >= row["color_rank"]):
        return color, rank, int(rank == exterior.TITLE), None
    if same and not (image_changed and not row["color_rank"] and row["color_estimated"]):
        return row["color"], row["color_rank"], row["color_estimated"], None if image_changed else row["color_checked"]
    return None, 0, 0, None


def _store(con, cid, src, items, now, watch=None):
    for it in items:
        cur = (it.get("currency") or "EUR").upper()
        eur = to_eur(it["price"], cur)
        row = con.execute("SELECT * FROM listings WHERE car_id=? AND id=?",
                          (cid, it["id"])).fetchone()
        if row is not None and row["last_seen"] > now:
            # A watch edit can deactivate all rows. Recheck the newer listing
            # against the current filters without rolling its price or date back.
            if (watch and not row["active"] and row["source"] == src
                    and row["country"] in watch["countries"] and sources.apply_filters(watch, [row])):
                con.execute("UPDATE listings SET active=1 WHERE car_id=? AND id=?", (cid, it["id"]))
            continue
        if row is not None and row["url"] == it["url"] and row["title"] == it["title"]:
            # Quick scans read no advert details: keep what an earlier full scan stored.
            for k in ("mileage", "year", "fuel", "gear"):
                if row[k] not in (None, "") and (it[k] in (None, "") or k == "mileage" and it.get("mileage_from_title")):
                    it[k] = row[k]
        changed = row is None or any(row[k] != it[k] for k in ("url", "title", "version", "year", "power"))
        if row is None:
            con.execute("""INSERT INTO listings(car_id,id,url,title,version,price,first_price,mileage,year,fuel,gear,
                           power,image,country,city,seller,first_seen,last_seen,active,source,currency,price_eur,listed_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?)""",
                        (cid, it["id"], it["url"], it["title"], it["version"], it["price"], it["price"], it["mileage"],
                         it["year"], it["fuel"], it["gear"], it["power"], it["image"], it["country"], it["city"],
                         it["seller"], now, now, src, cur, eur, it.get("listed_at")))
            if it["price"]:
                con.execute("INSERT INTO prices VALUES(?,?,?,?)", (cid, it["id"], now, it["price"]))
        else:
            if it["price"] and row["price"] != it["price"]:
                con.execute("INSERT INTO prices VALUES(?,?,?,?)", (cid, it["id"], now, it["price"]))
            if changed:
                con.execute("UPDATE listings SET series_hint=NULL, series_checked=NULL, specs_checked=NULL WHERE car_id=? AND id=?",
                            (cid, it["id"]))
            con.execute("""UPDATE listings SET url=?,title=?,version=?,price=?,first_price=COALESCE(first_price,?),
                           mileage=?,year=?,fuel=?,gear=?,power=?,
                           image=COALESCE(?,image),country=?,city=?,seller=?,last_seen=?,active=1,source=?,currency=?,
                           price_eur=?, listed_at=COALESCE(listed_at, ?) WHERE car_id=? AND id=?""",
                        (it["url"], it["title"], it["version"], it["price"], it["price"], it["mileage"], it["year"], it["fuel"],
                         it["gear"], it["power"], it["image"], it["country"], it["city"], it["seller"], now, src, cur,
                         eur, it.get("listed_at"), cid, it["id"]))

        if it.get("auction") or (row is not None and row["auction"]):
            # A past result is stored like any other ad, but it is not for sale.
            con.execute("""UPDATE listings SET auction=?,sale_state=?,sale_at=?,price_type=?,estimate=?,active=?
                           WHERE car_id=? AND id=?""",
                        (it.get("auction", 0), it.get("sale_state"), it.get("sale_at"), it.get("price_type"),
                         it.get("estimate"), int(it.get("sale_state") != "sold"), cid, it["id"]))
        image_changed = row is not None and it.get("image") and row["image"] != it["image"]
        paint = _listing_paint(it, row, image_changed)
        if changed or image_changed or paint[1] or it.get("detail_bhp") or it.get("drive") or it.get("skip_estimate"):
            con.execute("""UPDATE listings SET detail_bhp=?,drive=?,skip_estimate=?,color=?,
                        color_rank=?,color_estimated=?,color_checked=? WHERE car_id=? AND id=?""",
                        (it.get("detail_bhp") or (None if changed else row["detail_bhp"]),
                         it.get("drive") or (None if changed else row["drive"]),
                         it.get("skip_estimate") or (0 if changed else row["skip_estimate"]),
                         *paint, cid, it["id"]))


def refresh_car(con, car, full):
    cid = car["id"]
    jobs = active_sources(car)
    now = time.time()
    feed = supplement.read(os.path.dirname(DB_PATH), car, now)
    enabled = {m.KEY for m, _ in jobs}
    # A source with EVERY is searched that seldom, forced scans included, and only on full scans, which read advert
    # details. Only success counts: a failed or never made search runs on the next full scan.
    succeeded = dict(con.execute("SELECT source, last_run FROM car_sources WHERE car_id=? AND last_error IS NULL",
                                 (cid,)).fetchall())
    waiting = {m.KEY for m, _ in jobs
               if getattr(m, "EVERY", 0) and (not full or now - (succeeded.get(m.KEY) or 0) < m.EVERY)}
    # A cached fallback must never suppress a scheduled full search.
    remote = [(m, cs) for m, cs in jobs if m.KEY not in waiting and (full or m.KEY not in feed)]
    checked = dict(con.execute("SELECT source, results_at FROM car_sources WHERE car_id=?", (cid,)).fetchall())
    due = {m.KEY for m, _ in remote if full and now - (checked.get(m.KEY) or 0) >= RESULTS_EVERY}
    results = []
    if remote:
        with ThreadPoolExecutor(max_workers=min(8, len(remote))) as ex:
            results = list(ex.map(lambda j: _run_source(j[0], car, j[1], full, j[0].KEY in due), remote))
    live_success = any(not result[4] for result in results)
    # A successful direct scan supersedes the snapshot, including on later
    # quick scans. Never resurrect an advert absent from a newer full scan.
    for key, _, _, _, error, _, _ in results:
        if not error:
            feed.pop(key, None)
    results = [r for r in results if r[0] not in feed]
    # When direct access fails, attribute explicit mobile.de offers without
    # duplicating the AutoUncle ID or overwriting newer prices with cached ones.
    syndicated = []
    failed_mobile = any(r[0] == "mobilede" and r[4] for r in results)
    if "mobilede" in enabled and ("mobilede" in feed or failed_mobile):
        cached = {r["id"] for r in feed.get("mobilede", (0, []))[1]}
        for key, items, *_ in results:
            if key == "autouncle" and items:
                syndicated = [r for r in items if r.get("publisher") == "mobilede" or r["id"] in cached]
                items[:] = [r for r in items if r not in syndicated]
        if syndicated:
            results = [r for r in results if r[0] != "mobilede"]
            feed.setdefault("mobilede", (now, [], "AutoUncle"))
            _store(con, cid, "mobilede", syndicated, now)
    for key, (at, items, _) in feed.items():
        if key not in enabled:
            continue
        if key != "mobilede" and con.execute(
                "SELECT 1 FROM car_sources WHERE car_id=? AND source=? AND last_error IS NULL AND last_run>?",
                (cid, key, at)).fetchone():
            continue
        results.append((key, items, None, False, None, None, ()))
    for key, items, total, complete, err, err_state, unavailable in results:
        observed = feed[key][0] if key in feed else now
        via = ("AutoUncle" if key == "mobilede" else feed[key][2]) if key in feed else None
        if err:
            con.execute("""INSERT INTO car_sources(car_id,source,last_run,last_error,state) VALUES(?,?,?,?,?)
                           ON CONFLICT(car_id,source) DO UPDATE SET last_run=excluded.last_run,
                           last_error=excluded.last_error, state=excluded.state, via=NULL""", (cid, key, now, err, err_state))
            continue
        _store(con, cid, key, items, observed, watch=car if key in feed else None)
        if full:  # only sources whose scan succeeded may retire listings
            cutoff = observed if complete else observed - STALE_AFTER
            sql = "UPDATE listings SET active=0 WHERE car_id=? AND source=? AND last_seen<?"
            if unavailable:
                print(f"{key}: preserving stock in unavailable countries {', '.join(unavailable)}")
                sql += " AND country NOT IN (" + ",".join("?" for _ in unavailable) + ")"
            con.execute(sql, (cid, key, cutoff, *unavailable))
        cnt = con.execute("SELECT COUNT(*) FROM listings WHERE car_id=? AND source=? AND active=1",
                          (cid, key)).fetchone()[0]
        con.execute("""INSERT INTO car_sources(car_id,source,last_run,last_error,count,total,state,via) VALUES(?,?,?,NULL,?,?,?,?)
                       ON CONFLICT(car_id,source) DO UPDATE SET last_run=excluded.last_run, last_error=NULL,
                       count=excluded.count, total=excluded.total,
                       state=excluded.state,via=excluded.via""", (cid, key, observed, cnt, total, "ok" if cnt else "empty", via))
        if key in due and key not in feed:
            con.execute("UPDATE car_sources SET results_at=? WHERE car_id=? AND source=?", (now, cid, key))
    if full and live_success:
        prices, offered = market(con, cid)
        if prices:
            con.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)",
                        (cid, now, offered, round(statistics.mean(prices)), round(statistics.median(prices)),
                         min(prices), max(prices)))
        con.execute("UPDATE cars SET last_full=? WHERE id=?", (now, cid))
    con.execute("UPDATE cars SET last_run=? WHERE id=?", (now, cid))
    con.commit()
    if live_success and full:
        supplement.apply_paint(con, cid, os.path.dirname(DB_PATH), now)
        if classify.is_elise(car["make"], car["model"]) or classify.is_exige(car["make"], car["model"]):
            elise_text.refresh_hints(con, cid)
        exterior.refresh_photos(con, cid)
    # Nothing to search because every source is waiting its turn is not a failed refresh.
    return live_success or bool(waiting) and not remote


def refresh_all(car_id=None, force_full=False):
    with _run_lock:   # queue behind any refresh already in progress
        _running.set()
        started = time.time()
        con = None
        try:
            con = db()
            rows = con.execute("SELECT * FROM cars" + (" WHERE id=?" if car_id else ""),
                               (car_id,) if car_id else ()).fetchall()
            observed = False
            for row in rows:
                car = car_dict(row)
                full = force_full or not car["last_full"] or time.time() - car["last_full"] >= FULL_SCAN_EVERY
                observed |= refresh_car(con, car, full)
            if rows and not observed:
                raise RuntimeError("All live sources failed. Preserving the previous successful refresh.")
            if observed and not car_id:
                set_setting(con, "last_refresh", started)
        finally:
            if con is not None:
                con.close()
            _running.clear()


def refresh_async(car_id=None, full=False):
    threading.Thread(target=refresh_all, args=(car_id, full), daemon=True).start()


def scheduler():
    while True:
        time.sleep(5)
        try:
            con = db()
            interval = INTERVALS.get(get_setting(con, "interval", "hour"))
            last = float(get_setting(con, "last_refresh", 0) or 0)
            con.close()
            if interval and time.time() - last >= interval and not _running.is_set():
                refresh_all()
        except Exception:
            traceback.print_exc()


# ---------------------------------------------------------------- API

def short_message(text, limit=60):
    text = " ".join((text or "").replace("Try again later.", "").replace("The tracker needs an update.", "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def source_state(covered, r, past=0):
    """(state, message) for one source of a car, from its car_sources row."""
    if not covered:
        return "off", "Not available in the selected countries"
    if not r or r.get("last_run") is None:
        return None, "Waiting for the first check"
    err = r.get("last_error")
    if err:
        st = r.get("state") or classify_error(err)
        return st, short_message(err)
    st = r.get("state") or ("ok" if r.get("count") else "empty")
    if st == "empty" and past:
        return st, f"No lots now, {past} past result{'s' if past > 1 else ''}"
    return st, (f"{r['count']} found" if st == "ok" else "No matching cars")


def car_payload(con, row):
    c = car_dict(row)
    prices, c["active"] = market(con, c["id"])
    c["median_price"] = round(statistics.median(prices)) if prices else None
    c["min_price"] = prices[0] if prices else None
    status = []
    rows = {r["source"]: dict(r) for r in con.execute("SELECT * FROM car_sources WHERE car_id=?", (c["id"],))}
    covered = {m.KEY for m, _ in active_sources(c)}
    past = dict(con.execute("""SELECT source, COUNT(*) FROM listings WHERE car_id=? AND auction=1 AND sale_state='sold'
                               AND sale_at>=? GROUP BY source""", (c["id"], time.time() - RESULT_DAYS * 86400)).fetchall())
    for key in c["sources"]:
        mod = sources.SOURCES[key]
        r = rows.get(key, {})
        state, message = source_state(key in covered, r, past.get(key, 0))
        status.append({"key": key, "name": mod.NAME, "via": r.get("via"), "covered": key in covered, "last_run": r.get("last_run"),
                       "error": r.get("last_error"), "count": r.get("count"), "past": past.get(key, 0),
                       "state": state, "message": message,
                       "previously_ok": r.get("count") is not None})
    c["source_status"] = status
    c["series_list"] = classify.series_list(c["make"], c["model"])
    summary = {"ok": 0, "empty": 0, "blocked": 0, "broken": 0}
    for s in status:
        if s["state"] in summary:
            summary[s["state"]] += 1
    c["status_summary"] = summary
    covered_status = [s for s in status if s["covered"] and s["state"] is not None]
    failed = [s for s in covered_status if s["state"] in ("blocked", "broken")]
    c["has_error"] = bool((covered_status and len(failed) == len(covered_status))
                          or any(s["state"] == "broken" and s["previously_ok"] for s in covered_status))
    c.pop("custom_url", None)
    return c


def api_state(con):
    return {
        "interval": get_setting(con, "interval", "hour"),
        "last_refresh": float(get_setting(con, "last_refresh", 0) or 0) or None,
        "refreshing": _running.is_set(),
        "cars": [car_payload(con, r) for r in con.execute("SELECT * FROM cars ORDER BY created")],
        "countries": sources.COUNTRY_NAMES,
        "sources": sources.describe(),
        "fuels": FUELS,
        "gears": GEARS,
        "rates": TO_EUR,
    }


def clean_car(body):
    make = (body.get("make") or "").strip()
    if not make:
        raise ValueError("Make is required")
    return {"make": make, "model": (body.get("model") or "").strip(), "label": (body.get("label") or "").strip(),
            "countries": json.dumps(list(sources.COUNTRY_NAMES)), "filters": "{}", "sources": json.dumps(list(sources.SOURCES))}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=os.path.join(HERE, "static"), **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def route(self, method):
        u = urlsplit(self.path)
        parts = [p for p in u.path.split("/") if p]
        if not parts or parts[0] != "api":
            return False
        con = db()
        try:
            self.handle_api(method, parts[1:], parse_qs(u.query), con)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)
        finally:
            con.close()
        return True

    def handle_api(self, method, p, q, con):
        if p == ["state"] and method == "GET":
            return self.send_json(api_state(con))
        if p == ["sources"] and method == "GET":
            return self.send_json({"sources": sources.describe(), "countries": sources.COUNTRY_NAMES})
        if p == ["settings"] and method == "PUT":
            b = self.body()
            if b.get("interval") in INTERVALS:
                set_setting(con, "interval", b["interval"])
            return self.send_json(api_state(con))
        if p == ["refresh"] and method == "POST":
            b = self.body()
            refresh_async(b.get("car_id"), bool(b.get("full")))
            return self.send_json({"ok": True})
        if p == ["cars"] and method == "POST":
            v = clean_car(self.body())
            cur = con.execute("""INSERT INTO cars(make,model,label,countries,filters,sources,created)
                                 VALUES(?,?,?,?,?,?,?)""",
                              (v["make"], v["model"], v["label"], v["countries"], v["filters"], v["sources"], time.time()))
            con.commit()
            refresh_async(cur.lastrowid, True)
            return self.send_json({"id": cur.lastrowid})
        if len(p) >= 2 and p[0] == "cars":
            cid = int(p[1])
            old = con.execute("SELECT * FROM cars WHERE id=?", (cid,)).fetchone()
            if not old:
                return self.send_json({"error": "Car not found"}, 404)
            if len(p) == 2 and method == "GET":
                return self.send_json(car_payload(con, old))
            if len(p) == 2 and method == "PUT":
                v = clean_car(self.body())
                con.execute("UPDATE cars SET make=?,model=?,label=?,countries=?,filters=?,sources=? WHERE id=?",
                            (v["make"], v["model"], v["label"], v["countries"], v["filters"], v["sources"], cid))
                changed = (old["make"], old["model"] or "") != (v["make"], v["model"])
                if changed:  # re-check everything against the new search
                    con.execute("UPDATE listings SET active=0 WHERE car_id=?", (cid,))
                    con.execute("DELETE FROM car_sources WHERE car_id=?", (cid,))
                    con.execute("UPDATE cars SET last_full=NULL WHERE id=?", (cid,))
                con.commit()
                if changed:
                    refresh_async(cid, True)
                return self.send_json({"ok": True, "refreshing": changed})
            if len(p) == 2 and method == "DELETE":
                for t in ("cars WHERE id", "listings WHERE car_id", "prices WHERE car_id",
                          "snapshots WHERE car_id", "car_sources WHERE car_id"):
                    con.execute(f"DELETE FROM {t}=?", (cid,))
                con.commit()
                return self.send_json({"ok": True})
            if p[2:] == ["listings"]:
                show = (q.get("show") or ["active"])[0]
                sql = """SELECT l.*, (SELECT price FROM prices
                         WHERE car_id=l.car_id AND listing_id=l.id
                         ORDER BY ts DESC, rowid DESC LIMIT 1 OFFSET 1) AS previous_price
                         FROM listings l WHERE l.car_id=?""" + (" AND active=1" if show == "active" else "")
                rows = [dict(r) for r in con.execute(sql + " ORDER BY first_seen DESC", (cid,))]
                names = {k: m.NAME for k, m in sources.SOURCES.items()}
                car = con.execute("SELECT make, model FROM cars WHERE id=?", (cid,)).fetchone()
                for r in rows:
                    r["source_name"] = names.get(r["source"], r["source"] or "")
                    r["first_price_eur"] = to_eur(r["first_price"], r["currency"])
                    if car:
                        annotate_listing(car, r)
                complete_matches(rows)
                return self.send_json({"listings": rows})
            if p[2:] == ["history"]:
                snaps = [dict(r) for r in con.execute(
                    "SELECT ts,count,avg,median,min,max FROM snapshots WHERE car_id=? ORDER BY ts", (cid,))]
                return self.send_json({"snapshots": snaps})
            if len(p) == 5 and p[2] == "listings" and p[4] == "history":
                lid = p[3]
                from urllib.parse import unquote
                lid = unquote(lid)
                rows = [dict(r) for r in con.execute(
                    "SELECT ts,price FROM prices WHERE car_id=? AND listing_id=? ORDER BY ts", (cid, lid))]
                return self.send_json({"prices": rows})
        self.send_json({"error": "Not found"}, 404)

    def do_GET(self):
        if not self.route("GET"):
            super().do_GET()

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")


def make_server(port=PORT):
    init_db()
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    srv = make_server()
    from sources import base
    if base._session is None:
        print("Tip: run `pip install curl_cffi` so sites are less likely to block requests.")
    print("Sources:", ", ".join(m.NAME for m in sources.SOURCES.values()))
    threading.Thread(target=scheduler, daemon=True).start()
    print(f"Occasion Tracker running at http://localhost:{PORT}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
