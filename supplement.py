"""Build a small, public Elise inventory file for the scheduled collector."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

import classify
import sources
from sources import autouncle, carandclassic, classicdriver, lotusforsale, mobilede
from sources.base import FetchError, apply_filters, make_listing

FILE = "supplement.json"
MAX_AGE = 36 * 3600
MODULES = (carandclassic, classicdriver, lotusforsale, mobilede)
FIELDS = set(make_listing("", "", "", "", 0))
HOSTS = {
    "classicdriver": "www.classicdriver.com",
    "carandclassic": "www.carandclassic.com",
    "lotusforsale": "www.lotusforsale.com",
    "mobilede": "www.autouncle.de",
}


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


def inventory(mod, countries):
    # Collect the full inventory independently of the visible listings.
    car = {"make": "Lotus", "model": "Elise", "filters": {}}
    if mod == mobilede:
        result = autouncle.search(car, ["DE"], 10)
        rows = [r for r in result.listings if r.get("publisher") == mod.KEY]
        if not rows:
            raise FetchError("No verifiable mobile.de attribution in Germany")
    else:
        result = mod.search(car, countries, 10)
        rows = result.listings
    items = [r for r in rows if valid(r, mod.KEY, countries)]
    if rows and not items:
        raise FetchError("No valid listings in the returned inventory")
    return {"at": int(time.time()), "countries": countries, "items": items}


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
        if not classify.is_elise(car["make"], car.get("model")):
            continue
        car = dict(car, countries=list(sources.COUNTRY_NAMES))
        cid = str(car["id"])
        for mod in MODULES:
            countries = scope(car, mod)
            if not countries or (mod == mobilede and "DE" not in countries):
                continue
            try:
                entry = inventory(mod, countries)
                if github:
                    entry["via"] = "GitHub"
                    _report(mod.NAME, f"Checked {len(entry['items'])} listing" + ("" if len(entry["items"]) == 1 else "s"))
                print(mod.KEY, len(entry["items"]), "listings")
            except (FetchError, ValueError, TypeError, KeyError) as exc:
                if github:
                    _report(mod.NAME, f"no fresh data ({type(exc).__name__})")
                    print(f"::warning::{mod.NAME} refresh failed ({type(exc).__name__}). No new observation.")
                else:
                    print(mod.KEY, str(exc), file=sys.stderr)
                entry = previous.get(cid, {}).get(mod.KEY)
                if not entry or entry["countries"] != countries or time.time() - entry["at"] > MAX_AGE:
                    continue
            feed.setdefault(cid, {})[mod.KEY] = entry
    return feed


def read(directory, car, now):
    """Use only recent successful observations matching this exact search."""
    if not classify.is_elise(car["make"], car.get("model")):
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
            if (not countries or countries != entry["countries"] or type(at) is not int
                    or not 0 <= now - at <= MAX_AGE or not isinstance(items, list)
                    or not all(valid(r, mod.KEY, countries) for r in items)):
                continue
            via = "GitHub" if entry.get("via") == "GitHub" else "local scan"
            results[mod.KEY] = at, apply_filters(car, items), via
        except (KeyError, TypeError, ValueError):
            continue
    return results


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
    if args.github and os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        interval = config.get("interval", "hour")
        if interval == "manual" or (interval == "day" and time.gmtime().tm_hour != 7):
            print("No supplemental scan due")
            return
    feed = build(config, previous, github=args.github)
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(feed, separators=(",", ":")), encoding="utf-8")
    print("Updated" if feed != previous else "Unchanged", path)


if __name__ == "__main__":
    main()
