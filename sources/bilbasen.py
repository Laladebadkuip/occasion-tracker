"""Bilbasen listings: the Danish used-car marketplace, read from the page data of the Lotus make/model page."""
import json
from urllib.parse import quote

from ._site import LayoutError, SearchResult, fetch, make_listing, matches_text, next_data, result
from .base import digits, polite_sleep, slug
from ._site import year_of

KEY = "bilbasen"
NAME = "Bilbasen"
COUNTRIES = ["DK"]
KIND = "marketplace"
NOTES = "Danish used cars; trade-only (engros) and leasing adverts are skipped, seller names are not in the list data."
BASE = "https://www.bilbasen.dk"
LINK = f"{BASE}/brugt/bil/lotus/elise"
MAX_REQUESTS = 12


def _data(page):
    """The search result of the page: listings, hits and pagination."""
    try:
        for query in next_data(page, NAME)["props"]["pageProps"]["dehydratedState"]["queries"]:
            data = (query.get("state") or {}).get("data") or {}
            if isinstance(data.get("listings"), list):
                return data
    except (KeyError, TypeError, AttributeError):
        pass
    raise LayoutError(f"{NAME}: no search results in the page data")


def parse(ad, car):
    """One advert, or None for other models, trade-only prices and leasing."""
    price = ad.get("price") or {}
    if price.get("priceType") != "Retail" or ad.get("saleType") != "Detailsalg" or (price.get("unit") or "kr") != "kr":
        return None
    if not matches_text(car, ad.get("make"), ad.get("model"), ad.get("variant")):
        return None
    props = {k: (v or {}).get("displayTextShort") or "" for k, v in (ad.get("properties") or {}).items()}
    picture = next((m.get("url") for m in ad.get("media") or [] if m.get("mediaType") == "Picture"), None)
    title = f"{ad['make']} {ad['model']}"
    return make_listing(KEY, ad["externalId"], ad["uri"].split("?")[0], title, price.get("price"),
                        version=ad.get("variant") or "", mileage=digits(props.get("mileage")),
                        year=year_of(props.get("firstregistrationdate")), fuel=props.get("fueltype", ""),
                        gear=props.get("geartype", ""), power=props.get("hk", ""), image=picture, country="DK",
                        city=(ad.get("location") or {}).get("city") or "", currency="DKK",
                        description=ad.get("description") or None)


def search(car, countries, max_pages):
    if "DK" not in countries or not car.get("make"):
        return SearchResult()
    path = f"{BASE}/brugt/bil/{quote(slug(car['make']))}" + (f"/{quote(slug(car['model']))}" if car.get("model") else "")
    rows, seen, total = [], 0, None
    for number in range(1, max(1, min(max_pages, MAX_REQUESTS)) + 1):
        if number > 1:
            polite_sleep()
        data = _data(fetch(path + (f"?page={number}" if number > 1 else ""), NAME))
        seen += len(data["listings"])
        total = data.get("hits")
        for ad in data["listings"]:
            try:
                row = parse(ad, car)
            except (KeyError, TypeError, AttributeError):
                row = None
            if row:
                rows.append(row)
        if not (data.get("pagination") or {}).get("next") or not data["listings"]:
            return result(NAME, rows, recognised=seen or total == 0, complete=True, total=total)
    return result(NAME, rows, recognised=seen, complete=False, total=total)
