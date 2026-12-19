"""Standvirtual listings (OLX Motors platform)."""
from ._olxmotors import search_site

KEY = "standvirtual"
NAME = "Standvirtual"
COUNTRIES = ["PT"]
KIND = "marketplace"
NOTES = "Portuguese used-car marketplace; reads the search page data."
BASE = "https://www.standvirtual.com"
LINK = "https://www.standvirtual.com/carros/lotus/elise"


def search(car, countries, max_pages):
    return search_site(KEY, NAME, BASE, "carros", "PT", car, countries, max_pages)
