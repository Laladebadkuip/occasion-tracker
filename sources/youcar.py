"""Belgian Youcar Lotus Elise and Exige listings."""
from .base import digits, make_listing, year_of
from ._inventory import lotus_inventory, euro, link, photo, text

KEY = "youcar"
NAME = "Youcar"
COUNTRIES = ["BE"]
KIND = "marketplace"
DEFAULT_ON = False
NOTES = "Belgian Lotus Elise and Exige adverts, first page only."
URL = "https://www.youcar.be/fr/buy/lotus/{model}"


def parse(card, model):
    url = link(card.select_one("h3 a"), URL, f"/fr/buy/lotus-{model}-")
    if url:
        return make_listing(KEY, url.rsplit("-", 1)[-1], url, text(card, "h3"), euro(text(card, ".car-prix")),
                            country="BE", year=year_of(text(card, ".car-annee")),
                            mileage=digits(text(card, ".car-km")), fuel=text(card, ".car-energie"),
                            gear=text(card, ".car-transmission"), description=text(card), image=photo(card, URL))


def search(car, countries, max_pages):
    return lotus_inventory(car, countries, "BE", NAME, URL, ".car.box", parse)
