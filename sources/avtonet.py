"""Used cars on Avto.net (Slovenia), read from the result list of a make and model."""
import re
from urllib.parse import quote, urljoin

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import digits, polite_sleep
from ._site import year_of

KEY = "avtonet"
NAME = "Avto.net"
COUNTRIES = ["SI"]
KIND = "marketplace"
NOTES = "Slovenian classifieds. Cards show no seller, city, colour or listing date; its robots.txt could not be read."
BASE = "https://www.avto.net"
LINK = BASE + "/Ads/results.asp?znamka=Lotus&model=Elise&cenaMin=0&cenaMax=999999&letnikMin=0&letnikMax=2090"
_FUEL = (("hibrid", "Hybrid"), ("elektro", "Electric"), ("diesel", "Diesel"), ("bencin", "Petrol"), ("plin", "LPG"))
_GEAR = (("polavtomat", "Semi-automatic"), ("avtomat", "Automatic"), ("ročni", "Manual"), ("rocni", "Manual"))


def _word(label, table):
    low = (label or "").lower()
    return next((word for key, word in table if key in low), "")


def parse(card, car):
    link = card.select_one('a[href*="details.asp?id="]')
    ident = re.search(r"id=(\d+)", link["href"]) if link else None
    title = text(card, ".GO-Results-Naziv")
    if not ident or not matches_text(car, title) or re.search(r"\bprodano\b", text(card), re.I):
        return None
    facts = {}
    for row in card.select(".GO-Results-IconTable tr"):
        cells = [text(td) for td in row.select("td")]
        if len(cells) >= 3:
            facts[cells[1].lower()] = cells[2]
    pick = lambda start: next((v for k, v in facts.items() if k.startswith(start)), "")
    km = pick("prevo")
    hp = re.search(r"(\d+)\s*KM\b", pick("motor"))
    kw = re.search(r"(\d+)\s*kW", pick("motor"))
    img = card.select_one(".GO-Results-Photo img[src^=https]")
    return make_listing(
        KEY, ident[1], f"{BASE}/Ads/details.asp?id={ident[1]}", title, money(text(card, ".GO-Results-Price-TXT-Regular"), "EUR")[0],
        currency="EUR", mileage=digits(km) if km else None, year=year_of(pick("1.reg")), fuel=_word(pick("gorivo"), _FUEL),
        gear=_word(pick("menjal"), _GEAR), power=f"{hp[1]} hp" if hp else f"{kw[1]} kW" if kw else "",
        image=img["src"] if img else None, country="SI", description=text(card))


def search(car, countries, max_pages):
    if "SI" not in countries or not car.get("make"):
        return SearchResult()
    url = (f"{BASE}/Ads/results.asp?znamka={quote(car['make'].strip())}&model={quote((car.get('model') or '').strip())}"
           "&cenaMin=0&cenaMax=999999&letnikMin=0&letnikMax=2090")
    rows, seen, empty, complete = [], 0, False, False
    for number in range(1, max(max_pages, 1) + 1):
        page = fetch(url, NAME)
        tree = soup(page)
        cards = [c for c in tree.select(".GO-Results-Row") if c.select_one('a[href*="details.asp?id="]')]
        seen += len(cards)
        empty = empty or "Ni zadetkov" in page
        for card in cards:
            try:
                rows.append(parse(card, car))
            except (KeyError, TypeError, ValueError):
                continue
        following = tree.select_one(".GO-Rounded-R a.page-link[href]")
        if following is None:
            complete = True
            break
        url = urljoin(BASE + "/Ads/", following["href"].replace("&amp;", "&"))
        polite_sleep()
    return result(NAME, [r for r in rows if r], recognised=seen or empty, complete=complete)
