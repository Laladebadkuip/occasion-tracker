"""Stock of Premier GT, a supercar dealer in Sussex."""
import json
import re

from .base import polite_sleep, slug
from ._cardscan import mileage_km
from ._site import (FetchError, LayoutError, SearchResult, fetch, make_listing, matches_text, money, result, soup,
                    text, year_of)

KEY = "premiergt"
NAME = "Premier GT"
COUNTRIES = ["GB"]
KIND = "dealer"
NOTES = "One UK showroom; POA cars have no price, reserved and sold cars are left out."
BASE = "https://www.premiergt.com"
LINK = BASE + "/vehicles/"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
MAX_REQUESTS = 12
_GONE = re.compile(r"\b(?:reserved|sold)\b", re.I)


def stock(page):
    """The count per make and model that the stock page gives its own filters."""
    m = re.search(r"searchData:\s*(\{.*?\}|\[\])\s*,\s*selectedMake", page, re.S)
    try:
        data = json.loads(m[1]) if m else None
        return {slug(make): (make, {model: int(n) for model, n in (entry.get("models") or {}).items()})
                for make, entry in dict(data).items()}
    except (ValueError, TypeError, AttributeError) as error:
        raise LayoutError(f"{NAME}: the stock list was not found") from error


def fields(card):
    """'Manufacturer', 'Model', 'Year' and 'Mileage' as the card labels them."""
    pairs = (row.find_all("p", recursive=False) for row in card.select("div.justify-between"))
    return {text(p[0]).lower(): text(p[1]) for p in pairs if len(p) == 2}


def parse(car, card):
    info = fields(card)
    title = f"{info.get('manufacturer', '')} {info.get('model', '')}".strip()
    link = card.select_one('a[href*="/vehicles/"]')
    badge = " ".join(text(a) for a in card.select("a.block"))
    if not link or _GONE.search(badge) or not matches_text(car, title):
        return None
    url = link["href"].split("?")[0]
    ident = url.rstrip("/").rsplit("/", 1)[-1]
    # Only the address names the version, as in /vehicles/2013-13-lotus-exige-v6-cup-r/ (year, number plate, car).
    words = re.sub(r"^\d{4}-(?:\w{1,2}-)?", "", ident).split("-")
    version = " ".join(w for w in words if w not in slug(title).split("-"))
    image = card.select_one("img")
    price, currency = money(text(card, "div.justify-end > p"), "GBP")
    return make_listing(
        KEY, ident, url, title, price, version=version, currency=currency, country="GB",
        year=year_of(info.get("year")), mileage=mileage_km(info.get("mileage", "")),
        image=image["src"] if image and image.get("src", "").startswith("https") else None, seller=NAME)


def get(url):
    return fetch(url, NAME, headers={"User-Agent": USER_AGENT})


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "GB" not in countries or not make:
        return SearchResult()
    first = get(LINK)
    name, models = stock(first).get(make, ("", {}))
    total = sum(n for model, n in models.items() if matches_text(car, f"{name} {model}"))
    if not total:
        return result(NAME, [], recognised=True, total=0, complete=True)
    polite_sleep()
    try:
        page = get(f"{LINK}{make}/")
    except FetchError as error:
        if "HTTP 404" not in str(error):
            raise
        page = first  # no page for this make: read the whole stock instead
    rows, seen, found = [], 0, 0
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        doc = soup(page)
        cards = [c for c in doc.select('[x-ref="vehicleResults"] > div') if "manufacturer" in fields(c)]
        seen += len(cards)
        found += sum(matches_text(car, f"{fields(c)['manufacturer']} {fields(c).get('model', '')}") for c in cards)
        rows += [r for r in (parse(car, c) for c in cards) if r]
        more = doc.select_one('a[aria-label="Next page"][href^="' + LINK + '"]')
        if not cards or found >= total or not more or number >= min(max_pages, MAX_REQUESTS):
            break
        polite_sleep()
        page = get(more["href"])
    return result(NAME, rows, recognised=seen, total=total, complete=found >= total)
