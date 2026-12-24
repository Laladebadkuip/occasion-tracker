"""LotusForSale Elise and Exige classifieds."""
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
import re

from ._site import fetch, soup, text
from .base import BlockedError, FetchError, LayoutError, SearchResult, make_listing, digits, polite_sleep, year_of

KEY = "lotusforsale"
NAME = "LotusForSale"
COUNTRIES = ["GB"]
KIND = "classic"
DEFAULT_ON = False
NOTES = "UK Lotus classifieds; only unsold listings with a displayed price are included. Mileage converted from miles."
DETAILS = False  # search() reads the advert pages itself
MAX_DETAILS = 12

LIST_URL = "https://www.lotusforsale.com/ad-category/cars/elise/"
# The site has no single Exige category, only one per generation.
LIST_URLS = {"elise": (LIST_URL,),
             "exige": tuple(f"https://www.lotusforsale.com/ad-category/cars/{c}/" for c in ("exige-s1-s2", "exige-v6"))}
# Scans that posed as Chrome were always refused (HTTP 401). A request that says what it is can get through,
# though the site still refuses some of GitHub's servers.
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
_BACKGROUND = re.compile(r"background-image:\s*url\(\s*['\"]?(https://[^'\")\s]+)", re.I)


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current = None
        self.items = []
        self.card = None
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("article", "div"):
            if self.card is not None:
                self.depth += 1
            elif tag == "article" or "post-block" in (attrs.get("class") or "").split():
                self.card = []
                self.depth = 1
        if tag == "a" and attrs.get("href"):
            href = urljoin(LIST_URL, attrs["href"])
            if href.startswith("https://www.lotusforsale.com/ads/") and urlparse(href).path.rstrip("/") != "/ads":
                self.current = [href, []]
        if self.current and len(self.current) == 2:
            photo = attrs.get("src") if tag == "img" else _BACKGROUND.search(attrs.get("style") or "")
            if photo:  # the theme shows the photo as the background of a div inside the link
                self.current.append(photo if tag == "img" else photo[1])

    def handle_data(self, data):
        if self.card is not None:
            self.card.append(data)
        if self.current is not None:
            self.current[1].append(data)

    def handle_endtag(self, tag):
        if tag in ("article", "div") and self.card is not None:
            self.depth -= 1
            if not self.depth:
                self.card = None
        if tag == "a" and self.current:
            title = " ".join(" ".join(self.current[1]).split())
            if title:
                self.items.append((self.current[0], title, self.current[2] if len(self.current) > 2 else None, self.card))
            self.current = None


def build(url, title, price, image, description, **details):
    return make_listing(KEY, urlparse(url).path.strip("/").split("/")[-1], url, title, price, currency="GBP",
                        country="GB", image=image, year=year_of(title), description=description, **details)


def km(value):
    """The site is British: a bare number is in miles."""
    number = digits(value)
    if not number:
        return None
    return number if re.search(r"\bkm|kilomet", value, re.I) else round(number * 1.609344)


def read_advert(row, html):
    """Complete a card with its advert page, or return None when the car is sold."""
    page = soup(html)
    article = page.select_one("article.ad_listing")
    if not article:
        raise LayoutError("LotusForSale advert layout changed")
    if article.find(string=re.compile(r"This item has been sold", re.I)):
        return None
    owner = article.find(string=re.compile(r"^\s*Listing Owner\s*$"))
    field = lambda name: text(article, f"#cp_{name} .listing-custom-field-value")
    return build(row["url"], row["title"], row["price"], row["image"], text(article, ".widget_cp_widget_listing_content"),
                 mileage=km(field("mileage")), city=field("city"),
                 seller=str(owner.find_previous(string=re.compile(r"\S"))).strip() if owner else "")


def parse(html):
    p = _Page()
    p.feed(html)
    results = []
    seen = set()
    for url, title, image, card in p.items:
        if url in seen:
            continue
        price_match = re.search(r"(?:£\s*|GBP\s*)([\d,]+)", " ".join(card) if card else title, re.I)
        if not price_match or re.search(r"\b(?:sold|wanted)\b", title, re.I):
            continue
        price = digits(price_match.group(1))
        if not price:
            continue
        seen.add(url)
        clean_title = re.sub(r"\s*(?:£\s*|GBP\s*)[\d,]+.*$", "", title, flags=re.I).strip(" -|:") or title
        results.append(build(url, clean_title, price, image, " ".join(card) if card else ""))
    if not results and not re.search(r"All Ads in (?:Elise|Exige[^<()]{0,12})\s*\(0\)|no ads found", html, re.I):
        raise LayoutError("LotusForSale listing layout changed or no priced listings were found")
    return results


def search(car, countries, max_pages):
    urls = LIST_URLS.get((car.get("model") or "").lower())
    if "GB" not in countries or car["make"].lower() != "lotus" or not urls:
        return SearchResult([], 0, True)
    pages, cards = [], {}
    for url in urls:
        if pages:
            polite_sleep()
        pages.append(fetch(url, NAME, headers={"User-Agent": USER_AGENT}))
        cards.update((row["id"], row) for row in parse(pages[-1]))
    listings, cards = [], list(cards.values())
    for i, row in enumerate(cards):
        if i < MAX_DETAILS:
            polite_sleep()
            try:
                row = read_advert(row, fetch(row["url"], NAME, headers={"User-Agent": USER_AGENT}))
            except BlockedError:
                raise  # the tracker then keeps what it knew
            except FetchError:
                pass
        if row:
            listings.append(row)
    # With one page of cards per category and every advert read, a car missing here is sold.
    complete = len(cards) <= MAX_DETAILS and not any(re.search(r"page-numbers|rel=[\"']next", p) for p in pages)
    return SearchResult(listings, len(listings), complete)
