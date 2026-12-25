"""Lotus listings from AA Cars, the AA's UK marketplace of dealer stock."""
import re

from .base import slug
from ._cardscan import mileage_km
from ._site import (FetchError, SearchResult, digits, fetch, make_listing, matches_text, result, soup, text, year_of)

KEY = "aacars"
NAME = "AA Cars"
COUNTRIES = ["GB"]
KIND = "marketplace"
NOTES = "UK dealer stock; only the first page of a model may be read, and advert pages are off limits."
BASE = "https://www.theaa.com"
LINK = BASE + "/used-cars/lotus/elise"
DETAILS = False  # robots.txt forbids the advert pages
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"


def parse(car, card):
    link = card.select_one('a[href*="/used-cars/cardetails/"]')
    ident = re.search(r"/cardetails/([\w-]+)", link["href"]) if link else None
    title = text(card, ".make-model")
    if not ident or not matches_text(car, title):
        return None
    specs = [text(s) for s in card.select(".card-vehicle-specs li")]
    image = card.select_one(".img-wrapper img")
    return make_listing(
        KEY, ident[1], f"{BASE}/used-cars/cardetails/{ident[1]}", title, digits(text(card, ".price")),
        version=text(card, ".make-model span"), currency="GBP", country="GB",
        year=next((year_of(s) for s in specs if re.fullmatch(r"(?:19|20)\d{2}", s)), None),
        mileage=next((mileage_km(s) for s in specs if s.endswith("miles")), None),
        fuel=next((s.capitalize() for s in specs if s.lower() in ("petrol", "diesel", "hybrid", "electric")), ""),
        gear=next((s for s in specs if s.lower() in ("manual", "automatic", "semi-automatic")), ""),
        image=image["src"] if image and image.get("src", "").startswith("https") else None,
        city=text(card, "p.location"), seller=text(card, ".dealer"))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "GB" not in countries or not make:
        return SearchResult()
    path = f"/used-cars/{make}/{slug(car['model'])}" if car.get("model") else f"/used-cars/{make}"
    try:
        page = fetch(BASE + path, NAME, headers={"User-Agent": USER_AGENT})
    except FetchError as error:
        if "HTTP 404" in str(error):
            return SearchResult()  # the site has no page for this make/model
        raise
    doc = soup(page)
    cards = doc.select("#stock-grid li.vehicle-card")
    count = re.search(r"View ([\d,]+) vehicles?\b", text(doc, "button.stock-btn"))
    total = digits(count[1]) if count else None
    rows = [r for r in (parse(car, c) for c in cards) if r]
    # More pages are only reachable through addresses robots.txt forbids.
    return result(NAME, rows, recognised=len(cards) or total == 0, total=total,
                  complete=total is not None and len(cards) >= total)
