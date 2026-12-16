"""Reads classic car adverts from Car & Classic (carandclassic.com), UK and Europe.

Car & Classic's newer /search pages are disallowed in robots.txt and mostly client-rendered, so we
read the long-standing keyword list pages instead: /list/0/<keywords>/?page=N (0 = all categories),
which are plain server-side HTML (no JSON / JSON-LD), 24 adverts per page. Each card links to
/car/C<id>, /l/C<id> or /la/C<id> (classifieds) or /auctions/<slug> (live auctions) and shows the
title, a "1796cc · Petrol · 59,118 miles · Manual · 5 speed · RHD" spec line, the price in the
advert's own currency (£, € or $; "POA" when on request) and a country flag image (.../GB.png).
The keyword search also matches descriptions, so results are narrowed with matches_text(), and
countries are filtered here on the flag because the list pages have no country parameter.
"""
import html as _html
import re
import urllib.parse

from .base import BlockedError, LayoutError  # noqa: F401
from .base import FetchError, SearchResult, http_get, make_listing, matches_text, polite_sleep, year_of
from ._cardscan import attr_urls, chunks, mileage_km, text_of

KEY = "carandclassic"
NAME = "Car & Classic"
KIND = "classic"
COUNTRIES = ["NL", "BE", "DE", "LU", "FR", "AT", "CH", "IT", "ES", "GB"]
NOTES = ("UK-centred classic marketplace with many EU adverts. Keyword list pages (site default order, not "
         "newest-first); prices in the advert's own currency; POA adverts skipped; auctions show the current bid.")
NOTES += " Blocks GitHub's servers; works when run on your own computer."
DEFAULT_ON = False

BASE = "https://www.carandclassic.com"
PER_PAGE = 24

LINK_RE = re.compile(r'href="(?P<url>(?:https?://(?:www\.)?carandclassic\.com)?/(?:[a-z]{2}/)?'
                     r'(?:(?:car|l|la)/(?P<cid>C\d+)|auctions/(?P<slug>[A-Za-z0-9-]+)))/?"')
FLAG_RE = re.compile(r"/([A-Z]{2})\.(?:png|svg|gif)")
TOTAL_RE = re.compile(r"(\d[\d,.]*)\s+adverts?\b", re.I)
PRICE_RE = re.compile(r"(£|€|\$|CHF|GBP|EUR|USD)\s?(\d{1,3}(?:[,.]\d{3})+|\d+)(?![\d,.]*\d)")
CUR = {"£": "GBP", "€": "EUR", "$": "USD", "GBP": "GBP", "EUR": "EUR", "USD": "USD", "CHF": "CHF"}
FUELS = ("petrol", "diesel", "electric", "hybrid", "lpg")
GEARS = ("manual", "automatic", "semi-automatic", "sequential")


def _lid(m):
    return m.group("cid") or m.group("slug")


def build_search_url(car, page=1):
    custom = (car.get("custom_url") or "").strip()
    if custom and "carandclassic" in custom:
        parts = urllib.parse.urlsplit(custom)
        q = dict(urllib.parse.parse_qsl(parts.query))
        q["page"] = str(page)
        return urllib.parse.urlunsplit(("https", parts.netloc, parts.path, urllib.parse.urlencode(q), ""))
    kw = " ".join(x for x in [car.get("make"), car.get("model")] if x).strip().lower()
    url = BASE + "/list/0/" + urllib.parse.quote(kw) + "/"
    return url + (f"?page={page}" if page > 1 else "")


def _anchor_title(chunk, href):
    best = ""
    for m in re.finditer(r'<a\b[^>]*href="' + re.escape(href) + r'/?"[^>]*>(.*?)</a>', chunk, re.S):
        t = " ".join(text_of(m.group(1)).split("\n")).strip()
        if 3 <= len(t) <= 160 and len(t) > len(best) and not PRICE_RE.search(t):
            best = t
    return best


def _image(chunk):
    urls = attr_urls(chunk, r"assets\.carandclassic\.com/uploads/(?!traders/)")
    return _html.unescape(urls[0]) if urls else None


def parse_card(m, chunk):
    href = m.group("url")
    url = BASE + href if href.startswith("/") else href
    auction = "/auctions/" in href
    lid = _lid(m)
    text = text_of(chunk)
    title = _anchor_title(chunk, href)
    lines = text.split("\n")
    if not title:
        title = next((ln for ln in lines if year_of(ln) and len(ln) < 160 and not PRICE_RE.search(ln)), "")
    if not title:  # spotlight cards: "<seller>\n<town>\n<title>\n<specs line>\n<price>"
        si = next((i for i, ln in enumerate(lines) if " · " in ln and re.search(r"\bcc\b|kilometres|miles", ln)), 0)
        title = lines[si - 1].strip() if si > 0 else ""
    title = re.sub(r"\s*\d{3,4}\s?cc\b.*$", "", title).strip()
    img = _image(chunk)
    ym = re.search(r"/((?:19|20)\d{2})-[a-z]", img or "")
    year = year_of(title) or (int(ym.group(1)) if ym else None)  # photo file names start with the model year
    specs = [s.strip() for s in re.split(r"\s*·\s*", text.replace("\n", " · ")) if s.strip()]
    fuel = next((s for s in specs if s.lower() in FUELS), "")
    gear = next((s for s in specs if s.lower() in GEARS), "")
    price, currency = None, "EUR"
    if not re.search(r"\bPOA\b|price on application|on request", text, re.I):
        p = PRICE_RE.search(text)
        if p:
            price, currency = int(re.sub(r"\D", "", p.group(2))), CUR[p.group(1)]
    flag = FLAG_RE.search(chunk)
    version = "Auction (current bid)" if auction else ""
    return make_listing(KEY, lid, url, title, price, version=version, mileage=mileage_km(text),
                        year=year, fuel=fuel, gear=gear, image=img,
                        country=flag.group(1) if flag else "", currency=currency)


def parse_page(page):
    low = page[:5000].lower()
    if "captcha" in low or "cf-challenge" in low or "just a moment" in low:
        raise BlockedError("Car & Classic showed a bot check. Try again later.")
    t = TOTAL_RE.search(text_of(page))
    total = int(re.sub(r"\D", "", t.group(1))) if t else None
    items = [parse_card(m, c) for m, c in chunks(page, LINK_RE, key=_lid)]
    if not items and total is None:
        raise LayoutError("Car & Classic changed its page layout (no listings found). The tracker needs an update.")
    return items, total


def search(car, countries, max_pages=10):
    wanted = {c.upper() for c in countries}
    out, seen = [], set()
    complete = False
    for page in range(1, max_pages + 1):
        items, total = parse_page(http_get(build_search_url(car, page), source=NAME))
        new = 0
        for it in items:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            new += 1
            if not it["price"] or not matches_text(car, it["title"]):
                continue
            if it["country"] and it["country"] not in wanted:
                continue
            out.append(it)
        if not new or len(items) < PER_PAGE or (total is not None and page * PER_PAGE >= total):
            complete = True
            break
        polite_sleep()
    return SearchResult(out, None, complete)
