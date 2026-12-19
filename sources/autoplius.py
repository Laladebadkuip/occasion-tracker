"""Used cars on Autoplius (Lithuania), read from the result list of a make and model."""
import re
from urllib.parse import urljoin

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import FetchError, digits, polite_sleep, slug
from ._site import year_of

KEY = "autoplius"
NAME = "Autoplius"
COUNTRIES = ["LT"]
KIND = "marketplace"
NOTES = "Lithuanian classifieds. Cards show no seller name, colour or exact listing date."
BASE = "https://autoplius.lt"
LINK = BASE + "/skelbimai/naudoti-automobiliai/lotus/elise"
_FUEL = (("hibrid", "Hybrid"), ("elektr", "Electric"), ("dyzel", "Diesel"), ("dujos", "LPG"), ("benzin", "Petrol"))
_GEAR = (("automat", "Automatic"), ("mechanin", "Manual"), ("robot", "Semi-automatic"))


def _word(label, table):
    low = (label or "").lower()
    return next((word for key, word in table if key in low), "")


def parse(card, car):
    title = text(card, ".announcement-title")
    ident = card.get("data-hidden-id")
    if not ident or not matches_text(car, title):
        return None
    head = [text(s) for s in card.select(".announcement-title-parameters span")]
    facts = [text(s) for s in card.select(".announcement-parameters-block .announcement-parameters span")]
    fuel = facts[0] if facts and _word(facts[0], _FUEL) else ""
    gear = next((s for s in facts if _word(s, _GEAR)), "")
    power = next((m[1] for s in facts if (m := re.search(r"(\d+)\s*kW\b", s)) and s != fuel), None)
    km = next((s for s in facts if re.fullmatch(r"[\d ]+ km", s)), None)  # a later "km" is the electric range
    city = [s for s in facts if s not in (fuel, gear, km) and not re.search(r"\bkW\b|\bl\.", s)]
    img = card.select_one("img")
    image = next((u for u in ((img or {}).get("data-src"), (img or {}).get("src")) if u and u.startswith("https")), None)
    return make_listing(
        KEY, ident, card["href"].split("?")[0], title, money(text(card, ".announcement-pricing-info > strong"), "EUR")[0],
        currency="EUR", mileage=digits(km) if km else None, year=year_of(head[0]) if head else None, fuel=_word(fuel, _FUEL),
        gear=_word(gear, _GEAR), power=f"{power} kW" if power else "", image=image, country="LT",
        city=city[-1] if city else "", description=text(card))


def search(car, countries, max_pages):
    if "LT" not in countries or not car.get("make"):
        return SearchResult()
    url = f"{BASE}/skelbimai/naudoti-automobiliai/{slug(car['make'])}" + (f"/{slug(car['model'])}" if car.get("model") else "")
    rows, seen, empty, complete = [], 0, False, False
    for number in range(1, max(max_pages, 1) + 1):
        try:
            page = fetch(url, NAME)
        except FetchError as error:
            if number > 1 or "HTTP 404" not in str(error):
                raise
            return SearchResult(complete=True)
        tree = soup(page)
        cards = tree.select("a.announcement-item[href]")
        seen += len(cards)
        empty = empty or "skelbimų nerasta" in page
        for card in cards:
            try:
                rows.append(parse(card, car))
            except (KeyError, TypeError, ValueError):
                continue
        following = tree.select_one("a.next[href]")
        if following is None:
            complete = True
            break
        url = urljoin(BASE, following["href"])
        polite_sleep()
    return result(NAME, [r for r in rows if r], recognised=seen or empty, complete=complete)
