"""Lotus listings from CarJager, a French classic and sports car seller (Next.js pages with their search data)."""
import json
import re
from urllib.parse import urljoin

from .base import polite_sleep, slug
from ._site import (FetchError, LayoutError, SearchResult, fetch, make_listing, matches_text, result, soup, text)

KEY = "carjager"
NAME = "CarJager"
COUNTRIES = ["FR"]
KIND = "classic"
NOTES = "Sold cars and auction lots are skipped; the list does not state a car's country, so France is assumed."
BASE = "https://www.carjager.com"
LINK = BASE + "/en/buy/lotus/elise.html"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
MAX_REQUESTS = 10
PLACEHOLDERS = (1, 111, 1111, 9999999)
IMAGES = "https://carjager-dev.mo.cloudinary.net/"
_FUEL = {"GASOLINE": "Petrol", "DIESEL": "Diesel", "ELECTRIC": "Electric", "HYBRID": "Hybrid"}
_GEAR = {"MANUAL": "Manual", "AUTOMATIC": "Automatic"}


def results_of(page):
    """The search results in the page's __next_f data: hits, count and nbPages."""
    try:
        data = "".join(json.loads(c) for c in re.findall(r'self\.__next_f\.push\(\[1,(".*?")\]\)</script>', page, re.S))
        start = re.search(r'"results":(?=\{"hits":)', data)
        found = json.JSONDecoder().raw_decode(data, start.end())[0]
        found["count"], found["nbPages"] = int(found["count"]), int(found["nbPages"])
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise LayoutError(f"{NAME}: the search data was not found") from error
    return found


def card_links(page):
    """{advert number: (URL, title)} for the cards on the page."""
    out = {}
    for a in soup(page).select('h2 a[href*="/en/buy/collection-car/"]'):
        number = re.search(r"-([A-Z0-9]{18})\.html", a["href"])
        if number:
            out[number[1]] = urljoin(BASE, a["href"].split("?")[0]), text(a.find("span"))
    return out


def parse(car, hit, links):
    """One hit, or None when it is sold, an auction lot or another model."""
    if hit.get("sold") is not False or hit.get("vertical") == "Auction":
        return None
    if not matches_text(car, f"{hit.get('brand')} {hit.get('model')}"):
        return None
    number = hit.get("uuid")
    if number not in links:
        raise LayoutError(f"{NAME}: a car for sale has no card")
    url, title = links[number]
    shown = hit.get("detailedPrice") or {}
    price = shown.get("reducedDisplayPrice") or shown.get("displayPrice") or hit.get("reducedPrice") or hit.get("price")
    if hit.get("isPriceHidden") or price in PLACEHOLDERS:
        price = None
    pictures = (hit.get("photos") or {}).get("exteriors") or []
    fuel = (hit.get("optionalData") or {}).get("fuel")
    return make_listing(
        KEY, number, url, title, price, version=hit.get("version") or "", year=hit.get("year"),
        mileage=hit.get("mileage"), fuel=_FUEL.get(fuel, ""), gear=_GEAR.get(hit.get("transmission"), ""),
        color=(hit.get("shellColor") or {}).get("nameEn"), country="FR",
        image=IMAGES + pictures[0] + "?tx=f_auto,q_auto,w_640" if pictures else None)


def search(car, countries, max_pages):
    make, model = slug(car.get("make")), slug(car.get("model"))
    if "FR" not in countries or not make:
        return SearchResult()
    address = f"{BASE}/en/buy/{make}/{model}.html" if model else f"{BASE}/en/buy/{make}.html"
    rows, hits, complete = [], 0, False
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep()
        try:
            page = fetch(address + (f"?page={number}" if number > 1 else ""), NAME, headers={"User-Agent": USER_AGENT})
        except FetchError as error:
            if number == 1 and "HTTP 404" in str(error):
                return SearchResult()
            raise
        found, links = results_of(page), card_links(page)
        hits += len(found["hits"])
        rows += [r for r in (parse(car, h, links) for h in found["hits"]) if r]
        complete = number >= found["nbPages"]
        if complete or not found["hits"]:
            break
    return result(NAME, rows, recognised=hits or found["count"] == 0, complete=complete)
