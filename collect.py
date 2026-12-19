"""Scheduled collector for the GitHub-hosted version.

GitHub Actions requests a check every 15 minutes. It reads the car list the dashboard saved
(config.json on the `data` branch), scrapes when a refresh is due, and writes static
JSON the dashboard reads: state.json and history/<car_id>.json.

    python collect.py --data ./data            # refresh if due
    python collect.py --data ./data --force    # refresh now (full scan)
"""
import argparse
import json
import os
import sys
import time

import classify
import server
import sources

INTERVALS = {"15min": 900, "minute": 900, "hour": 3600, "day": 86400, "manual": None}
SOLD_VISIBLE_DAYS = 30
DEFAULT_CONFIG = {"interval": "hour", "cars": []}
SEARCH_KEYS = ("make", "model", "countries", "filters", "sources")


def refresh_due(interval, last, now):
    """Use fixed hourly and quarter-hour slots so late starts don't shift later scans."""
    seconds = INTERVALS.get(interval, 3600)
    if seconds is None:
        return False
    if not last or last > now:
        return True
    if interval == "day":
        return now - last >= seconds
    return now // seconds > last // seconds


def load_config(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    else:
        cfg = dict(DEFAULT_CONFIG)
    cfg.setdefault("interval", "hour")
    cfg.setdefault("cars", [])
    return cfg


def sync_cars(con, cfg):
    """Make the database's car table match config.json. Returns (ids new or changed, any removed)."""
    changed = []
    wanted = {}
    for c in cfg["cars"]:
        try:
            vals = server.clean_car(c)
        except ValueError as e:
            print(f"Skipping car {c.get('id')}: {e}")
            continue
        wanted[int(c["id"])] = vals
    existing = {r["id"]: dict(r) for r in con.execute("SELECT * FROM cars")}
    removed = set(existing) - set(wanted)
    for cid in removed:
        for t in ("cars WHERE id", "listings WHERE car_id", "prices WHERE car_id",
                  "snapshots WHERE car_id", "car_sources WHERE car_id"):
            con.execute(f"DELETE FROM {t}=?", (cid,))
    for cid, v in wanted.items():
        old = existing.get(cid)
        if old is None:
            con.execute("""INSERT INTO cars(id,make,model,label,countries,filters,sources,created)
                           VALUES(?,?,?,?,?,?,?,?)""",
                        (cid, v["make"], v["model"], v["label"], v["countries"], v["filters"], v["sources"], time.time()))
            changed.append(cid)
            continue
        if any((old.get(k) or "") != (v[k] or "") for k in SEARCH_KEYS):
            # Expanding coverage or clearing filters is not evidence of a sale.
            if any((old[k] or "") != (v[k] or "") for k in ("make", "model")):
                con.execute("UPDATE listings SET active=0 WHERE car_id=?", (cid,))
                # Results under the old search cannot supersede a matching feed for the new one.
                con.execute("DELETE FROM car_sources WHERE car_id=?", (cid,))
            con.execute("UPDATE cars SET last_full=NULL WHERE id=?", (cid,))
            changed.append(cid)
        con.execute("UPDATE cars SET make=?,model=?,label=?,countries=?,filters=?,sources=? WHERE id=?",
                    (v["make"], v["model"], v["label"], v["countries"], v["filters"], v["sources"], cid))
    con.commit()
    return changed, bool(removed)


def export(con, data_dir, cfg):
    state = server.api_state(con)
    state["refreshing"] = False
    state["interval"] = cfg["interval"]
    state["generated"] = time.time()
    names = {k: m.NAME for k, m in sources.SOURCES.items()}
    cutoff = time.time() - SOLD_VISIBLE_DAYS * 86400
    state["listings"] = {}
    hist_dir = os.path.join(data_dir, "history")
    os.makedirs(hist_dir, exist_ok=True)
    keep = set()
    for car in state["cars"]:
        cid = car["id"]
        rows = [dict(r) for r in con.execute(
            """SELECT * FROM listings WHERE car_id=? AND (active=1 OR (last_seen>=? AND COALESCE(sale_state,'')!='sold')
               OR (auction=1 AND sale_state='sold' AND sale_at>=?)) ORDER BY first_seen DESC""",
            (cid, cutoff, time.time() - server.RESULT_DAYS * 86400))]
        for r in rows:
            r["source_name"] = names.get(r["source"], r["source"] or "")
            r["first_price_eur"] = server.to_eur(r["first_price"], r["currency"])
            server.annotate_listing(car, r)
        server.complete_matches(rows)
        car["series_list"] = classify.series_list(car["make"], car["model"])
        state["listings"][str(cid)] = rows
        ids = {r["id"] for r in rows}
        snaps = [dict(r) for r in con.execute(
            "SELECT ts,count,avg,median,min,max FROM snapshots WHERE car_id=? ORDER BY ts", (cid,))]
        prices = {}
        for r in con.execute("SELECT listing_id,ts,price FROM prices WHERE car_id=? ORDER BY ts", (cid,)):
            if r["listing_id"] in ids:
                prices.setdefault(r["listing_id"], []).append({"ts": r["ts"], "price": r["price"]})
        _write(os.path.join(hist_dir, f"{cid}.json"), {"snapshots": snaps, "prices": prices})
        keep.add(f"{cid}.json")
    for name in os.listdir(hist_dir):
        if name not in keep:
            os.remove(os.path.join(hist_dir, name))
    _write(os.path.join(data_dir, "state.json"), state)


def _write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--force", action="store_true", help="refresh now with a full scan")
    ap.add_argument("--on-deploy", action="store_true", help="full scan after code changes unless manual")
    ap.add_argument("--car", type=int, help="only refresh this car")
    args = ap.parse_args(argv)

    os.makedirs(args.data, exist_ok=True)
    cfg_path = os.path.join(args.data, "config.json")
    cfg = load_config(cfg_path)
    if not os.path.exists(cfg_path):
        _write(cfg_path, cfg)
    server.DB_PATH = os.path.join(args.data, "tracker.db")
    server.init_db()
    con = server.db()
    changed, removed = sync_cars(con, cfg)

    last = float(server.get_setting(con, "last_refresh", 0) or 0)
    due = refresh_due(cfg["interval"], last, time.time())
    has_cars = con.execute("SELECT 1 FROM cars LIMIT 1").fetchone() is not None
    con.close()

    if has_cars and (args.force or (args.on_deploy and cfg["interval"] != "manual")):
        print("Forced refresh")
        server.refresh_all(args.car, force_full=True)
    elif due and has_cars:
        # sync_cars cleared last_full on changed cars. One pass covers them too.
        print(f"Refresh due ({cfg['interval']})")
        server.refresh_all(force_full=INTERVALS.get(cfg["interval"], 3600) >= 3600)
    else:
        for cid in changed:   # new or edited cars get scanned right away
            print(f"Car {cid} is new or changed: full scan")
            server.refresh_all(cid, force_full=True)
        if not changed and not removed:
            print(f"Not due yet ({cfg['interval']}); nothing to do")
            if os.path.exists(os.path.join(args.data, "state.json")):
                return 0

    con = server.db()
    export(con, args.data, cfg)
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
