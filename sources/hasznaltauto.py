"""Used cars on Használtautó (Hungary), read from the model page of a make."""
import re

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import FetchError, digits, polite_sleep, slug
from ._site import year_of

KEY = "hasznaltauto"
NAME = "Használtautó"
COUNTRIES = ["HU"]
KIND = "marketplace"
NOTES = "Hungarian classifieds, prices in forint. No exterior colour on the result cards."
BASE = "https://www.hasznaltauto.hu"
LINK = BASE + "/szemelyauto/lotus/elise"

_FUEL = (("hibrid", "Hybrid"), ("elektro", "Electric"), ("dízel", "Diesel"), ("benzin", "Petrol"), ("lpg", "LPG"),
         ("cng", "CNG"))
_GEAR = (("félautomata", "Semi-automatic"), ("szekvenciális", "Semi-automatic"), ("automata", "Automatic"),
         ("manuális", "Manual"))


def _word(label, table):
    low = label.lower()
    return next((word for key, word in table if key in low), "")


def parse(card, car):
    def field(name):
        return text(card, f'[data-testid="listing-card-{name}"]')
    link = card.select_one("a.listing-card__title-link[href]")
    title = field("title")
    if link is None or not matches_text(car, title):
        return None
    ident = re.search(r"-(\d+)$", link["href"].split("?")[0])
    power = field("highlighted-info-badge-engine-power")
    hp = re.search(r"(\d+)\s*LE", power)
    kw = re.search(r"(\d+)\s*kW", power)
    img = card.select_one('[data-testid="listing-card-image-container"] img[src^=https]')
    dealer = "keresked" in field("seller-type").lower()
    prefix = re.match(rf"\s*{re.escape(car['make'])}\s+{re.escape(car.get('model') or '')}\s*", title, re.I)
    return make_listing(
        KEY, ident[1], BASE + link["href"].split("?")[0], title, money(field("price"), "HUF")[0], currency="HUF",
        version=title[prefix.end():] if prefix else "", country="HU", year=year_of(field("highlighted-info-badge-manufacture-date")),
        mileage=digits(field("highlighted-info-badge-mileage")), fuel=_word(field("highlighted-info-badge-fuel-type"), _FUEL),
        gear=_word(field("highlighted-info-badge-transmission"), _GEAR),
        power=f"{hp[1]} hp" if hp else f"{kw[1]} kW" if kw else "", image=img["src"] if img else None,
        city=re.sub(r"\s*\(.*", "", field("location")).strip(), seller=field("seller-name") if dealer else "",
        description=text(card))


def search(car, countries, max_pages):
    if "HU" not in countries or not car.get("make"):
        return SearchResult()
    url = f"{BASE}/szemelyauto/{slug(car['make'])}" + (f"/{slug(car['model'])}" if car.get("model") else "")
    rows, seen, empty, complete = [], 0, False, False
    for number in range(1, max(max_pages, 1) + 1):
        try:
            page = fetch(url if number == 1 else f"{url}/page{number}", NAME)
        except FetchError as error:
            if number > 1 or "HTTP 404" not in str(error):
                raise
            return SearchResult(complete=True)
        tree = soup(page)
        cards = tree.select('[data-testid="listing-card"]')
        seen += len(cards)
        empty = empty or "Nincs találat" in page
        for card in cards:
            try:
                rows.append(parse(card, car))
            except (KeyError, TypeError, ValueError):
                continue
        if not tree.select_one(f'a[href$="/page{number + 1}"]'):
            complete = True
            break
        polite_sleep()
    return result(NAME, [r for r in rows if r], recognised=seen or empty, complete=complete)
