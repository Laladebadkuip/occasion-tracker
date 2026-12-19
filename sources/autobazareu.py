"""Used cars on Autobazar.EU (Slovakia), read from the data the page embeds."""
import re

from ._site import SearchResult, fetch, make_listing, matches_text, next_data, result
from .base import FetchError, LayoutError, polite_sleep, slug

KEY = "autobazareu"
NAME = "Autobazar.EU"
COUNTRIES = ["SK"]
KIND = "marketplace"
NOTES = "Slovak classifieds with some Czech dealers. Rentals are left out; no colour or listing date."
BASE = "https://www.autobazar.eu"
LINK = BASE + "/vysledky/osobne-vozidla/lotus/elise/"
DEALER = 30726  # the site's seller type for a business
_FUEL = (("hybrid", "Hybrid"), ("elektr", "Electric"), ("nafta", "Diesel"), ("diesel", "Diesel"), ("benz", "Petrol"),
         ("lpg", "LPG"), ("cng", "CNG"))
_GEAR = (("poloautomat", "Semi-automatic"), ("automat", "Automatic"), ("manu", "Manual"))
_RENTAL = re.compile(r"prenáj|prenaj|na nájom|najom", re.I)


def _word(label, table):
    low = (label or "").lower()
    return next((word for key, word in table if key in low), "")


def parse(rec, car):
    title = rec.get("title") or ""
    if rec.get("transaction") not in (None, 127) or _RENTAL.search(title) or not matches_text(car, title, rec.get("carModelValue")):
        return None
    prefix = re.match(rf"\s*{re.escape(car['make'])}\s+{re.escape(car.get('model') or '')}\s*", title, re.I)
    user = rec.get("user") or {}
    image = (rec.get("image") or {}).get("previewUrls", {}).get("record_preview")
    power = rec.get("enginePower")
    return make_listing(
        KEY, rec["id"], f"{BASE}/detail/{rec['sefName']}/{rec['id']}/", title, rec.get("price") or None, currency="EUR",
        version=title[prefix.end():] if prefix else "", mileage=rec.get("mileage"), year=int(rec["yearValue"]) if rec.get("yearValue") else None,
        fuel=_word(rec.get("fuelValue"), _FUEL), gear=_word(rec.get("gearboxValue"), _GEAR), power=f"{power} kW" if power else "",
        image=image if image and image.startswith("https") else None, country="SK",
        city=(rec.get("location") or {}).get("name") or "",
        seller=(user.get("displayName") or "") if user.get("subjectType") == DEALER else "")


def search(car, countries, max_pages):
    if "SK" not in countries or not car.get("make"):
        return SearchResult()
    url = f"{BASE}/vysledky/osobne-vozidla/{slug(car['make'])}/" + (f"{slug(car['model'])}/" if car.get("model") else "")
    rows, read, total = [], 0, 0
    for number in range(1, max(max_pages, 1) + 1):
        try:
            page = fetch(url if number == 1 else f"{url}?page={number}", NAME)
        except FetchError as error:
            if number > 1 or "HTTP 404" not in str(error):  # the site answers 404 when a make has no ads for that model
                raise
            return SearchResult(complete=True)
        records = (next_data(page, NAME).get("props", {}).get("pageProps", {}) or {}).get("searchRecords")
        if not isinstance(records, dict) or not isinstance(records.get("data"), list):
            raise LayoutError(f"{NAME}: the search results were not found")
        total = records.get("total") or 0
        read += len(records["data"])
        for rec in records["data"]:
            try:
                rows.append(parse(rec, car))
            except (KeyError, TypeError, ValueError):
                continue
        if not records["data"] or read >= total:
            break
        polite_sleep()
    return result(NAME, [r for r in rows if r], recognised=read or total == 0, complete=read >= total, total=total)
