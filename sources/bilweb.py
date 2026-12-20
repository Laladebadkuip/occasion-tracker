"""Used cars on Bilweb (Sweden), read from the model page of a make."""
import re

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import FetchError, digits, parse_listed_date, slug
from ._site import year_of

KEY = "bilweb"
NAME = "Bilweb"
COUNTRIES = ["SE"]
KIND = "marketplace"
NOTES = "Swedish dealer stock. Only the first page is read (robots.txt forbids the paging URLs); no colour on the card."
BASE = "https://bilweb.se"
LINK = BASE + "/sok/lotus/elise"

_BUSINESS = re.compile(r"\b(?:AB|HB|KB|Aktiebolag)\b|bil|auto|car|motor|garage|sport|center|trading", re.I)  # never a person's name
_GEAR = {"manuell": "Manual", "automatisk": "Automatic"}
_DATES = {"idag": "today", "igår": "yesterday", "maj": "may"}


def _fuel(label):
    low = label.lower()
    if low.startswith("el/") or "hybrid" in low:
        return "Hybrid"
    return {"bensin": "Petrol", "diesel": "Diesel", "el": "Electric", "etanol": "Ethanol"}.get(low, "")


def _date(label):
    low = (label or "").lower().strip()
    return parse_listed_date(_DATES.get(low, low).replace(" maj", " may"))


def parse(card, car):
    href = next((a["href"] for a in card.select("a[href]") if a["href"].startswith("/") and "outbound" not in str(a.attrs)
                 and re.search(r"-\d{4,}$", a["href"])), "")
    title, subtitle = text(card, "h3"), text(card, "h3 + p")
    if not href or not matches_text(car, title, subtitle):
        return None
    spans = [text(s) for s in card.select("span")]
    mil = next((digits(s) for s in spans if re.fullmatch(r"[\d ]+ mil", s)), None)
    second_span = card.select_one("p > span + span")
    where = second_span.parent if second_span else None
    place = [text(s) for s in where.select("span")] if where else []
    dealer = card.select_one("[data-dealer-name]")
    dealer = dealer["data-dealer-name"] if dealer else ""
    price = next((money(text(p), "SEK")[0] for p in card.select("p") if re.search(r"\d\s*kr$", text(p))), None)
    hp = re.search(r"(\d{2,4})\s?hk", f"{title} {subtitle}", re.I)
    img = card.select_one("img[src^=https]")
    return make_listing(
        KEY, card["data-vehicle-id"], BASE + href, title, price, version=subtitle, currency="SEK", country="SE",
        mileage=mil * 10 if mil is not None else None, year=next((year_of(s) for s in spans if re.fullmatch(r"\d{4}", s)), None),
        fuel=next((_fuel(s) for s in spans if _fuel(s)), ""), gear=next((_GEAR[s.lower()] for s in spans if s.lower() in _GEAR), ""),
        power=f"{hp[1]} hp" if hp else "", image=img["src"] if img else None, city=place[0].rstrip(",") if place else "",
        seller=dealer if _BUSINESS.search(dealer) else "", listed_at=_date(place[1]) if len(place) > 1 else None,
        description=text(card))


def search(car, countries, max_pages):
    if "SE" not in countries or not car.get("make"):
        return SearchResult()
    url = f"{BASE}/sok/{slug(car['make'])}" + (f"/{slug(car['model'])}" if car.get("model") else "")
    try:
        page = fetch(url, NAME)
    except FetchError as error:
        if "HTTP 404" not in str(error):
            raise
        return SearchResult(complete=True)
    tree = soup(page)
    cards = tree.select("div[data-vehicle-id]")
    rows = []
    for card in cards:
        try:
            rows.append(parse(card, car))
        except (KeyError, TypeError, ValueError):
            continue
    info = tree.select_one("#page-data")
    empty = "Inga bilar hittades" in page
    pages = digits(info.get("data-total-pages")) if info else None
    return result(NAME, [r for r in rows if r], recognised=len(cards) or empty,
                  complete=bool(pages is not None and pages <= 1), total=digits(info.get("data-total")) if info else None)
