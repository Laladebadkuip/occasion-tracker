"""Lotus listings from Automobile.it, an Italian marketplace (dealers; pages carry their data as Next.js JSON)."""
import re

from .base import polite_sleep, slug
from ._site import year_of
from ._site import FetchError, LayoutError, SearchResult, digits, fetch, make_listing, matches_text, next_data, result

KEY = "automobileit"
NAME = "Automobile.it"
COUNTRIES = ["IT"]
KIND = "marketplace"
NOTES = "Italian dealer stock, 20 adverts a page; no colour or seller-written date."
BASE = "https://www.automobile.it"
LINK = BASE + "/lotus-elise"
MAX_REQUESTS = 12


def parse(car, row):
    """One advert from the page data, or None when it is not a plain sale of the requested car."""
    if not isinstance(row, dict) or row.get("rental") or row.get("adStatus", "ACTIVE") != "ACTIVE":
        return None
    title = row.get("title") or ""
    if not row.get("id") or not row.get("url") or not matches_text(car, title):
        return None
    details = row.get("details") or {}
    pictures = row.get("pictures") or []
    image = ((pictures[0].get("sizes") or {}).get("BIG") or {}).get("href") if pictures else None
    power = re.sub(r"KW", "kW", details.get("formattedPower") or "")
    return make_listing(
        KEY, row["id"], BASE + row["url"], title, digits(row.get("formattedPrice")), year=year_of(details.get("registration")),
        mileage=digits(details.get("formattedKm")), fuel=(details.get("fuelEmissions") or "").split(" - ")[0],
        gear=details.get("shift") or "", power=power, image=image or row.get("firstMediumSizeImage"), country="IT",
        city=re.sub(r"\s*\([A-Z]{2}\)$", "", row.get("location") or ""),
        seller=row.get("dealerName") or "" if row.get("sellerType") == "DEALER" else "",
        description=row.get("shortDescription"))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "IT" not in countries or not make:
        return SearchResult()
    path = f"/{make}-{slug(car['model'])}" if car.get("model") else f"/{make}"
    rows, seen, total, complete = [], 0, None, False
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep()
        try:
            page = fetch(f"{BASE}{path}" + (f"?p={number}" if number > 1 else ""), NAME)
        except FetchError as error:
            if number == 1 and "HTTP 404" in str(error):
                return SearchResult()  # the site has no page for this make/model
            raise
        try:
            found = next_data(page, NAME)["props"]["pageProps"]["apiResults"]["result"]
            cards, info = found["resultList"], found["page"]
        except (KeyError, TypeError) as error:
            raise LayoutError(f"{NAME}: the result list was not found") from error
        total, seen = info.get("totalElements"), seen + len(cards)
        rows += [r for r in (parse(car, c) for c in cards) if r]
        if not cards or number >= (info.get("totalPages") or 1):
            complete = True
            break
    return result(NAME, rows, recognised=seen or total == 0, complete=complete, total=total)
