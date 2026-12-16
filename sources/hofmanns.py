from ._uk_stock import stock

KEY = "hofmanns"
NAME = "Hofmann's"
COUNTRIES = ["GB"]
KIND = "dealer"
NOTES = "Public UK dealer inventory, first stock page only."
DEFAULT_ON = False
URL = "https://hofmanns.co.uk/car-sales/lotus/"


def search(car, countries, max_pages):
    return stock(car, countries, KEY, NAME, URL, "/car/")
