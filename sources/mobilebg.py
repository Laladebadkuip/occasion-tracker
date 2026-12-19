"""Used cars on Mobile.bg (Bulgaria), read from the model page of a make."""
import re
from urllib.parse import urljoin

from ._site import SearchResult, fetch, make_listing, matches_text, money, result, soup, text
from .base import FetchError, digits, polite_sleep, slug
from ._site import year_of

KEY = "mobilebg"
NAME = "Mobile.bg"
COUNTRIES = ["BG"]
KIND = "marketplace"
NOTES = "Bulgarian classifieds; prices in euro. Private sellers are shown without a name."
BASE = "https://www.mobile.bg"
LINK = BASE + "/obiavi/avtomobili-dzhipove/lotus/elise"

_FUEL = (("хибрид", "Hybrid"), ("електр", "Electric"), ("дизел", "Diesel"), ("газ", "LPG"), ("метан", "LPG"),
         ("бензин", "Petrol"))
_GEAR = (("полуавтомат", "Semi-automatic"), ("автомат", "Automatic"), ("ръчна", "Manual"))


def _word(label, table):
    low = label.lower()
    return next((word for key, word in table if key in low), "")


def parse(card, car):
    link = card.select_one("a.title[href]")
    if link is None:
        return None
    title = text(link)
    if not matches_text(car, title):
        return None
    url = urljoin("https:", link["href"]).split("?")[0]
    spans = [text(s) for s in card.select(".params span")]
    km = next((i for i, s in enumerate(spans) if re.search(r"\d\s*км$", s)), None)
    colour = spans[km + 1] if km is not None and km + 1 < len(spans) and not _word(spans[km + 1], _FUEL) else ""
    price, currency = money(text(card, ".price div"), "EUR")
    if "€" not in text(card, ".price div") and "лв" in text(card, ".price div"):
        currency = "BGN"
    hp = next((m[1] for s in spans if (m := re.match(r"(\d+) к\.с\.", s))), None)
    kw = next((m[1] for s in spans if (m := re.match(r"(\d+) kW$", s))), None)
    city = re.findall(r"(?:гр|с)\.\s*([^,]+)", text(card, ".seller .location"))
    name = text(card, ".seller .name a[href*='.mobile.bg']")  # only businesses have their own page there
    img = card.select_one("img.pic")
    return make_listing(
        KEY, card["id"].removeprefix("ida"), url, title, price, currency=currency, country="BG",
        mileage=digits(spans[km]) if km is not None else None, year=next((year_of(s) for s in spans if "г." in s), None),
        fuel=next((_word(s, _FUEL) for s in spans if _word(s, _FUEL)), ""),
        gear=next((_word(s, _GEAR) for s in spans if _word(s, _GEAR)), ""), power=f"{hp} hp" if hp else "",
        image=urljoin("https:", img["src"]) if img and img.get("src") else None, city=city[-1].strip() if city else "",
        seller=name, color=colour or None, description=text(card, ".info"))


def search(car, countries, max_pages):
    if "BG" not in countries or not car.get("make"):
        return SearchResult()
    url = f"{BASE}/obiavi/avtomobili-dzhipove/{slug(car['make'])}" + (f"/{slug(car['model'])}" if car.get("model") else "")
    rows, seen, complete = [], 0, False
    for number in range(1, max(max_pages, 1) + 1):
        try:
            page = fetch(url, NAME)
        except FetchError as error:
            if number > 1 or "HTTP 404" not in str(error):  # the site answers 404 when a make has no ads for that model
                raise
            return SearchResult(complete=True)
        tree = soup(page)
        cards = tree.select("div.item[id^=ida]")
        seen += len(cards)
        for card in cards:
            try:
                rows.append(parse(card, car))
            except (KeyError, TypeError, ValueError):
                continue
        following = tree.select_one(".pagination a.next[href]")
        if following is None:
            complete = True
            break
        url = urljoin("https://www.mobile.bg/", following["href"])
        polite_sleep()
    return result(NAME, [r for r in rows if r], recognised=seen, complete=complete)
