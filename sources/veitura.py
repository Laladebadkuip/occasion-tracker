"""Classic cars from Veitura, a French agency selling on behalf of owners."""
import re
import unicodedata

from .base import slug
from ._site import (FetchError, SearchResult, digits, fetch, make_listing, matches_text, result, soup, text, year_of)

KEY = "veitura"
NAME = "Veitura"
COUNTRIES = ["FR"]
KIND = "classic"
NOTES = "Small classic-car stock; the cards give no town, colour or fuel."
BASE = "https://veitura.net"
LINK = BASE + "/marque/lotus/"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
_ABROAD = {"suisse": "CH", "belgique": "BE", "luxembourg": "LU", "france": "FR"}
_GONE = re.compile(r"\b(?:vendue?|r[ée]serv[ée]e?)\b", re.I)


def plain(value):
    """Lower case without accents, so 'Élise' matches 'Elise'."""
    return unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()


def by_icon(card, icon):
    """The label of the button that carries the given icon."""
    mark = card.select_one(f".elementor-widget-button svg.{icon}")
    return text(mark.find_parent("a")) if mark else ""


def country_of(place):
    """The cards give a French postcode or department, or a country's name; other numbers tell nothing."""
    if re.fullmatch(r"\d{2}|\d{5}", place):
        return "FR"
    return _ABROAD.get(plain(place).lower(), "")


def parse(car, card):
    wrap = card.select_one('[data-url*="/annonce/"]')
    title = text(card, ".elementor-widget-jet-listing-dynamic-link")
    status = " ".join(text(w) for w in card.select(".elementor-widget-button, .elementor-widget-heading"))
    if not wrap or _GONE.search(status) or not matches_text(car, plain(title)):
        return None
    price = text(card, ".elementor-widget-jet-listing-dynamic-field")
    photo = card.select_one(".elementor-cta__bg[style]")
    image = re.search(r"url\(['\"]?(https://[^'\")]+)", photo["style"]) if photo else None
    year = by_icon(card, "e-far-calendar-check")
    return make_listing(
        KEY, card["data-post-id"], wrap["data-url"].split("?")[0], title,
        digits(price) if "€" in price else None, year=year_of(year), mileage=digits(by_icon(card, "e-far-clock")),
        image=image[1] if image else None,
        country=country_of(by_icon(card, "e-fas-map-marker-alt")))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "FR" not in countries or not make:
        return SearchResult()
    try:
        page = fetch(f"{BASE}/marque/{make}/", NAME, headers={"User-Agent": USER_AGENT})
    except FetchError as error:
        if "HTTP 404" in str(error):
            return SearchResult()  # the site has no page for this make
        raise
    doc = soup(page)
    cards = doc.select(".jet-listing-grid__item[data-post-id]")
    grid = doc.select_one(".jet-listing-grid__items[data-pages]")
    empty = "No data was found" in text(doc, ".jet-listing-not-found")
    rows = [r for r in (parse(car, c) for c in cards) if r]
    # Later pages of the grid load by script, so only a one-page grid is the whole stock.
    return result(NAME, rows, recognised=len(cards) or empty,
                  complete=empty or (grid is not None and digits(grid["data-pages"]) <= 1))
