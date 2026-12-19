"""Manor Park Classics (MPC) car auctions (Bidpath platform)."""
from . import _bidpath

KEY = "manorpark"
NAME = "Manor Park Classics"
COUNTRIES = ["GB"]
KIND = "auction"
NOTES = "Catalogue lots and last year's results, one text search per sale (10 s apart, as robots.txt asks)."
BASE = "https://www.manorparkclassics.com"
LINK = BASE + "/auction-results"
CRAWL_DELAY = _bidpath.CRAWL_DELAY


def search(car, countries, max_pages):
    return _bidpath.search(car, countries, max_pages, KEY, NAME, BASE)
