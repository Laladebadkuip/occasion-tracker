"""Collector cars from lesAnciennes (France, with ads from neighbouring countries).

/annonces/<make>/ is one list of server-rendered ad cards (18 a page, cars first, parts after them). Parts are
dropped: a car card states its engine, fuel and mileage or has a year in the title.
"""
import datetime
import re

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import polite_sleep, slug
from ._site import year_of
from ._cardscan import mileage_km

KEY = "lesanciennes"
NAME = "lesAnciennes"
COUNTRIES = ["FR", "BE", "LU", "CH", "DE", "IT", "ES", "NL", "GB"]
KIND = "classic"
NOTES = "French classic-car ads (cars before parts, parts dropped); no colour or power field."
BASE = "https://www.lesanciennes.com"
LINK = BASE + "/annonces/lotus/elise/"
PARTS = re.compile(r"\b(?:pi[eè]ces?|kit|jeu|miniature|manuel|jantes?|carbu|moteur seul|[eé]trier|optiques?)\b", re.I)
FUELS = ("essence", "diesel", "électrique", "electrique", "hybride", "gpl")
GEARS = ("manuelle", "automatique", "robotisée", "séquentielle")


def split_title(title, car):
    """'1997 Lotus Elise 111S S1' -> ('1997 Lotus Elise', '111S S1'); a trailing year is dropped."""
    model = (car.get("model") or "").strip()
    m = re.search(re.escape(model) + r"\b", title, re.I) if model else None
    if not m:
        return title, ""
    rest = re.sub(r"\s*-?\s*(?:19|20)\d{2}\s*$", "", title[m.end():]).strip(" -–—")
    return title[:m.end()].strip(), rest


def parse_cards(page):
    """Dicts of every ad card on the page, cars and parts alike."""
    rows = []
    for card in soup(page).select("div.listing"):
        link = card.select_one('a[href*="/annonce/"]')
        title = text(card, "h3")
        if link is None or not title:
            continue
        specs = [text(i) for i in card.select(".desktop-only .c-specs-item")]
        flag = card.select_one("[data-flag-icon]")
        img = card.select_one("img")
        stamp = re.search(r"Publiée le (\d{2})/(\d{2})/(\d{4})", text(card, ".mobile-only .c-desc"))
        ident = re.search(r"-a(\d+)$", link["href"].rstrip("/"))
        rows.append({"id": ident[1] if ident else None,
                     "url": link["href"].split("?")[0], "title": title, "specs": specs,
                     "price": text(card, ".desktop-only .c-price"), "desc": text(card, ".desktop-only .description"),
                     "country": (flag.get("data-flag-icon") if flag is not None else "").upper(),
                     "city": text(card, ".tag-localisation span:not([data-flag-icon])"),
                     "image": img.get("src") if img is not None else None,
                     "date": stamp.groups() if stamp else None})
    return rows


def is_car(row):
    has_year = re.search(r"\b(?:19|20)\d{2}\b", row["title"]) and not PARTS.search(row["title"])
    return bool(row["specs"] or has_year)


def listing(row, car):
    price, currency = money(row["price"])
    specs = " - ".join(row["specs"])
    if not price or not row["id"]:
        return None
    short, version = split_title(row["title"], car)
    listed = None
    if row["date"]:
        d, mo, y = map(int, row["date"])
        try:
            listed = datetime.datetime(y, mo, d, 12).timestamp()
        except ValueError:
            pass
    lowered = [s.lower() for s in row["specs"]]
    return make_listing(KEY, row["id"], row["url"], short, price, version=version, year=year_of(row["title"]),
                        mileage=mileage_km(specs), fuel=next((s for s in row["specs"] if s.lower() in FUELS), ""),
                        gear=next((s for s, low in zip(row["specs"], lowered) if low in GEARS), ""),
                        image=row["image"], country=row["country"], city=row["city"], currency=currency,
                        listed_at=listed, description=row["desc"] or None)


def search(car, countries, max_pages):
    if not set(COUNTRIES) & set(countries) or not car.get("make"):
        return SearchResult()
    base = f"{BASE}/annonces/{slug(car['make'])}/"
    rows, seen, last, number, finished = [], 0, 1, 1, False
    while number <= max(1, min(max_pages, 12)):
        page = fetch(base if number == 1 else f"{base}?page={number}", NAME)
        cards = parse_cards(page)
        seen += len(cards)
        last = max([last] + [int(n) for n in re.findall(r"\?page=(\d+)", page)])
        for card in cards:
            here = not card["country"] or card["country"] in countries
            if is_car(card) and matches_text(car, card["title"]) and here:
                if (row := listing(card, car)) is not None:
                    rows.append(row)
        if number >= last or not cards:
            finished = True
            break
        number += 1
        polite_sleep()
    return result(NAME, rows, recognised=seen or bool(re.search(r"0 annonce|aucune annonce", page, re.I)),
                  complete=finished)
