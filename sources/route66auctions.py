"""Live auctions from Route 66 Auctions (Dutch-language WooCommerce site, cars from Belgium and neighbours).

The search lists products without price or status, so each matching product page is read: it shows the closing time
(data-time, Amsterdam), the bid count and current bid, and "VEILING IS AFGELOPEN" for ended auctions. Ended auctions
state no result price, so they are skipped.
"""
import datetime
import re
import time
import urllib.parse
import zoneinfo

from ._site import (BlockedError, FetchError, SearchResult, fetch, make_lot, matches_text, money, result, soup, text)
from .base import polite_sleep
from ._site import year_of

KEY = "route66auctions"
NAME = "Route 66 Auctions"
COUNTRIES = ["BE", "NL", "DE", "LU", "FR", "GB", "AT", "CH", "IT", "ES"]
KIND = "auction"
NOTES = "Live online auctions only (price = current bid, none before the first bid); ended auctions show no result."
BASE = "https://www.route66auctions.com"
LINK = BASE + "/nl/?s=lotus+elise&post_type=product"
MAX_PRODUCTS = 10
COUNTRY = {"belgië": "BE", "nederland": "NL", "duitsland": "DE", "luxemburg": "LU", "frankrijk": "FR",
           "verenigd koninkrijk": "GB", "engeland": "GB", "oostenrijk": "AT", "zwitserland": "CH", "italië": "IT",
           "spanje": "ES"}
FUEL = (("benzine", "Benzine"), ("diesel", "Diesel"), ("elektr", "Elektrisch"))


def parse_cards(page):
    """[(post id, url, title)] of every product in the search results."""
    rows = []
    for card in soup(page).select("div.product[id^=post-]"):
        link = card.select_one("a[href*='/artikel/']")
        if link is not None:
            rows.append((card["id"][5:], link["href"], text(link, "h2")))
    return rows


def next_page(page):
    link = soup(page).select_one("a.next.page-numbers")
    return link.get("href") if link is not None else None


def parse_product(page, now):
    """Fields of one live lot, or None when the auction has ended or is not readable."""
    s = soup(page)
    if "veiling is afgelopen" in text(s.select_one("body")).lower():
        return None
    clock = s.select_one("[data-time][data-zone]")
    if clock is None:
        return None
    try:
        close = datetime.datetime.strptime(clock["data-time"], "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=zoneinfo.ZoneInfo(clock["data-zone"])).timestamp()
    except (ValueError, zoneinfo.ZoneInfoNotFoundError):
        return None
    if close < now:
        return None
    count = text(s, ".auction-bid-count_")
    bids = int(count) if count.isdigit() else 0
    bid = money(text(s, ".json_current_bid"))[0] if bids else None
    panel = s.select_one("#tab-description")
    body = text(panel).removeprefix("Beschrijving").strip() if panel is not None else ""
    where = re.search(r"bevindt zich[^.]{0,80}? in ([^.]+)\.", body)
    city = country = ""
    if where:
        parts = [p.strip() for p in where[1].split(",")]
        country = COUNTRY.get(parts[-1].lower(), "")
        city = re.sub(r"^de provincie ", "", parts[0], flags=re.I) if len(parts) > 1 else ""
    km = re.search(r"(?:Kilometerstand:?\s*|\b)(\d[\d. ]{2,8})\s*km\b", body, re.I)
    miles = re.search(r"(\d[\d. ]{2,8})\s*(?:mijl|miles)\b", body, re.I)
    mileage = None
    if km:
        mileage = int(re.sub(r"\D", "", km[1]))
    elif miles:
        mileage = round(int(re.sub(r"\D", "", miles[1])) * 1.609344)
    power = re.search(r"(\d{2,4})\s*pk\b", body, re.I)
    lowered = body.lower()
    images = [i.get("src") or i.get("data-src") or "" for i in s.select("img")]
    return {"close": close, "bid": bid, "city": city, "country": country, "mileage": mileage, "description": body[:600],
            "power": f"{power[1]} hp" if power else "", "gear": "Handgeschakeld" if "handgeschakeld" in lowered else "",
            "fuel": next((label for key, label in FUEL if key in lowered), ""),
            "image": next((i for i in images if "/wp-content/uploads/" in i and "logo" not in i.lower()), None)}


def search(car, countries, max_pages):
    if not set(COUNTRIES) & set(countries) or not car.get("make"):
        return SearchResult()
    query = f"{car['make']} {car.get('model') or ''}".strip().lower()
    url = f"{BASE}/nl/?s={urllib.parse.quote_plus(query)}&post_type=product"
    cards, pages, recognised, more = [], 0, 0, None
    while url and pages < max(1, min(max_pages, 4)):
        page = fetch(url, NAME)
        pages += 1
        found = parse_cards(page)
        recognised += len(found) or bool(re.search(r"niets gevonden|geen (?:resultaten|producten)", page, re.I))
        cards += found
        url = more = next_page(page)
        if url:
            polite_sleep()
    todo = [c for c in cards if matches_text(car, c[2])]
    rows, skipped = [], len(todo) > MAX_PRODUCTS
    for ident, link, title in todo[:MAX_PRODUCTS]:
        polite_sleep()
        try:
            info = parse_product(fetch(link, NAME), time.time())
        except BlockedError:
            raise
        except FetchError:
            skipped = True
            continue
        if info is None or (info["country"] and info["country"] not in countries):
            continue
        head, _, year = title.partition("|")
        model = (car.get("model") or "").strip()
        m = re.search(re.escape(model) + r"\b", head, re.I) if model else None
        short = head[:m.end()].strip() if m else head.strip()
        rows.append(make_lot(KEY, ident, link, short, state="live", price=info["bid"], price_type="bid",
                             sale_at=info["close"], version=head[m.end():].strip() if m else "", year=year_of(year),
                             mileage=info["mileage"], power=info["power"], gear=info["gear"], fuel=info["fuel"],
                             image=info["image"], country=info["country"], city=info["city"], seller="",
                             description=info["description"], currency="EUR"))
    return result(NAME, rows, recognised=recognised, complete=not more and not skipped)
