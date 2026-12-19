"""Anglia Car Auctions: classic car sales (catalogue lots and the last year's results)."""
import re
import time

from .base import polite_sleep
from ._site import year_of
from ._site import (LayoutError, SearchResult, fetch, make_lot, matches_text, money, recent, result, soup, text,
                    wants_results, when)

KEY = "angliacarauctions"
NAME = "Anglia Car Auctions"
COUNTRIES = ["GB"]
KIND = "auction"
NOTES = "Classic sales only (not the Modern sales); each sale page is read whole, so a scan is a few big pages."
BASE = "https://angliacarauctions.co.uk"
LINK = BASE + "/results/Classic"
SALE = re.compile(r"^/(?:auctions|results/Classic)/(\d+)-(\d{2}-[A-Za-z]{3}-\d{4})$")
NOT_A_CAR = re.compile(r"\b(brochure|literature|poster|sign|replica|kit car|model car|scale|wheels?|parts?)\b", re.I)


def sale_links(page, label_filter=True):
    """[(path, sale date)] for sale pages linked from an index page."""
    out = {}
    for a in soup(page).select("a[href]"):
        m = SALE.match(a["href"])
        if m and not (label_filter and re.search(r"automobilia|motorcycle", text(a), re.I)):
            out[a["href"]] = when(m[2])
    return list(out.items())


def photo(node):
    m = re.search(r"url\('([^']+)'\)", node.get("style", "")) if node is not None else None
    return BASE + m[1].replace("_sm.", "_lg.") if m and "/images/lots/" in m[1] else None


def cards(page, sale_at, car, now):
    """(rows, number of lot cards) for one sale page; both the results and the catalogue layout are read."""
    rows, seen = [], 0
    for card in soup(page).select("a.card[href*='~'], div.col-xl-4.d-flex.flex-column"):
        link = card if card.name == "a" else card.select_one("a[href*='~']")
        found = re.search(r"/(?:auctions|results/Classic)/[^/]+/(\d+~\d+)-", link["href"]) if link else None
        title = text(card, "h3, .card-title")
        if not found or not title:
            continue
        seen += 1
        if not matches_text(car, title) or NOT_A_CAR.search(title):
            continue
        body = text(card, "p, h4")
        bought = re.search(r"Result inc Premium:\s*£\s*([\d,]+)", body)
        guide = re.search(r"Estimate:\s*£\s*([\d,]+)\s*-\s*£\s*([\d,]+)", body)
        extra = {"year": year_of(title), "seller": NAME, "country": "GB", "currency": "GBP",
                 "estimate": f"£{guide[1]} - £{guide[2]}" if guide else ""}
        url = f"{BASE}{link['href']}"
        image = photo(card.select_one("[style*='/images/lots/']"))
        if sale_at < now:
            if bought and "Sold" in text(card, ".badge") and recent(sale_at):
                rows.append(make_lot(KEY, found[1], url, title, state="sold", price=money(bought[1])[0],
                                     price_type="sold", sale_at=sale_at, image=image, **extra))
        else:
            rows.append(make_lot(KEY, found[1], url, title, state="upcoming", sale_at=sale_at, image=image,
                                 price=money(guide[1])[0] if guide else None, price_type="estimate", **extra))
    return rows, seen


def search(car, countries, max_pages):
    if "GB" not in countries:
        return SearchResult()
    now = time.time()
    current = sale_links(fetch(BASE + "/auctions", NAME))
    polite_sleep()
    done = sale_links(fetch(BASE + "/results/Classic", NAME), label_filter=False)
    if not current and not done:
        raise LayoutError(f"{NAME}: no sales found")
    open_sales = sorted(((p, d) for p, d in current if d and d >= now - 86400), key=lambda x: x[1])
    upcoming = open_sales[:5]
    old = sorted(((p, d) for p, d in done if d and d < now and recent(d)), key=lambda x: -x[1])
    old = old[:5 if wants_results(car) and max_pages > 1 else 1]
    rows, seen = [], 0
    for path, sale_at in upcoming + old:
        polite_sleep()
        found, count = cards(fetch(BASE + path, NAME), sale_at, car, now)
        rows += found
        seen += count
    return result(NAME, rows, recognised=seen or not (upcoming + old), complete=len(upcoming) == len(open_sales))
