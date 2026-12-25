"""Lotus listings from PKW.de, a German marketplace (the model's catalogue page carries the adverts as JSON-LD)."""
import json
import re

from .base import slug
from ._site import (FetchError, SearchResult, digits, fetch, make_listing, matches_text, result, soup, text,
                    year_of)

KEY = "pkw"
NAME = "PKW.de"
COUNTRIES = ["DE"]
KIND = "marketplace"
NOTES = "Only the adverts on the model page are read, which may be fewer than the total it states."
BASE = "https://www.pkw.de"
LINK = BASE + "/autokatalog/lotus/elise"
DETAILS = False  # adverts live on suche.pkw.de, which is only linked to
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
PLACEHOLDERS = (1, 111, 1111, 9999999)


def nodes(value):
    """The JSON-LD objects in the page's nested @graph lists."""
    if isinstance(value, list):
        for item in value:
            yield from nodes(item)
    elif isinstance(value, dict):
        yield value
        yield from nodes(value.get("@graph", []))


def objects_of(page):
    """Every JSON-LD object. ld_json() drops the lists this site nests inside @graph."""
    out = []
    for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            out += nodes(json.loads(raw))
        except ValueError:
            continue
    return out


def first(value):
    while isinstance(value, list):
        value = value[0] if value else None
    return value


def ident(url):
    m = re.fullmatch(r"https://suche\.pkw\.de/fahrzeuge/details/(\d+)", str(url or "").split("?")[0])
    return m[1] if m else None


def parse(car, item, cities):
    """One advert of the ItemList, or None when it is not a car of the requested model for sale."""
    number, title = ident(item.get("url")), item.get("name") or ""
    offer = item.get("offers") or {}
    if not number or not matches_text(car, title) or not str(offer.get("availability", "")).endswith("InStock"):
        return None
    price = digits(offer.get("price"))
    return make_listing(
        KEY, number, item["url"].split("?")[0], title, None if price in PLACEHOLDERS else price,
        currency=offer.get("priceCurrency") or "EUR", version=item.get("vehicleConfiguration") or "",
        mileage=digits((item.get("mileageFromOdometer") or {}).get("value")),
        year=year_of(item.get("vehicleModelDate")), fuel=(item.get("vehicleEngine") or {}).get("fuelType") or "",
        gear=item.get("vehicleTransmission") or "", color=item.get("color"), image=first(item.get("image")),
        country="DE", city=cities.get(number, ""))


def cities_of(objects):
    """{advert number: city}, stated in the offers of the page's Product summary."""
    out = {}
    for product in (o for o in objects if o.get("@type") == "Product"):
        for offer in (product.get("offers") or {}).get("offers") or []:
            number = ident((offer.get("itemOffered") or {}).get("url"))
            if number:
                out[number] = (offer.get("availableAtOrFrom") or {}).get("name") or ""
    return out


def search(car, countries, max_pages):
    make, model = slug(car.get("make")), slug(car.get("model"))
    if "DE" not in countries or not make or not model:
        return SearchResult()
    try:
        page = fetch(f"{BASE}/autokatalog/{make}/{model}", NAME, headers={"User-Agent": USER_AGENT})
    except FetchError as error:
        if "HTTP 404" in str(error):
            return SearchResult()
        raise
    objects = objects_of(page)
    items = [c for o in objects if o.get("@type") == "ItemList" for c in o.get("itemListElement") or []
             if c.get("@type") == "Car" and ident(c.get("url"))]
    stated = re.search(r"Gebrauchtwagen:\s*([\d.]+)\s*Angebot", text(soup(page)))
    total = digits(stated[1]) if stated else None
    cities = cities_of(objects)
    rows = [r for r in (parse(car, c, cities) for c in items) if r]
    return result(NAME, rows, recognised=len(items) or total == 0, total=total,
                  complete=total is not None and len(items) >= total)
