"""Autovit listings (OLX Motors platform)."""
from ._olxmotors import search_site

KEY = "autovit"
NAME = "Autovit"
COUNTRIES = ["RO"]
KIND = "marketplace"
NOTES = "Romanian used-car marketplace; prices in EUR or RON."
BASE = "https://www.autovit.ro"
LINK = "https://www.autovit.ro/autoturisme/lotus/elise"


def search(car, countries, max_pages):
    return search_site(KEY, NAME, BASE, "autoturisme", "RO", car, countries, max_pages)
