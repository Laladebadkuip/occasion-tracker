"""Lotus listings from Wallapop, the Spanish classifieds app (mostly private sellers)."""
import re

from .base import slug
from ._site import FetchError, LayoutError, SearchResult, digits, fetch, make_listing, matches_text, next_data, result

KEY = "wallapop"
NAME = "Wallapop"
COUNTRIES = ["ES"]
KIND = "marketplace"
NOTES = "Spanish classifieds, mostly private sellers; the page lists only the first adverts and gives no city."
BASE = "https://es.wallapop.com"
LINK = BASE + "/coches-segunda-mano/lotus-elise"


def parse(car, row):
    if not isinstance(row, dict) or row.get("sold") or row.get("reserved"):
        return None
    title = row.get("title") or ""
    if not row.get("slugId") or not matches_text(car, title):
        return None
    spec = row.get("itemCar") or {}
    images = row.get("images") or []
    image = images[0].get("smallUrl", "").replace("pictureSize=W320", "pictureSize=W640") if images else None
    power = re.match(r"(\d+) caballos", spec.get("horsePowerLabel") or "")
    year = spec.get("year")
    return make_listing(
        KEY, row["id"], f"{BASE}/item/{row['slugId']}", title, digits(row.get("price")),
        mileage=digits(spec.get("km")), year=int(year) if str(year).isdigit() else None, fuel=spec.get("engineLabel") or "",
        gear=spec.get("gearboxLabel") or "", power=f"{power[1]} hp" if power else "", image=image or None,
        currency=row.get("currency") or "EUR", country="ES", description=row.get("description"))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "ES" not in countries or not make:
        return SearchResult()
    path = f"/coches-segunda-mano/{make}-{slug(car['model'])}" if car.get("model") else f"/coches-segunda-mano/{make}"
    try:
        page = fetch(BASE + path, NAME)
    except FetchError as error:
        if "HTTP 404" in str(error):
            return SearchResult()  # the site has no page for this make/model
        raise
    try:
        data = next_data(page, NAME)["props"]["pageProps"]["seoLandingData"]
        items = data["items"]
    except (KeyError, TypeError) as error:
        raise LayoutError(f"{NAME}: the advert list was not found") from error
    rows = [r for r in (parse(car, i) for i in items) if r]
    total = digits((data.get("header") or {}).get("numResults"))
    return result(NAME, rows, recognised=len(items) or total == 0, total=total)
