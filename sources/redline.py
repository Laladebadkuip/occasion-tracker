"""Stock of Redline Specialist Cars, a UK prestige and performance dealer."""
import json
import re
from urllib.parse import urlencode

from .base import polite_sleep
from ._cardscan import MILES_TO_KM
from ._site import (LayoutError, SearchResult, digits, fetch, make_listing, matches_text, money, result, soup, text,
                    year_of)

KEY = "redline"
NAME = "Redline Specialist Cars"
COUNTRIES = ["GB"]
KIND = "dealer"
NOTES = "One UK dealer's stock; the cards give no colour, gearbox or location."
BASE = "https://redlinespecialistcars.co.uk"
LINK = BASE + "/cars/?make=Lotus"
API = BASE + "/wp-json/at/v1/load-vehicle-data"  # what the stock page itself calls to fill its grid
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
MAX_REQUESTS = 12
_GONE = re.compile(r"\b(?:sold(?! with| new| by)|reserved|deposit (?:taken|received)|under offer|sale agreed)\b", re.I)
_PLACEHOLDERS = (0, 1, 111, 1111, 9999999)


def get(make, number):
    """One page of a make's stock: (count of adverts, number of pages, card HTML)."""
    query = {"make": make, **({"page": number} if number > 1 else {})}
    answer = fetch(f"{API}?{urlencode(query)}", NAME, headers={"User-Agent": USER_AGENT})
    try:
        data = json.loads(answer)
        if data["success"] is not True or not isinstance(data["html"], str):
            raise ValueError("unsuccessful answer")
        return int(data["count"]), int(data["total_pages"]), data["html"]
    except (ValueError, TypeError, KeyError) as error:
        raise LayoutError(f"{NAME}: the stock data could not be read") from error


def read(card):
    """(advert number, address, title) of a card, or None when it is not one."""
    link = card.select_one(f'a[href^="{BASE}/car/"]')
    url = link["href"].split("?")[0] if link else ""
    ident = re.search(r"/car/[\w-]*-(\d+)/?$", url)
    title = text(card, "h4")
    return (ident[1], url, title) if ident and title else None


def parse(car, card, ident, url, title):
    version = text(card, "h4 + p:not(.details)")
    marks = [text(card, s) for s in (".product-card-img-tag", "p.details", ".price-row")]
    if not matches_text(car, title) or any(_GONE.search(m) for m in marks):
        return None
    price, currency = money(text(card, ".price"), "GBP")
    miles = digits(card.get("data-at-mileage"))
    pump = card.select_one(".card-specs .fa-gas-pump")
    photo = card.select_one("a.product-card-img")
    image = re.search(r"url\(\s*['\"]?(https://[^'\")\s]+)", photo.get("style", "")) if photo else None
    return make_listing(
        KEY, ident, url, title, None if price in _PLACEHOLDERS else price, version=version, currency=currency,
        country="GB", year=year_of(card.get("data-at-year")),
        mileage=None if miles is None else int(round(miles * MILES_TO_KM)),
        fuel=text(pump.parent) if pump else "", image=image[1] if image else None, seller=NAME,
        description=text(card, "p.details"))


def search(car, countries, max_pages):
    make = (car.get("make") or "").strip()
    if "GB" not in countries or not make:
        return SearchResult()
    rows, seen, count = [], set(), 0
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep()
        count, pages, html = get(make, number)
        cards = [(c, found) for c in soup(html).select("[data-at-price]") if (found := read(c))]
        if number == 1 and count and not cards:
            raise LayoutError(f"{NAME}: no listings recognised in the stock data")
        seen.update(found[0] for _, found in cards)
        rows += [r for r in (parse(car, c, *found) for c, found in cards) if r]
        if not cards or number >= pages:
            break
    return result(NAME, rows, recognised=seen or count == 0, total=None if car.get("model") else count,
                  complete=len(seen) >= count)
