"""DBA listings: the Danish classifieds site (FINN/Schibsted mobility platform), read from the search-page state."""
import base64
import json
import re
from urllib.parse import quote

from ._site import LayoutError, SearchResult, fetch, make_listing, matches_text, result
from .base import polite_sleep


KEY = "dba"
NAME = "DBA"
COUNTRIES = ["DK"]
KIND = "marketplace"
NOTES = "Danish classifieds (cars from dealers and private sellers); free-text search, so few results for rare cars."
BASE = "https://www.dba.dk"
LINK = f"{BASE}/mobility/search/car?q=lotus%20elise"
MAX_REQUESTS = 12


def _search_state(page):
    """The `search` query of the page: docs plus metadata. Its base64 JSON sits in data-react-query-state."""
    for raw in re.findall(r'<script[^>]*data-react-query-state[^>]*>(.*?)</script>', page, re.S):
        try:
            state = json.loads(base64.b64decode(raw).decode("utf-8"))
        except ValueError:
            continue
        for query in state.get("queries") or []:
            data = (query.get("state") or {}).get("data")
            if isinstance(data, dict) and isinstance(data.get("docs"), list) and isinstance(data.get("metadata"), dict):
                return data
    raise LayoutError(f"{NAME}: no search results in the page data")


def parse(doc, car):
    if doc.get("type") != "motor" or not matches_text(car, doc.get("make"), doc.get("model"), doc.get("model_specification")):
        return None
    price = doc.get("price") or {}
    km = doc.get("mileage")
    if km is not None and doc.get("mileage_unit") == "MILE":
        km = round(km * 1.609344)
    return make_listing(KEY, doc["id"], doc["canonical_url"].split("?")[0], f"{doc['make']} {doc['model']}", price.get("amount"),
                        version=" ".join((doc.get("model_specification") or "").split()), mileage=km, year=doc.get("year"),
                        fuel=doc.get("fuel") or "", gear=doc.get("transmission") or "",
                        image=(doc.get("image") or {}).get("url"), country="DK", city=doc.get("location") or "",
                        seller=doc.get("organisation_name") or "", currency=price.get("currency_code") or "DKK",
                        listed_at=(doc.get("timestamp") or 0) / 1000 or None)


def search(car, countries, max_pages):
    if "DK" not in countries or not car.get("make"):
        return SearchResult()
    query = quote(f"{car['make']} {car.get('model') or ''}".strip())
    rows, seen, total = [], 0, None
    for number in range(1, max(1, min(max_pages, MAX_REQUESTS)) + 1):
        if number > 1:
            polite_sleep()
        data = _search_state(fetch(f"{BASE}/mobility/search/car?q={query}" + (f"&page={number}" if number > 1 else ""), NAME))
        meta = data["metadata"]
        seen += len(data["docs"])
        total = meta.get("num_results")
        for doc in data["docs"]:
            try:
                row = parse(doc, car)
            except (KeyError, TypeError, AttributeError):
                row = None
            if row:
                rows.append(row)
        if not data["docs"] or number >= ((meta.get("paging") or {}).get("last") or 0):
            return result(NAME, rows, recognised=seen or total == 0, complete=True, total=total)
    return result(NAME, rows, recognised=seen, complete=False, total=total)
