"""Reads car listings from Marktplaats.nl through its JSON search endpoint (/lrp/api/search).

The parsing and URL building are shared with 2dehands.be in sources/_adevinta.py.
"""
from . import _adevinta

KEY = "marktplaats"
NAME = "Marktplaats"
COUNTRIES = ["NL"]
KIND = "marketplace"
NOTES = ("Largest Dutch classifieds site (private sellers and dealers). Uses the site's JSON search API, "
         "newest first, 100 per page. Classic cars filed under 'Oldtimers' are not included.")
HOST = "www.marktplaats.nl"


def build_search_url(car, page=1):
    return _adevinta.build_url(HOST, car, page, _adevinta.MODEL_IDS.get(
        (_adevinta.slug(car.get("make")), _adevinta.slug(car.get("model")))))


def parse_page(data):
    return _adevinta.parse_page(data, KEY, HOST, "NL")


def search(car, countries, max_pages=10):
    return _adevinta.search(car, max_pages, key=KEY, name=NAME, host=HOST, country="NL")
