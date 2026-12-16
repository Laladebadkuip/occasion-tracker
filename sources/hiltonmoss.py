from ._uk_stock import stock

KEY = "hiltonmoss"
NAME = "Hilton & Moss"
COUNTRIES = ["GB"]
KIND = "dealer"
NOTES = "Public UK dealer inventory, first stock page only."
DEFAULT_ON = False
URL = "https://www.hiltonandmoss.com/sales/stock"


def search(car, countries, max_pages):
    return stock(car, countries, KEY, NAME, URL, "/stock/details/")
