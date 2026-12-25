"""Lotus listings from Annonces-Automobile, a French marketplace (mostly dealers, a few of them in Belgium)."""
import re

from .base import polite_sleep, slug
from ._site import (FetchError, SearchResult, digits, fetch, ld_json, make_listing, matches_text, money, result, soup,
                    text, year_of)

KEY = "annoncesauto"
NAME = "Annonces-Automobile"
COUNTRIES = ["FR", "BE"]
KIND = "marketplace"
NOTES = "French classifieds, 25 adverts a page; no advert date or description on the result cards."
BASE = "https://www.annonces-automobile.com"
LINK = BASE + "/l-bm/lotus/elise"
MAX_REQUESTS = 12
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
_FUEL = {"ess.": "Essence", "dies.": "Diesel", "élec.": "Électrique", "hyb.": "Hybride"}
_GEAR = {"bvm": "Manuelle", "bva": "Automatique"}
_GONE = re.compile(r"\b(?:vendue?|réservée?|reservee?)\b(?! avec)", re.I)


def offers(page):
    """The advert data the page embeds for search engines, by advert number."""
    found = {}
    for block in ld_json(page):
        if block.get("@type") != "ItemList":
            continue
        for entry in block.get("itemListElement") or []:
            ident = re.search(r"/d/(\d+)", entry.get("url") or "")
            if ident:
                found[ident[1]] = entry.get("item") or {}
    return found


def place(label):
    """'Lons, (64) Pyrenees Atlantiques' -> ('Lons', 'FR'); 'Loncin, (Blg.) Belgique' -> ('Loncin', 'BE')."""
    m = re.match(r"(.*?),\s*\(([^)]*)\)\s*(.*)$", label)
    if not m:
        return "", ""
    country = "BE" if m[3].strip() == "Belgique" else "FR" if re.fullmatch(r"\d{2,3}|2[AB]", m[2]) else ""
    return m[1].strip(), country


def spec(card, icon):
    mark = card.select_one(f".greybloc i.{icon}")
    return text(mark.parent) if mark else ""


def parse(car, card, data):
    link = card.select_one('h3 a[href^="/d/"]')
    ident = re.fullmatch(r"/d/(\d+)", link["href"].split("?")[0]) if link else None
    title = text(link)
    badges = " ".join(text(b) for b in card.select(".card-badge, .badge"))
    offer = data.get(ident[1], {}).get("offers") or {} if ident else {}
    if not ident or not matches_text(car, title) or _GONE.search(f"{title} {badges}"):
        return None
    if offer.get("availability", "InStock").rsplit("/", 1)[-1] != "InStock":
        return None
    price, currency = money(text(card, ".h4")) if "€" in text(card, ".h4") else (None, "EUR")
    where = card.select_one("em.fa-map-pin")
    city, country = place(" ".join(str(where.next_sibling or "").split()) if where else "")
    picture = card.select_one("img")
    image = data.get(ident[1], {}).get("image") or (picture.get("src") if picture else "")
    colour = next(iter(spec(card, "fa-palette").split(" Intérieur")), "")
    fuel, gear = spec(card, "fa-gas-pump"), spec(card, "fa-gears")
    return make_listing(
        KEY, ident[1], BASE + ident[0], title, price, currency=currency,
        version=text(link, "span.fw-bold"), year=year_of(spec(card, "fa-calendar")),
        mileage=digits(spec(card, "fa-gauge")), fuel=_FUEL.get(fuel.lower(), fuel), gear=_GEAR.get(gear.lower(), gear),
        color=None if colour.lower() in ("", "inconnu") else colour,
        image=image if str(image).startswith("https") else None, country=country, city=city,
        seller=text(card, "span.text-dark.fw-semibold"))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if not set(COUNTRIES) & set(countries) or not make:
        return SearchResult()
    path = f"/l-bm/{make}/{slug(car['model'])}" if car.get("model") else f"/l-b/{make}"
    rows, seen, total, complete, empty = [], set(), None, False, False
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep()
        try:
            page = fetch(BASE + path + (f"?pg={number}" if number > 1 else ""), NAME,
                         headers={"User-Agent": USER_AGENT})
        except FetchError as error:
            if number == 1 and "HTTP 404" in str(error):
                return SearchResult()  # the site has no page for this make/model
            raise
        doc = soup(page)
        heading = f"{text(doc.title)} {text(doc, 'h1')}"
        stated = re.search(r"(\d+) annonces?\b", text(doc.title))
        total = int(stated[1]) if stated else total
        empty = empty or total == 0 or "Aucune annonce" in heading
        data = offers(page)
        cards = doc.select("div.annlisting")
        new = [c for c in cards if c.select_one('h3 a[href^="/d/"]')
               and c.select_one('h3 a[href^="/d/"]')["href"] not in seen]
        seen.update(c.select_one('h3 a[href^="/d/"]')["href"] for c in new)
        rows += [r for r in (parse(car, c, data) for c in new) if r]
        complete = empty or (total is not None and len(seen) >= total)
        if complete or not new:
            break
    return result(NAME, rows, recognised=len(seen) or empty, complete=complete, total=total)
