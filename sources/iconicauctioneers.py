"""Lots from Iconic Auctioneers (formerly Silverstone Auctions and CCA): live sales plus last year's results.

Every sale has a server-rendered catalogue at <sale>/ipp-100 (page-2/ipp-100 ...), 100 lots a page. A lot card gives
title, lot number and (in the image alt) "-Sold" or "-For Sale"; price, estimate, colour and mileage are only on the
lot page, which is read for matching lots only. The past-sales list comes from the site's own archive endpoint.
"""
import json
import re

from ._site import (BlockedError, FetchError, LayoutError, SearchResult, fetch, make_lot, matches_text, recent, result,
                    soup, text, wants_results, when)
from .base import polite_sleep
from ._site import year_of

KEY = "iconicauctioneers"
NAME = "Iconic Auctioneers"
COUNTRIES = ["GB"]
KIND = "auction"
NOTES = ("UK classic car sales: upcoming catalogues (low estimate) and results of the last year; "
         "online timed sales are not read; lot pages are read for matching lots.")
BASE = "https://www.iconicauctioneers.com"
LINK = BASE + "/auction/archive-auctions-cars"
UPCOMING = BASE + "/auction/upcoming-auctions-cars"
ARCHIVE_API = BASE + "/index.php?option=com_calendar&format=json&task=archive.filterAuctions"
SALE = re.compile(r'href="(https://www\.iconicauctioneers\.com/[^"/]+/(20\d\d-\d\d-\d\d)/ipp-100)"')
PER_PAGE = 100
MAX_SALES = 12
MAX_REQUESTS = 30
MILE = 1.609344


def split_title(title, car):
    """'1998 Lotus Elise Series 1 RS160' -> ('1998 Lotus Elise', 'Series 1 RS160')."""
    m = re.search(re.escape((car.get("model") or "").strip()) + r"\b", title, re.I) if car.get("model") else None
    if not m:
        return title, ""
    return title[:m.end()].strip(), title[m.end():].strip(" -–—·♢")


def parse_cards(page):
    """[(lot id, url, title, lot number, state word, image, description)] of one catalogue page."""
    rows = []
    for card in soup(page).select("div.lotListing"):
        link, img = card.select_one("a[data-lot-id]"), card.select_one("img")
        if link is None or not link.get("href"):
            continue
        alt = (img.get("alt") if img is not None else "") or ""
        state = "sold" if alt.endswith("-Sold") else "forsale" if alt.endswith("-For Sale") else ""
        info = card.select_one(".info")
        lot = re.search(r"Lot Number:\s*(\d+)", text(info))
        desc = text(info.select_one("p:not(.small):not(.text-grey-4)")) if info is not None else ""
        rows.append((link["data-lot-id"], link["href"].split("?")[0], text(info, "h4").strip(" ♢"),
                     lot[1] if lot else "", state, (img.get("src") if img is not None else None), desc))
    return rows


def parse_lot(page):
    """What only the lot page states: price, estimate, colour, mileage, large image."""
    body = text(soup(page).select_one("body")) or ""
    out = {"price": None, "low": None, "estimate": "", "color": None, "mileage": None, "image": None}
    if m := re.search(r"Sold for:?\s*£\s?([\d,]+)", body):
        out["price"] = int(m[1].replace(",", ""))
    if m := re.search(r"ESTIMATE:\s*(£\s?[\d,]+)\s*-\s*(£\s?[\d,]+)", body):
        out["estimate"] = f"{m[1]} - {m[2]}".replace("£ ", "£")
        out["low"] = int(re.sub(r"\D", "", m[1]))
    if m := re.search(r"BODY COLOUR\s+(.+?)\s+(?:DRIVE|REG NUMBER|ODOMETER|LOT DETAILS)", body):
        out["color"] = m[1].strip()
    if m := re.search(r"ODOMETER READING\s+([\d,]+)\s*(miles?|km|kilomet\w+)", body, re.I):
        n = int(m[1].replace(",", ""))
        out["mileage"] = n if m[2].lower().startswith(("km", "kilo")) else round(n * MILE)
    og = re.search(r'property="og:image"\s+content="([^"]+)"', page)
    out["image"] = og[1] if og else None
    return out


class _Reader:
    def __init__(self, car, max_pages):
        self.car, self.max_pages, self.requests, self.cards, self.rows = car, max_pages, 0, 0, []
        self.missed = False  # a matching lot whose page could not be read

    def get(self, url):
        if self.requests >= MAX_REQUESTS:
            return None
        if self.requests:
            polite_sleep()
        self.requests += 1
        return fetch(url, NAME)

    def sale(self, url, day, upcoming):
        """Read one catalogue; True if every page of it was read."""
        sale_at = when(day)
        for number in range(1, min(self.max_pages, 3) + 1):
            page = self.get(url if number == 1 else url.replace("/ipp-100", f"/page-{number}/ipp-100"))
            if page is None:
                return False
            cards = parse_cards(page)
            self.cards += len(cards)
            for card in cards:
                self.add(card, sale_at, upcoming)
            if len(cards) < PER_PAGE:
                return True
        return False

    def add(self, card, sale_at, upcoming):
        lot_id, url, title, lot, word, image, desc = card
        if not matches_text(self.car, title):
            return
        if upcoming and word == "forsale":
            state = "upcoming"
        elif word == "sold" and recent(sale_at):
            state = "sold"
        elif word == "forsale" and not upcoming:
            state = "available"
        else:
            return
        info = {}
        try:
            if page := self.get(url):
                info = parse_lot(page)
        except BlockedError:
            raise
        except FetchError:
            pass
        if not info:  # keep what an earlier scan stored instead of overwriting it with blanks
            self.missed = True
            return
        title_short, version = split_title(title, self.car)
        big = (image or "").replace("/medium/", "/xlarge/") or None
        kind = "estimate" if state != "sold" else "sold"
        self.rows.append(make_lot(
            KEY, lot_id, url, title_short, state=state, price=info.get("price" if state == "sold" else "low"),
            price_type=kind, sale_at=sale_at,
            estimate=info.get("estimate", ""), version=version, year=year_of(title), mileage=info.get("mileage"),
            image=info.get("image") or big, country="GB", seller=NAME, color=info.get("color"), description=desc,
            currency="GBP"))


def past_sales(full):
    """(url, date) of the car sales of the last year to read, newest first (only the newest one unless full)."""
    sales = None
    if full:
        try:
            body = {"layout": "cars", "per_page": "50", "current_page": 1}
            data = json.loads(fetch(ARCHIVE_API, NAME, json_body=body))
            sales = [(f"{BASE}/{x['auction_url']}", x["auction_date"]) for x in data["auctions"]
                     if x.get("auction_category") == "CAR" and x.get("auction_url") and x.get("auction_date")]
        except BlockedError:
            raise
        except (FetchError, ValueError, KeyError, TypeError):
            sales = None
    if sales is None:
        sales = SALE.findall(fetch(LINK, NAME))
    sales = sorted({s for s in sales if recent(when(s[1]))}, key=lambda s: s[1], reverse=True)
    return sales[:MAX_SALES] if full else sales[:1]


def search(car, countries, max_pages):
    if "GB" not in countries:
        return SearchResult()
    page = fetch(UPCOMING, NAME)
    upcoming = sorted(set((u, d) for u, d in SALE.findall(page)), key=lambda s: s[1])
    if not upcoming and not re.search(r"no (?:upcoming|auctions)|check back|coming soon", page, re.I) \
            and "AUCTION DATE" not in page:
        raise LayoutError(f"{NAME}: the upcoming sales page was not recognised")
    reader = _Reader(car, max_pages)
    complete = True
    for url, day in upcoming:
        complete = reader.sale(url, day, True) and complete
    full = wants_results(car)
    past = past_sales(full)
    for url, day in past:
        reader.sale(url, day, False)
    # Unsold lots still on offer sit in all past sales, which are only read in full once a day.
    complete = complete and full and not reader.missed
    return result(NAME, reader.rows, recognised=reader.cards or (not upcoming and not past), complete=complete)
