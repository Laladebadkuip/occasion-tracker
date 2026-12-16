"""Reads car listings from 2dehands.be (Belgium) through its JSON search endpoint (/lrp/api/search).

2dehands runs on the same Adevinta platform as Marktplaats; see sources/_adevinta.py.
Its French-language twin 2ememain.be shares the same ads, so it is not queried separately.
"""
from . import _adevinta

KEY = "twodehands"
NAME = "2dehands"
COUNTRIES = ["BE"]
KIND = "marketplace"
NOTES = ("Largest Belgian classifieds site (also covers 2ememain.be). Uses the site's JSON search API, "
         "newest first, 100 per page, Dutch and French ads.")
HOST = "www.2dehands.be"
EXTRA = (("attributesByKey[]", "Language:all-languages"),)


def build_search_url(car, page=1):
    return _adevinta.build_url(HOST, car, page, _adevinta.MODEL_IDS.get(
        (_adevinta.slug(car.get("make")), _adevinta.slug(car.get("model")))), EXTRA)


def parse_page(data):
    return _adevinta.parse_page(data, KEY, HOST, "BE")


def search(car, countries, max_pages=10):
    return _adevinta.search(car, max_pages, key=KEY, name=NAME, host=HOST, country="BE", extra=EXTRA)
