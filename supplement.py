"""Build a small, public Elise and Exige inventory file for the scheduled collector."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

import classify
import elise_text
import exterior
import sources
from sources import autouncle, carandclassic, classicdriver, lotusforsale, mobilede
from sources.base import FetchError, apply_filters, make_listing

FILE = "supplement.json"
PAINT = "paint"
PAINT_SOURCES = {"carandclassic", "classicdriver", "autowereld", "autouncle", "mobilede"}
MAX_AGE = 36 * 3600
MODULES = (carandclassic, classicdriver, lotusforsale, mobilede)
FIELDS = set(make_listing("", "", "", "", 0))
HOSTS = {
    "classicdriver": "www.classicdriver.com",
    "carandclassic": "www.carandclassic.com",
    "lotusforsale": "www.lotusforsale.com",
    "mobilede": "www.autouncle.de",
}


def is_elise_or_exige(car):
    """True for a saved Lotus Elise or Lotus Exige, the only cars this feed covers."""
    return any(known(car["make"], car.get("model")) for known in (classify.is_elise, classify.is_exige))


def same_model(entry, car):
    """A saved car can be edited. Entries written before the Exige support are all Elise."""
    return entry.get("model", "elise") == car["model"].lower()


def scope(car, mod):
    supported = ["DE"] if mod == mobilede else mod.COUNTRIES
    return sorted(set(car["countries"]).intersection(supported))


def valid(item, key, countries):
    if not isinstance(item, dict) or not FIELDS <= item.keys():
        return False
    try:
        url = urlsplit(item["url"])
        if url.scheme != "https" or url.netloc != HOSTS[key] or item["country"] not in countries:
            return False
        if key == "mobilede":
            if (item.get("publisher") != key or item["country"] != "DE"
                    or not item["id"].startswith("autouncle:de-") or item["source"] != "autouncle"):
                return False
        elif not item["id"].startswith(key + ":") or item["source"] != key:
            return False
        return (type(item["price"]) is int and item["price"] > 0
                and all(isinstance(item[k], str) for k in ("title", "version", "fuel", "gear", "currency"))
                and all(item[k] is None or type(item[k]) is int for k in ("mileage", "year"))
                and (not item["image"] or urlsplit(item["image"]).scheme in ("https", "http")))
    except (ValueError, AttributeError, TypeError):
        return False


def inventory(mod, countries, wanted):
    # Collect the full inventory independently of the visible listings.
    car = {"make": "Lotus", "model": wanted["model"], "filters": {}}
    if mod == mobilede:
        result = autouncle.search(car, ["DE"], 10)
        rows = [r for r in result.listings if r.get("publisher") == mod.KEY]
        # Every complete Elise search has some. Germany may well have no mobile.de Exige.
        if not rows and (classify.is_elise(car["make"], car["model"]) or not result.complete):
            raise FetchError("No verifiable mobile.de attribution in Germany")
    else:
        result = mod.search(car, countries, 10)
        rows = result.listings
    items = [r for r in rows if valid(r, mod.KEY, countries)]
    if rows and not items:
        raise FetchError("No valid listings in the returned inventory")
    return {"at": int(time.time()), "model": car["model"].lower(), "countries": countries, "items": items}


def _report(name, result):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(f"- **{name}** — {result}\n")


def build(config, previous, *, github=False):
    feed = {}
    if config.get("interval") == "manual":
        return previous
    for car in config["cars"]:
        if not is_elise_or_exige(car):
            continue
        car = dict(car, countries=list(sources.COUNTRY_NAMES))
        cid = str(car["id"])
        for mod in MODULES:
            countries = scope(car, mod)
            if not countries or (mod == mobilede and "DE" not in countries):
                continue
            try:
                entry = inventory(mod, countries, car)
                if github:
                    entry["via"] = "GitHub"
                    _report(mod.NAME, f"Checked {len(entry['items'])} listing" + ("" if len(entry["items"]) == 1 else "s"))
                print(mod.KEY, car["model"], len(entry["items"]), "listings")
            except Exception as exc:  # one car or site must not cost the others their data
                if github:
                    _report(mod.NAME, f"no fresh data ({type(exc).__name__})")
                    print(f"::warning::{mod.NAME} refresh failed ({type(exc).__name__}). No new observation.")
                else:
                    print(mod.KEY, str(exc), file=sys.stderr)
                entry = previous.get(cid, {}).get(mod.KEY)
                if not entry or not same_model(entry, car) or entry["countries"] != countries or time.time() - entry["at"] > MAX_AGE:
                    continue
            feed.setdefault(cid, {})[mod.KEY] = entry
    return feed


def read(directory, car, now):
    """Use only recent successful observations matching this exact search."""
    if not is_elise_or_exige(car):
        return {}
    try:
        data = json.loads((Path(directory) / FILE).read_bytes())[str(car["id"])]
    except (OSError, ValueError, TypeError, KeyError):
        return {}
    results = {}
    for mod in MODULES:
        try:
            entry = data[mod.KEY]
            at, items = entry["at"], entry["items"]
            countries = scope(car, mod)
            if (not countries or not same_model(entry, car) or countries != entry["countries"] or type(at) is not int
                    or not 0 <= now - at <= MAX_AGE or not isinstance(items, list)
                    or not all(valid(r, mod.KEY, countries) for r in items)):
                continue
            via = "GitHub" if entry.get("via") == "GitHub" else "local scan"
            results[mod.KEY] = at, apply_filters(car, items), via
        except (KeyError, TypeError, ValueError):
            continue
    return results


def refresh_paint(feed, previous, state, now):
    """Try detail pages independently of inventory access on the supplemental runner."""
    deadline = time.monotonic() + 90
    unavailable, last_request = set(), {}
    remaining = 35
    for cid, rows in state.get("listings", {}).items():
        cache = previous.get(cid, {}).get(PAINT, {})
        if not isinstance(cache, dict):
            cache = {}
        result = {}
        for row in rows:
            source, url, key = row.get("source"), row.get("url"), row.get("id")
            if not row.get("active") or source not in PAINT_SOURCES or not url or not key:
                continue
            if source == "mobilede" and key.startswith("autouncle:"):
                source = "autouncle"
            if not elise_text._allowed(source, url):
                continue
            cached = cache.get(key, {})
            if (isinstance(cached, dict) and type(cached.get("at")) is int and cached["at"] <= now
                    and cached.get("url") == url and cached.get("first_seen") == row.get("first_seen")):
                result[key] = cached
                if now - cached["at"] < 7 * 86400:
                    continue
            elif row.get("color") and not row.get("color_estimated"):
                continue
            host = urlsplit(url).netloc
            if not remaining or host in unavailable or time.monotonic() >= deadline:
                continue
            if host in last_request:
                time.sleep(max(0, last_request[host] + 1 - time.monotonic()))
            last_request[host] = time.monotonic()
            remaining -= 1
            evidence = {}
            try:
                elise_text.page_hint(elise_text._read(url), source, evidence)
            except elise_text._FETCH_ERRORS as error:
                if getattr(error, "code", None) in (401, 403, 429, 503):
                    unavailable.add(host)
                continue
            color = evidence.get("color") if evidence.get("color_rank", 0) >= exterior.DESCRIPTION else None
            if color or key not in result:
                result[key] = dict(url=url, first_seen=row["first_seen"], at=now, color=color)
        if result:
            feed.setdefault(cid, {})[PAINT] = result


def apply_paint(con, cid, directory, now):
    """Import seller observations for the exact ad, without marking its inventory fresh."""
    try:
        entries = json.loads((Path(directory) / FILE).read_bytes())[str(cid)][PAINT]
    except (OSError, ValueError, KeyError, TypeError):
        return
    if not isinstance(entries, dict):
        return
    for key, item in entries.items():
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        color, at, seen = item.get("color"), item.get("at"), item.get("first_seen")
        if (not isinstance(color, str) or color not in exterior.COLORS or type(at) is not int
                or not 0 <= now - at <= 30 * 86400 or type(seen) not in (float, int)):
            continue
        con.execute("""UPDATE listings SET color=?, color_estimated=0, color_rank=?
                       WHERE car_id=? AND id=? AND url=? AND first_seen=? AND active=1
                       AND source IN ('carandclassic','classicdriver','autowereld','autouncle','mobilede')
                       AND color_rank<? AND (color_rank<? OR COALESCE(specs_checked,0)<?)""",
                    (color, exterior.DESCRIPTION, cid, key, item["url"], seen, exterior.FEED,
                     exterior.DESCRIPTION, at))
    con.commit()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--github", action="store_true", help="Read the checked-out data branch in data/")
    args = parser.parse_args(argv)

    def remote(path):
        return json.loads(subprocess.check_output(["git", "show", "origin/data:" + path]))

    path = Path("data") / FILE
    if args.github:
        config = json.loads((path.parent / "config.json").read_bytes())
        previous = json.loads(path.read_bytes()) if path.exists() else {}
    else:
        config = remote("config.json")
        previous = remote(FILE) if subprocess.check_output(
            ["git", "ls-tree", "--name-only", "origin/data", FILE]).strip() else {}
    if args.github and os.environ.get("FORCE") != "true":
        interval = config.get("interval", "hour")
        if interval == "manual" or (interval == "day" and time.gmtime().tm_hour != 7):
            print("No supplemental scan due")
            return
    feed = build(config, previous, github=args.github)
    state_path = path.parent / "state.json"
    if args.github and state_path.exists() and config.get("interval") != "manual":
        refresh_paint(feed, previous, json.loads(state_path.read_bytes()), int(time.time()))
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(feed, separators=(",", ":")), encoding="utf-8")
    print("Updated" if feed != previous else "Unchanged", path)


if __name__ == "__main__":
    main()
