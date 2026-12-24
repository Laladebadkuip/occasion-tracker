"""Lotus Elise and Exige listings from the Luxembourg marketplace."""
from .base import make_listing, year_of
from ._cardscan import mileage_km
from ._inventory import lotus_inventory, euro, link, photo, text

KEY = "luxauto"
NAME = "Luxauto"
COUNTRIES = ["LU"]
KIND = "marketplace"
DEFAULT_ON = False
NOTES = "Lotus Elise and Exige listings in and around Luxembourg, first page only."
URL = "https://www.luxauto.lu/fr/vente/voiture/lotus/{model}"


def parse(card, model):
    url = link(card.select_one("h2 a"), URL, f"/fr/voiture/lotus-{model}-")
    if url:
        price = next((euro(text(a)) for a in card.select("a") if "€" in text(a)), None)
        specs = text(card, "ul")
        return make_listing(KEY, url.rsplit("-", 1)[-1], url, text(card, "h2").rstrip(" -"), price,
                            country="LU", year=year_of(specs), mileage=mileage_km(specs),
                            fuel=text(card, "ul li:nth-child(3)"), description=text(card), image=photo(card, URL))


def search(car, countries, max_pages):
    return lotus_inventory(car, countries, "LU", NAME, URL, 'div[class~="group/card"]', parse)
