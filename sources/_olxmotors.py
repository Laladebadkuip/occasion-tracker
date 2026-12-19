"""Shared reader for the OLX Motors sites (Otomoto, Standvirtual, Autovit).

Their search pages embed the whole result list as urql/GraphQL state inside __NEXT_DATA__:
`urqlState[*].data` is a JSON string whose `advertSearch` holds `edges[].node` (title, url, price, parameters, ...).
"""
import json
import re
import datetime
from urllib.parse import quote

from ._site import LayoutError, SearchResult, fetch, make_listing, matches_text, next_data, result
from .base import digits, polite_sleep, slug
from ._site import year_of

MAX_REQUESTS = 12
_FUEL = {"petrol": "Petrol", "diesel": "Diesel", "electric": "Electric", "hybrid": "Hybrid", "plugin-hybrid": "Hybrid",
         "lpg": "LPG", "petrol-lpg": "LPG", "petrol-cng": "CNG", "hydrogen": "Hydrogen"}
_GEAR = {"manual": "Manual", "automatic": "Automatic", "semi-automatic": "Semi-automatic"}


def advert_search(page, name):
    """The `advertSearch` object of a results page."""
    state = next_data(page, name).get("props", {}).get("pageProps", {}).get("urqlState") or {}
    for entry in state.values():
        try:
            data = json.loads(entry["data"]) if isinstance(entry.get("data"), str) else entry.get("data")
        except (ValueError, AttributeError, TypeError):
            continue
        if isinstance(data, dict) and isinstance(data.get("advertSearch"), dict) and "edges" in data["advertSearch"]:
            return data["advertSearch"]
    raise LayoutError(f"{name}: no search results in the page data")


def _timestamp(value):
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_node(source, node, car, country):
    """One advert as a listing, or None when it is another make/model or cannot be read."""
    params = {p.get("key"): p for p in node.get("parameters") or [] if isinstance(p, dict)}
    shown = lambda key: (params.get(key) or {}).get("displayValue") or ""
    raw = lambda key: str((params.get(key) or {}).get("value") or "")
    title = node.get("title") or ""
    if not matches_text(car, title, shown("make") + " " + shown("model")) or not node.get("url") or not node.get("id"):
        return None
    money = (node.get("price") or {}).get("amount") or {}
    version = shown("version")
    if not version:
        version = re.sub(r"\s+", " ", re.sub(re.escape(car.get("model") or "\0"), "",
                         re.sub(re.escape(car.get("make") or "\0"), "", title, flags=re.I), flags=re.I)).strip()
    power = digits(raw("engine_power"))
    seller = node.get("sellerLink") or {}
    location = (node.get("location") or {}).get("city") or {}
    return make_listing(
        source, node["id"], node["url"].split("?")[0], title, digits(money.get("value")), version=version,
        mileage=digits(raw("mileage") or shown("mileage")), year=year_of(shown("year") or shown("first_registration_year")),
        fuel=_FUEL.get(raw("fuel_type"), shown("fuel_type")), gear=_GEAR.get(raw("gearbox"), shown("gearbox")),
        power=f"{power} hp" if power else "", image=((node.get("thumbnail") or {}).get("x2")
                                                    or (node.get("thumbnail") or {}).get("x1")),
        country=country, city=location.get("name") or "",
        seller=(seller.get("name") or "") if (node.get("seller") or {}).get("__typename") == "ProfessionalSeller" else "",
        currency=money.get("currencyCode") or "EUR", listed_at=_timestamp(node.get("createdAt")),
        description=node.get("shortDescription") or None)


def search_site(key, name, base, section, country, car, countries, max_pages):
    """Read /<section>/<make>[/<model>] page by page. Complete when the last page was read."""
    if country not in countries or not car.get("make"):
        return SearchResult()
    path = f"{base}/{section}/{quote(slug(car['make']))}" + (f"/{quote(slug(car['model']))}" if car.get("model") else "")
    rows, recognised, total = [], 0, None
    for number in range(1, max(1, min(max_pages, MAX_REQUESTS)) + 1):
        if number > 1:
            polite_sleep()
        found = advert_search(fetch(path + (f"?page={number}" if number > 1 else ""), name), name)
        edges = found.get("edges") or []
        total = found.get("totalCount")
        recognised += len(edges)
        rows += [r for r in (_safe(parse_node, key, (e or {}).get("node") or {}, car, country) for e in edges) if r]
        offset = (found.get("pageInfo") or {}).get("currentOffset") or 0
        size = (found.get("pageInfo") or {}).get("pageSize") or len(edges)
        if not edges or not isinstance(total, int) or offset + size >= total:
            return result(name, rows, recognised=recognised or total == 0, complete=True, total=total)
    return result(name, rows, recognised=recognised, complete=False, total=total)


def _safe(fn, *args):
    try:
        return fn(*args)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
