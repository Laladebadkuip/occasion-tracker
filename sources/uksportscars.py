"""Elise and Exige stock from UK Sports Cars in Kent."""
import re

from .base import digits, make_listing, year_of
from ._cardscan import MILES_TO_KM, mileage_km
from ._inventory import lotus_inventory, link, photo, text

KEY = "uksportscars"
NAME = "UK Sports Cars"
COUNTRIES = ["GB"]
KIND = "dealer"
DEFAULT_ON = False
NOTES = "UK specialist's Lotus Elise and Exige showroom. Miles converted to kilometres."
URL = "https://www.uksportscars.com/sales/lotus-{model}-sales/"


def sold(card):
    return bool(re.search(r"\b(sold|reserved|deposit taken)\b", text(card), re.I))


def parse(card, model):
    page = URL.format(model=model)
    url = link(card.select_one("h1 a"), page, f"/view/lotus-{model}-")
    price = re.search(r"£\s*([\d,]+)", text(card, "h2"))
    if not url or not price or sold(card):
        return
    title = text(card, "h1")
    short = re.search(r"\b(\d+)k\s*miles\b", title, re.I)
    km = round(int(short[1]) * 1000 * MILES_TO_KM) if short else mileage_km(title)
    return make_listing(KEY, url.rstrip("/").split("/")[-1], url, title, digits(price[1]),
                        year=year_of(title), mileage=km, currency="GBP", country="GB",
                        seller=NAME, description=text(card), image=photo(card, page))


def search(car, countries, max_pages):
    return lotus_inventory(car, countries, "GB", NAME, URL, ".showroom .car", parse, gone=sold)
