"""Brightwells classic car auctions (online sales from Leominster)."""
import base64
import datetime
import json
import re
import time
from urllib.parse import quote_plus

from .base import polite_sleep
from ._site import year_of
from ._site import (FetchError, LayoutError, SearchResult, fetch, make_lot, matches_text, money, recent, result, soup, text,
                    wants_results, when)

KEY = "brightwells"
NAME = "Brightwells"
COUNTRIES = ["GB"]
KIND = "auction"
NOTES = "Classic Cars and Motorcycles sales; catalogue lots appear only once the sale's catalogue is published."
BASE = "https://www.brightwells.com"
LINK = BASE + "/classic-motoring/past-results/"
NOT_CARS = re.compile(r"commercial|motorhome|plant|plate", re.I)
NOT_A_CAR = re.compile(r"\b(brochure|literature|poster|sign|replica|kit car|model car|scale|wheels?|parts?)\b", re.I)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def past_sales(page):
    """[(sale id, sale date)] from the past results table."""
    out = []
    for row in soup(page).select("tr"):
        link = row.select_one('a[href^="/classic-motoring/sale/"]')
        if link and not NOT_CARS.search(text(row.select_one("td"))):
            out.append((link["href"].rsplit("/", 1)[1], when(text(link))))
    return out


def open_sales(page, now):
    """[(sale id, sale date)] of sales still to come; the cards show day and month only."""
    out = {}
    for card in soup(page).select("article.sale-card"):
        link = card.select_one('a.sale-card__link[href^="/classic-motoring/sale/"]')
        month = text(card, ".sale-card__date-month")[:3].lower()
        if not link or NOT_CARS.search(text(card, ".sale-card__title")) or month not in MONTHS:
            continue
        year = datetime.datetime.fromtimestamp(now).year
        day = when(f"{text(card, '.sale-card__date-day')} {month} {year}")
        day = day if day and day >= now - 86400 else when(f"{text(card, '.sale-card__date-day')} {month} {year + 1}")
        out[link["href"].rsplit("/", 1)[1]] = day
    return sorted(out.items(), key=lambda x: x[1] or 0)


def iso(value):
    try:
        return datetime.datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def photo(node):
    """The lot picture at a larger size: the image address holds a small JSON recipe that names the size."""
    url = node.get("data-url") if node is not None else None
    try:
        recipe = json.loads(base64.b64decode(url.rsplit("/", 1)[1] + "=="))
        recipe["edits"]["resize"].update(width=800, height=600)
        return url.rsplit("/", 1)[0] + "/" + base64.b64encode(json.dumps(recipe).encode()).decode()
    except (AttributeError, IndexError, KeyError, ValueError):
        return url


def lots(page, sale_id, car, now):
    """(rows, lot cards seen) of one sale page."""
    rows, seen = [], 0
    for li in soup(page).select("li.js-lot"):
        lot_id, title = li.get("data-lotid"), text(li, "h3")
        if not lot_id or not title:
            continue
        seen += 1
        body = text(li, ".ui-listings__body")
        if not matches_text(car, title) or NOT_A_CAR.search(title) or not year_of(title):
            continue
        start, end = iso(li.get("data-start")), iso(li.get("data-end"))
        hammer = re.search(r"Sale Price:\s*£\s*([\d,]+)", body)
        guide = re.search(r"Est:\s*£\s*([\d,]+)\s*-\s*£?\s*([\d,]+)", body)
        bid = re.search(r"Current bid:\s*£\s*([\d,]+)", body)
        extra = {"year": year_of(title), "seller": NAME, "country": "GB", "currency": "GBP",
                 "image": photo(li.select_one("[data-url]")), "sale_at": end,
                 "description": text(li, ".ui-listings__lot-description"),
                 "estimate": f"£{guide[1]} - £{guide[2]}" if guide else ""}
        url = f"{BASE}/classic-motoring/sale/{sale_id}/lot/{lot_id}"
        if end and end < now:
            if hammer and recent(end):
                rows.append(make_lot(KEY, lot_id, url, title, state="sold", price=money(hammer[1])[0],
                                     price_type="sold", **extra))
        elif start and start > now:
            rows.append(make_lot(KEY, lot_id, url, title, state="upcoming", price=money(guide[1])[0] if guide else None,
                                 price_type="estimate", **extra))
        else:
            rows.append(make_lot(KEY, lot_id, url, title, state="live", price=money(bid[1])[0] if bid else None,
                                 price_type="bid", **extra))
    return rows, seen


def search(car, countries, max_pages):
    if "GB" not in countries or not car.get("make"):
        return SearchResult()
    now = time.time()
    keyword = quote_plus(car.get("model") or car["make"])  # several words are matched as a phrase
    all_future = open_sales(fetch(BASE + "/classic-motoring/", NAME), now)
    future = all_future[:4]
    polite_sleep()
    old = past_sales(fetch(BASE + "/classic-motoring/past-results/", NAME))
    if not old and not future:
        raise LayoutError(f"{NAME}: no sales found")
    old = sorted(((i, d) for i, d in old if d and d < now and recent(d)), key=lambda x: -x[1])
    old = old[:8 if wants_results(car) and max_pages > 1 else 1]
    rows, seen = [], 0
    for sale_id, _ in future + old:
        polite_sleep()
        try:
            page = fetch(f"{BASE}/classic-motoring/sale/{sale_id}?keyword={keyword}&pageSize=100", NAME)
        except FetchError as error:
            if "HTTP 404" not in str(error):
                raise
            seen += 1  # the site answers 404 when a published catalogue has no lot for the keyword
            continue
        found, count = lots(page, sale_id, car, now)
        rows += found
        seen += count + ("No lots found" in page)
    return result(NAME, rows, recognised=seen or not (future + old), complete=len(future) == len(all_future))
