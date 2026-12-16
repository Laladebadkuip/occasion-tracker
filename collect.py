"""Scheduled collector for the GitHub-hosted version.

GitHub Actions runs this every 15 minutes. It reads the car list the dashboard saved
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
import vision
import sources

INTERVALS = {"15min": 900, "minute": 900, "hour": 3600, "day": 86400, "manual": None}
SOLD_VISIBLE_DAYS = 30
DEFAULT_CONFIG = {"interval": "hour", "cars": []}
SEARCH_KEYS = ("make", "model", "countries", "filters", "sources")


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
            # Adding a site must not mark existing ads sold if a different site is blocked.
            only_added = (all(old.get(k) == v[k] for k in SEARCH_KEYS if k != "sources")
                          and old.get("sources") and
                          set(json.loads(old["sources"]) or []) <= set(json.loads(v["sources"])))
            if not only_added:
                con.execute("UPDATE listings SET active=0 WHERE car_id=?", (cid,))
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
    vision.init(con)
    hist_dir = os.path.join(data_dir, "history")
    os.makedirs(hist_dir, exist_ok=True)
    keep = set()
    for car in state["cars"]:
        cid = car["id"]
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM listings WHERE car_id=? AND (active=1 OR last_seen>=?) ORDER BY first_seen DESC",
            (cid, cutoff))]
        photos = vision.cached(con)
        if classify.is_elise(car["make"], car["model"]):
            todo = [r for r in rows if r["active"] and r["id"] not in photos and classify.needs_photo_check(r)]
            if vision.check(con, todo):
                photos = vision.cached(con)
        for r in rows:
            r["source_name"] = names.get(r["source"], r["source"] or "")
            r["first_price_eur"] = server.to_eur(r["first_price"], r["currency"])
            r.update(classify.classify(car["make"], car["model"], r, photos.get(r["id"])))
            r["photo_checked"] = r["id"] in photos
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

    interval = INTERVALS.get(cfg["interval"], 3600)
    last = float(server.get_setting(con, "last_refresh", 0) or 0)
    due = interval is not None and time.time() - last >= interval - 60  # 1 min slack for cron jitter
    con.close()

    if args.force:
        print("Forced refresh")
        server.refresh_all(args.car, force_full=True)
    else:
        for cid in changed:   # new or edited cars get scanned right away
            print(f"Car {cid} is new or changed: full scan")
            server.refresh_all(cid, force_full=True)
        if due:
            print(f"Refresh due ({cfg['interval']})")
            server.refresh_all()
        elif not changed and not removed:
            print(f"Not due yet ({cfg['interval']}); nothing to do")
            if os.path.exists(os.path.join(args.data, "state.json")):
                return 0

    con = server.db()
    export(con, args.data, cfg)
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
