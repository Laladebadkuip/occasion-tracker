"""French private and trade adverts on ParuVendu."""
import re

from .base import make_listing, year_of
from ._cardscan import mileage_km
from ._inventory import lotus_inventory, euro, link, photo, text

KEY = "paruvendu"
NAME = "ParuVendu"
COUNTRIES = ["FR"]
KIND = "marketplace"
DEFAULT_ON = False
NOTES = "French private and trade Lotus Elise and Exige adverts, first page only."
URL = "https://www.paruvendu.fr/a/voiture-occasion/lotus/{model}/"


def parse(card, model):
    page = URL.format(model=model)
    heading = card.select_one("h3")
    anchor = heading.find_parent("a") if heading else None
    url = link(anchor, page, f"/a/voiture-occasion/lotus/{model}/")
    if not url or url == page:
        return
    specs = text(anchor, "p")
    parts = specs.split(" - ")
    title = text(heading)
    power = re.search(r"\b\d{2,3}\s*(?:ch|kW)\b", title, re.I)
    return make_listing(KEY, url.rstrip("/").split("/")[-1], url, title, euro(text(card, "header")),
                        country="FR", year=year_of(specs), mileage=mileage_km(specs),
                        city=re.sub(r"\s*\(\d*\)$", "", text(anchor, "p + p")),
                        gear=parts[2] if len(parts) > 2 else "", fuel=parts[3] if len(parts) > 3 else "",
                        power=power[0] if power else "", description=text(card), image=photo(card, page))


def search(car, countries, max_pages):
    return lotus_inventory(car, countries, "FR", NAME, URL, "#listevignette article", parse)
