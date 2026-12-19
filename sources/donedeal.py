"""DoneDeal listings: Irish classifieds, which also carry Northern Ireland adverts priced in pounds."""
import re
from urllib.parse import quote

from ._site import LayoutError, SearchResult, fetch, make_listing, matches_text, money, next_data, result
from .base import polite_sleep
from ._site import year_of

KEY = "donedeal"
NAME = "DoneDeal"
COUNTRIES = ["IE", "GB"]
KIND = "marketplace"
NOTES = "Irish classifieds; Northern Ireland adverts (priced in GBP) count as GB. No engine power shown."
BASE = "https://www.donedeal.ie"
LINK = f"{BASE}/cars/Lotus/Elise"
MAX_REQUESTS = 12
_FUEL = re.compile(r"\b(Petrol|Diesel|Electric|Hybrid|Plug-in Hybrid|LPG)\b", re.I)


def parse(ad, car):
    """One advert, or None when it is another model or cannot be read."""
    title = ad.get("title") or ""
    info = ad.get("priceInfo") or {}
    if not matches_text(car, title) or not ad.get("friendlyUrl"):
        return None
    amount, currency = (None, "EUR") if info.get("priceOnRequest") else money(info.get("price"))
    meta = ad.get("metaInfo") or []
    cover = (ad.get("gallery") or {}).get("coverImage") or {}
    fuel = next((m[1] for m in (_FUEL.search(x) for x in meta) if m), "")
    version = re.sub(r"\s+", " ", re.sub(re.escape(car.get("model") or "\0"), "",
                     re.sub(re.escape(car.get("make") or "\0"), "", title, flags=re.I), flags=re.I)).strip()
    published = ad.get("publishDate")
    return make_listing(KEY, ad["id"], ad["friendlyUrl"].split("?")[0], title, amount, version=version,
                        mileage=ad.get("mileageInKm"), year=year_of(meta[0] if meta else ""), fuel=fuel.title(),
                        image=cover.get("large") or cover.get("medium"), country="GB" if currency == "GBP" else "IE",
                        city=ad.get("countyTown") or ad.get("county") or "", currency=currency,
                        seller=((ad.get("dealer") or {}).get("name") or ""), listed_at=published / 1000 if published else None)


def search(car, countries, max_pages):
    if not set(COUNTRIES) & set(countries) or not car.get("make"):
        return SearchResult()
    path = f"{BASE}/cars/{quote(car['make'].strip().title())}"
    if re.fullmatch(r"[A-Za-z0-9]+", car.get("model") or ""):
        path += f"/{quote(car['model'].strip().title())}"
    rows, seen, total = [], 0, None
    for number in range(1, max(1, min(max_pages, MAX_REQUESTS)) + 1):
        if number > 1:
            polite_sleep()
        page = fetch(path + (f"?start={start}" if number > 1 else ""), NAME)
        props = next_data(page, NAME).get("props", {}).get("pageProps", {})
        paging = props.get("paging")
        if not isinstance(paging, dict):
            raise LayoutError(f"{NAME}: no search results in the page data")
        ads = props.get("ads") or []
        seen += len(ads)
        total = paging.get("totalResults")
        for ad in ads:
            try:
                row = parse(ad, car)
            except (KeyError, TypeError, AttributeError):
                row = None
            if row and row["country"] in countries:
                rows.append(row)
        start = paging.get("nextFrom") or 0
        if not ads or (paging.get("currentPage") or 1) >= (paging.get("totalPages") or 0):
            return result(NAME, rows, recognised=seen or total == 0, complete=True, total=total)
    return result(NAME, rows, recognised=seen, complete=False, total=total)
