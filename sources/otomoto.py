"""Otomoto listings (OLX Motors platform)."""
from ._olxmotors import search_site

KEY = "otomoto"
NAME = "Otomoto"
COUNTRIES = ["PL"]
KIND = "marketplace"
NOTES = "Polish used-car marketplace; reads the search page data, prices in PLN or EUR."
BASE = "https://www.otomoto.pl"
LINK = "https://www.otomoto.pl/osobowe/lotus/elise"


def search(car, countries, max_pages):
    return search_site(KEY, NAME, BASE, "osobowe", "PL", car, countries, max_pages)
