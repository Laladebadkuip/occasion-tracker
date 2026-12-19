"""Lotus listings from coches.net, a large Spanish car marketplace (dealers and private sellers)."""
import json
import re

from .base import polite_sleep, slug
from ._site import (BlockedError, FetchError, LayoutError, SearchResult, digits, fetch, make_listing, matches_text,
                    result, when)

KEY = "cochesnet"
NAME = "coches.net"
COUNTRIES = ["ES"]
KIND = "marketplace"
NOTES = "Spanish marketplace; its robots.txt allows result pages 2-6 only, and it may refuse plain requests."
BASE = "https://www.coches.net"
LINK = BASE + "/lotus/elise/segunda-mano/"
MAX_PAGES = 6  # robots.txt disallows pg=7 and up
_STATE = re.compile(r'window\.__staticRouterHydrationData\s*=\s*JSON\.parse\("((?:[^"\\]|\\.)*)"\)', re.S)


def state(page):
    """The result block of the page's embedded router state."""
    found = _STATE.search(page)
    try:
        data = json.loads(json.loads('"' + found[1] + '"'))
        block = next(v for v in data["loaderData"].values() if isinstance(v, dict) and "initialResults" in v)
        return block["initialResults"]
    except (TypeError, ValueError, KeyError, StopIteration) as error:
        raise LayoutError(f"{NAME}: the page data was not found") from error


def parse(car, row):
    if not isinstance(row, dict) or not row.get("id") or not row.get("url"):
        return None
    title = row.get("title") or ""
    if not matches_text(car, title):
        return None
    where = row.get("location") or {}
    seller = row.get("seller") or {}
    image = row.get("img")
    return make_listing(
        KEY, row["id"], BASE + row["url"].split("?")[0], title, digits(row.get("price")), mileage=row.get("km"),
        year=row.get("year"), fuel=row.get("fuelType") or "", power=f"{row['hp']} hp" if row.get("hp") else "",
        image=f"{image}/800x600cut/" if image else None, country="ES", city=where.get("cityLiteral") or "",
        seller=(seller.get("name") or "") if row.get("isProfessional") else "",
        listed_at=when(row.get("publicationDate")))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "ES" not in countries or not make:
        return SearchResult()
    path = f"/{make}/{slug(car['model'])}/segunda-mano/" if car.get("model") else f"/{make}/segunda-mano/"
    rows, seen, total, complete = [], 0, None, False
    for number in range(1, min(max_pages, MAX_PAGES) + 1):
        if number > 1:
            polite_sleep()
        try:
            page = fetch(BASE + path + (f"?pg={number}" if number > 1 else ""), NAME)
        except BlockedError:
            raise
        except FetchError as error:
            if number == 1 and "HTTP 404" in str(error):
                return SearchResult()  # the site has no page for this make/model
            raise
        found = state(page)
        items = found.get("items") or []
        total, seen = found.get("totalResults", total), seen + len(items)
        rows += [r for r in (parse(car, i) for i in items) if r]
        if not items or number >= (found.get("totalPages") or 1):
            complete = True
            break
    return result(NAME, rows, recognised=seen or total == 0, complete=complete, total=total)
