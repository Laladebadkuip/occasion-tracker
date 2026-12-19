"""Shared reader for auction houses that run on the Bidpath / GoAuction web platform (Mathewsons, Historics, MPC).

Every site lists its sales on /upcoming-auctions and /auction-results (links carry ?au=<sale id>) and answers
/auction/search/?au=<id>&st=<text> with the matching lots of one sale, rendered on the server. The sites' robots.txt
asks for a crawl-delay of 10 seconds, so requests are spaced that far apart and kept to a dozen per search.
"""
import re
import time

from .base import polite_sleep
from ._site import year_of
from ._site import (LayoutError, SearchResult, fetch, make_lot, matches_text, money, recent, result, soup, text,
                    wants_results, when)

CRAWL_DELAY = 10
MAX_REQUESTS = 12
MAX_UPCOMING = 5
NOT_CARS = re.compile(r"automobilia|motorcycle|motorbike|collectable|porcelain|registrations? only|number plate", re.I)
NOT_A_CAR = re.compile(r"\b(brochure|literature|poster|sign|replica|kit car|model car|scale|wheels?|parts?)\b", re.I)
SOLD = re.compile(r"(?<!not )\bsold\b", re.I)


def sales(page):
    """[(sale id, title, sale date, has_lots)] from a sales calendar page; sales without a catalogue are skipped."""
    out = []
    for item in soup(page).select(".auction-calendar-item"):
        link = next((a["href"] for a in item.select("a[href]") if re.search(r"[?&]au=\d+", a["href"])), None)
        if not link:
            continue
        label = text(item.select_one(".auction-calendar-text") or item)
        ends = re.search(r"Ends:\s*(.{0,32})", label)
        out.append((re.search(r"[?&]au=(\d+)", link)[1], text(item, "h3") or label[:60],
                    when(ends[1] if ends else label), bool(re.search(r"\bLots?:\s*\d", label))))
    return out


def lots(page, key, name, base, sale_id, sale_at, car, now):
    """(rows, cards seen) for one sale's search page."""
    rows, cards = [], 0
    for card in soup(page).select(".auction-lot"):
        link = card.select_one('a[href*="/auction/lot/"]')
        found = re.search(r"[?&]lot=(\d+)", link["href"]) if link else None
        if not found:
            continue
        cards += 1
        try:
            row = lot(card, link, found[1], key, name, base, sale_id, sale_at, car, now)
        except (ValueError, TypeError, KeyError):
            row = None
        if row:
            rows.append(row)
    return rows, cards


def lot(card, link, lot_id, key, name, base, sale_id, sale_at, car, now):
    title_node = card.select_one(".lot-title")
    sub = text(title_node, ".sub-title") if title_node else ""
    for junk in title_node.select(".sub-title, .req-tag"):
        junk.decompose()
    title = re.sub(r"^Lot\s+\w+\s*(?:-\s*)?", "", text(title_node)).strip()
    status = " ".join(text(s) for s in card.select(".auction-lot-text strong")) + " " + sub
    if not matches_text(car, title) or NOT_A_CAR.search(title) or not year_of(title):
        return None
    if re.search(r"withdrawn|not sold|unsold", f"{title} {status}", re.I):
        return None
    est = re.search(r"Estimate[d]?(?: at|:)?\s*(£[\d,]+)\s*-\s*(£[\d,]+)", status, re.I)
    estimate = f"{est[1]} - {est[2]}" if est else ""
    image = card.select_one("img")
    image = re.sub(r"-small\.", "-medium.", image["src"]) if image and image.get("src") else None
    extra = {"year": year_of(title), "seller": name, "country": "GB", "currency": "GBP", "image": image,
             "description": "" if re.search(r"\b(sold|estimate)", sub, re.I) else sub}
    url = f"{base}{link['href'].split('?')[0]}?lot={lot_id}&au={sale_id}"
    if SOLD.search(status):
        if not recent(sale_at):
            return None
        sold = re.search(r"sold(?: for)?\s*£\s*([\d,]+)", status, re.I)
        return make_lot(key, lot_id, url, title, state="sold", price=money(sold[1])[0] if sold else None,
                        price_type="sold", sale_at=sale_at, estimate=estimate, **extra)
    if sale_at and sale_at < now:
        return None  # offered in a sale that has passed and did not sell
    return make_lot(key, lot_id, url, title, state="upcoming", price=money(est[1])[0] if est else None,
                    price_type="estimate", sale_at=sale_at, estimate=estimate, **extra)


def search(car, countries, max_pages, key, name, base):
    """Upcoming catalogues plus the last year's results (only the newest sale unless a full scan is wanted)."""
    words = " ".join(p for p in (car.get("make"), car.get("model")) if p)
    if "GB" not in countries or not words:
        return SearchResult()
    now = time.time()
    calendar = {}
    requests = 0
    for path in ("/upcoming-auctions", "/auction-results"):
        for sale in sales(fetch(base + path, name)):
            calendar.setdefault(sale[0], sale)
        requests += 1
        polite_sleep(CRAWL_DELAY)
    if not calendar:
        raise LayoutError(f"{name}: no sales found on the calendar pages")
    wanted = [s for s in calendar.values() if not NOT_CARS.search(s[1])]
    future = sorted((s for s in wanted if s[3] and (s[2] or 0) >= now), key=lambda s: s[2] or 0)[:MAX_UPCOMING]
    past = sorted((s for s in wanted if s[2] and s[2] < now and recent(s[2])), key=lambda s: -s[2])
    past = past[:(MAX_REQUESTS - requests - len(future)) if wants_results(car) and max_pages > 1 else 1]
    rows, cards = [], 0
    for sale_id, _, sale_at, _ in future + past:
        page = fetch(f"{base}/auction/search/?au={sale_id}&sto=0&pn=1&pp=200&st={words.replace(' ', '+')}", name)
        found, seen = lots(page, key, name, base, sale_id, sale_at, car, now)
        rows += found
        cards += seen + ("No lots found" in page)
        polite_sleep(CRAWL_DELAY)
    upcoming_all = [s for s in wanted if s[3] and (s[2] or 0) >= now]
    return result(name, rows, recognised=cards or not (future + past), complete=len(upcoming_all) <= len(future))
