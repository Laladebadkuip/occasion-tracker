from ._uk_stock import stock

KEY = "allonwhite"
NAME = "Allon White"
COUNTRIES = ["GB"]
KIND = "dealer"
NOTES = "Public UK dealer inventory, first stock page only."
DEFAULT_ON = False
URL = "https://www.allonwhite.co.uk/cars-for-sale/"


def search(car, countries, max_pages):
    return stock(car, countries, KEY, NAME, URL, "/cars-for-sale/car/")
