"""Lots from H&H Classics (UK): upcoming auctions with estimates and the results of the last year.

/makes-and-models/<make>/ is one server-rendered page of vehicle cards. The card says "Sold for £9,500", "Sold" or an
estimate; the lot page gives the sale date and tells whether it sold, so matching sold lots are read one by one.
"""
import re

from ._site import (FetchError, BlockedError, SearchResult, fetch, make_lot, matches_text, money, recent, result, soup,
                    text, wants_results, when)
from .base import polite_sleep, slug
from ._site import year_of

KEY = "handh"
NAME = "H&H Classics"
COUNTRIES = ["GB"]
KIND = "auction"
NOTES = "UK classic car auctions: upcoming lots (low estimate) and sold results of the last year; no mileage or colour."
BASE = "https://handh.co.uk"
LINK = BASE + "/makes-and-models/lotus/lotus-elise/"
MAX_DETAILS = 10


def split_title(title, car):
    """'1971 Lotus Elan +2 S 130' -> ('1971 Lotus Elan', '+2 S 130')."""
    m = re.search(re.escape((car.get("model") or "").strip()) + r"\b", title, re.I) if car.get("model") else None
    return (title[:m.end()].strip(), title[m.end():].strip(" -–—·")) if m else (title, "")


def parse_cards(page):
    """[(id, url, title, subtitle, status, price text, image)] of every vehicle card."""
    rows = []
    for card in soup(page).select("div.vehicle_card"):
        link = card.select_one('a[href*="/vehicles/"]')
        head = card.select_one("h3")
        if link is None or head is None:
            continue
        parts = list(head.stripped_strings)
        price = card.select_one(".vehicle_card-price")
        enquire = card.select_one('a[href*="vehicle="]')
        ident = re.search(r"vehicle=(\d+)", enquire["href"]) if enquire else None
        img = card.select_one("img")
        rows.append((ident[1] if ident else link["href"].rstrip("/").rsplit("/", 1)[-1], link["href"],
                     " ".join(parts[0].split()), " ".join(parts[1:]), (price.get("attr-status") if price else "") or "",
                     text(price), img.get("src") if img is not None else None))
    return rows


def parse_lot(page):
    """(sale date as unix time, True/False for 'the lot page says sold') from a lot page."""
    s = soup(page)
    date = when(text(s.select_one(".listing_head p.p20")))
    head = s.select_one("h1")
    flag = text(head.parent.parent.select_one("p.gold-text")) if head is not None else ""
    return date, flag.lower().startswith("sold")


def search(car, countries, max_pages):
    if "GB" not in countries or not car.get("make"):
        return SearchResult()
    page = fetch(f"{BASE}/makes-and-models/{slug(car['make'])}/", NAME)
    cards = parse_cards(page)
    lots, sold = [], []
    for ident, url, title, sub, status, price_text, image in cards:
        if not matches_text(car, title):
            continue
        short, version = split_title(title, car)
        base = dict(version=version, year=year_of(title), image=image, country="GB", seller=NAME,
                    description=sub or None, currency="GBP")
        low = re.search(r"Estimate\s*(£[\d,]+)\s*-\s*(£[\d,]+)", price_text)
        if low:
            lots.append(make_lot(KEY, ident, url, short, state="upcoming", price=money(low[1])[0],
                                 price_type="estimate", estimate=f"{low[1]} - {low[2]}", **base))
        elif status.lower().startswith("sold") or price_text.lower().startswith("sold"):
            sold.append((ident, url, short, base, money(price_text)[0] if "£" in price_text else None))
    results = []
    for ident, url, short, base, price in sold[:MAX_DETAILS]:
        polite_sleep()
        try:
            date, did_sell = parse_lot(fetch(url, NAME))
        except BlockedError:
            raise
        except FetchError:
            continue
        if did_sell and date and recent(date):
            results.append((date, make_lot(KEY, ident, url, short, state="sold", price=price, price_type="sold",
                                           sale_at=date, **base)))
    if results and not wants_results(car):
        newest = max(d for d, _ in results)
        results = [r for r in results if r[0] == newest]
    paged = bool(re.search(r"[?&]page=\d", page))
    return result(NAME, lots + [lot for _, lot in results], recognised=len(cards), complete=not paged)
