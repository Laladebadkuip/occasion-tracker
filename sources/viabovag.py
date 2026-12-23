"""Used cars from the public viaBOVAG results page."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .base import LayoutError, SearchResult, digits, http_get, make_listing, slug

KEY = "viabovag"
NAME = "viaBOVAG.nl"
COUNTRIES = ["NL"]
KIND = "marketplace"
DEFAULT_ON = False
NOTES = "Nederlandse occasions. Alleen de eerste resultaatpagina wordt opgehaald."
ORIGIN = "https://www.viabovag.nl"
DETAIL = re.compile(r"/auto/aanbod/[^/]+-([a-z0-9]{7})/?$", re.I)
SPECS = re.compile(r"(?<!\d)(\d{1,3}(?:\.\d{3})+|\d+)\s*km\s+(?:0[1-9]|1[0-2])[-/]((?:19|20)\d{2})\b", re.I)


class ListingLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.url = None
        self.image = None
        self.card = []
        self.cards = []
        self.page_text = []

    def handle_starttag(self, tag, attrs):
        if tag == "img" and self.url and not self.image:
            src = dict(attrs).get("src") or ""
            if src.startswith("https://"):
                self.image = re.sub(r"-1920w(?=\.\w+$)", "-640w", src)
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        url = urlsplit(urljoin(ORIGIN, href))
        if url.scheme == "https" and url.netloc == "www.viabovag.nl" and DETAIL.fullmatch(url.path):
            self.url = ORIGIN + url.path.rstrip("/")
            self.image = None
            self.card = []

    def handle_data(self, data):
        if data.strip():
            self.page_text.append(data.strip())
            if self.url:
                self.card.append(data.strip())

    def handle_endtag(self, tag):
        if tag == "a" and self.url:
            self.cards.append((self.url, " ".join(self.card), self.image))
            self.url = None


def parse_page(html):
    parser = ListingLinks()
    parser.feed(html)
    page = " ".join(parser.page_text)
    match = re.search(r"\bToon\s+([0-9.]+)\s+auto\b", page, re.I)
    total = digits(match.group(1)) if match else None
    cars = {}
    for url, card, image in parser.cards:
        specs = SPECS.search(card)
        price = re.search(r"(?<![\d.])([0-9.]+)\s*,\s*-", card)
        if not specs and not price:
            continue
        start = specs.start() if specs else price.start()
        title = card[:start].strip()
        if not title:
            continue
        fields = card[specs.end():] if specs else ""
        fuel = re.match(r"\s*(Plug-in hybride|Hybride|Benzine|Diesel|Elektrisch|LPG)\b", fields, re.I)
        gear = re.match(r"\s*(Automatisch|Handgeschakeld|Semi-automatisch)\b", fields[fuel.end():] if fuel else fields, re.I)
        power = re.search(r"\b\d+\s+pk\s*\(\d+\s+kW\)", fields)
        listing_id = DETAIL.fullmatch(urlsplit(url).path).group(1).lower()
        cars[listing_id] = make_listing(
            KEY, listing_id, url, title, digits(price.group(1)) if price else None,
            mileage=digits(specs.group(1)) if specs else None,
            year=int(specs.group(2)) if specs else None,
            fuel=fuel.group(1) if fuel else "",
            gear=gear.group(1) if gear else "",
            power=power.group(0) if power else "", country="NL", image=image,
        )

    if not cars and total != 0:
        raise LayoutError("viaBOVAG advertentiekaarten konden niet worden gelezen")
    return SearchResult(list(cars.values()), total, total == len(cars))


def search(car, countries, max_pages):
    if "NL" not in countries:
        return SearchResult([], 0, True)
    if max_pages < 1:
        return SearchResult()
    make = slug(car.get("make"))
    model = slug(car.get("model"))
    if not make:
        raise LayoutError("viaBOVAG heeft een automerk nodig")
    path = f"/auto/merk-{make}"
    if model:
        path += f"/model-{model}"
    return parse_page(http_get(f"{ORIGIN}{path}/occasion", source=NAME))
