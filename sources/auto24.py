"""Used cars on Auto24 (Estonia), read from the result list of a make."""
import re

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import digits, polite_sleep
from ._site import year_of

KEY = "auto24"
NAME = "Auto24"
COUNTRIES = ["EE"]
KIND = "marketplace"
NOTES = "Estonian classifieds; only makes with a known id are searched. No seller, city or colour on the cards."
BASE = "https://www.auto24.ee"
LINK = BASE + "/kasutatud/nimekiri.php?bn=2&a=100&b=29"
# Ids of the make list on the site's own search form.
MAKES = {"alfa romeo": 9, "audi": 2, "bmw": 4, "ferrari": 70, "ford": 7, "honda": 1, "jaguar": 36, "lotus": 29, "mazda": 6,
         "mercedes-benz": 12, "mini": 144, "nissan": 11, "porsche": 140, "toyota": 13, "volkswagen": 8, "volvo": 10}
_FUEL = (("hübriid", "Hybrid"), ("elekter", "Electric"), ("diisel", "Diesel"), ("bensiin", "Petrol"), ("gaas", "LPG"))
_GEAR = (("poolautomaat", "Semi-automatic"), ("automaat", "Automatic"), ("manuaal", "Manual"))


def _word(label, table):
    low = (label or "").lower()
    return next((word for key, word in table if key in low), "")


def parse(card, car):
    link = card.select_one('a[href^="/soidukid/"]')
    ident = re.match(r"/soidukid/(\d+)", link["href"]) if link else None
    name = f"{text(card, '.title .main span:nth-of-type(1)')} {text(card, '.title .model')}".strip()
    if not ident or not matches_text(car, name):
        return None
    engine = text(card, ".title .engine")
    kw = re.search(r"(\d+)\s*kW", engine)
    trim = text(card, ".title .model-trim")
    img = card.select_one("img.thumb[src^=https]")
    return make_listing(
        KEY, ident[1], f"{BASE}/soidukid/{ident[1]}", name, money(text(card, ".finance .price"), "EUR")[0], currency="EUR",
        version=" ".join(x for x in (re.sub(r"\s*\d+\s*kW", "", engine).strip(), trim) if x),
        mileage=digits(text(card, ".extra .mileage")) if text(card, ".extra .mileage") else None,
        year=year_of(text(card, ".extra .year")), fuel=_word(text(card, ".extra .fuel"), _FUEL),
        gear=_word(text(card, ".extra .transmission"), _GEAR), power=f"{kw[1]} kW" if kw else "",
        image=img["src"] if img else None, country="EE", description=text(card))


def search(car, countries, max_pages):
    make = MAKES.get((car.get("make") or "").strip().lower())
    if "EE" not in countries or not make:
        return SearchResult()
    url = f"{BASE}/kasutatud/nimekiri.php?bn=2&a=100&b={make}"
    rows, seen, empty, complete = [], 0, False, False
    for number in range(1, max(max_pages, 1) + 1):
        page = fetch(url, NAME)
        tree = soup(page)
        cards = tree.select(".result-row")
        seen += len(cards)
        empty = empty or "Ei leitud ühtegi sõidukit" in page
        for card in cards:
            try:
                rows.append(parse(card, car))
            except (KeyError, TypeError, ValueError):
                continue
        following = tree.select_one(".paginator__next a[href]")
        if following is None:
            complete = True
            break
        url = BASE + re.sub(r"&ssid=\d+", "", following["href"].replace("&amp;", "&"))  # the session id is never kept
        polite_sleep()
    return result(NAME, [r for r in rows if r], recognised=seen or empty, complete=complete)
