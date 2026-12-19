"""AutoWereld.nl Lotus Elise RSS listings."""
import html
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlparse, urlsplit

from bs4 import BeautifulSoup

from .base import LayoutError, SearchResult, slug, digits, make_listing, matches_text, year_of
from ._inventory import public_text, photo

KEY = "autowereld"
NAME = "AutoWereld.nl"
COUNTRIES = ["NL"]
KIND = "aggregator"
NOTES = "AutoWereld Lotus Elise RSS feed; listings may overlap with other Dutch portals."

DEFAULT_ON = False
BASE = "https://www.autowereld.nl"
_PHOTO_PATH = re.compile(r"/I\d+/\d+x\d+/[^/]+\.jpg", re.I)


def photo_url(image):
    """Use the public image CDN for vehicle photos linked by the RSS feed."""
    if not image:
        return image
    url = urlsplit(image)
    if (url.scheme == "https" and url.netloc.lower() in ("autowereld.nl", "www.autowereld.nl")
            and _PHOTO_PATH.fullmatch(url.path)):
        return url._replace(netloc="cdn.autowereld.nl").geturl()
    return image


def _text(node, *names):
    for name in names:
        value = node.findtext(name)
        if value:
            return value.strip()
    return ""


def parse_feed(xml_text):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise LayoutError("AutoWereld RSS feed could not be parsed") from exc
    items = root.findall(".//item")
    if root.tag != "rss" or root.find("channel") is None:
        raise LayoutError("AutoWereld invalid RSS channel")
    listings = []
    for item in items:
        title = _text(item, "title")
        url = _text(item, "link")
        description = BeautifulSoup(_text(item, "description"), "html.parser")
        desc = html.unescape(description.get_text(" ", strip=True))
        if not title or not url:
            continue
        if urlparse(url).scheme != "https" or urlparse(url).hostname not in ("autowereld.nl", "www.autowereld.nl"):
            continue
        blob = " ".join((desc, title))
        price_match = re.search(r"(?:€|EUR)\s*([\d.,]+)", blob, re.I)
        price = digits(price_match.group(1)) if price_match else None
        km = re.search(r"([\d.]+)\s*km\b", blob, re.I)
        listings.append(make_listing(KEY, urlparse(url).path.removesuffix("/details.html").strip("/").split("/")[-1], url, title, price,
            mileage=digits(km.group(1)) if km else None, year=year_of(blob), country="NL", description=desc,
            image=photo_url(photo(description, BASE))))
    if items and not any(row["price"] for row in listings):
        raise LayoutError("AutoWereld: no priced RSS items recognised")
    return listings


def search(car, countries, max_pages):
    if "NL" not in countries:
        return SearchResult([], 0, True)
    path = "/".join(slug(car[k]) for k in ("make", "model") if car.get(k))
    xml_text = public_text(f"{BASE}/rss/{path}/", NAME)
    listings = [x for x in parse_feed(xml_text) if matches_text(car, x["title"])]
    return SearchResult(listings, complete=False)
