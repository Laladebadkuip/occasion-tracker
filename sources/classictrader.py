"""Reads classic and modern-classic car listings from Classic Trader (classic-trader.com).

Classic Trader is an Astro site with no embedded JSON or JSON-LD: the result list is plain
server-side HTML. Each card links to /nl/oldtimer/advertentie/<make>/<model>/<variant>/<year>/<id>
and shows the year, title, subtitle, price, mileage (km or mi), power and a country flag
(/_astro/images/flags/<cc>.svg). We use the Dutch locale because it shows every price in EUR
(the site converts GBP/CHF asking prices to the visitor's currency). Results are sorted
"new offers first" by default, 15 per page, paged with ?page=N. The site has no country
parameter in the URL, so countries are filtered here on the card's flag.
"""
import re
import urllib.parse

from .base import BlockedError, LayoutError  # noqa: F401
from .base import FetchError, SearchResult, http_get, make_listing, polite_sleep, slug
from ._cardscan import attr_urls, chunks, mileage_km, power_hp, text_of

KEY = "classictrader"
NAME = "Classic Trader"
KIND = "classic"
COUNTRIES = ["NL", "BE", "DE", "LU", "FR", "AT", "CH", "IT", "ES", "GB"]
NOTES = ("Europe-wide classic marketplace (dealers, private, auction houses). Prices shown in EUR as converted by "
         "the site; auctions use the estimate. 'Price on request' cars are skipped. Country filtered on the card flag.")
BASE = "https://www.classic-trader.com"
SEARCH_PATH = "/nl/oldtimer/zoeken"
PER_PAGE = 15

LINK_RE = re.compile(r'href="(?P<url>(?:https?://www\.classic-trader\.com)?/[a-z]{2}/[a-z-]+/[a-z-]+/'
                     r'(?P<make>[a-z0-9-]+)/(?P<model>[a-z0-9-]+)/(?P<variant>[a-z0-9-]+)/(?P<year>\d{4})/(?P<id>\d+))"')
FLAG_RE = re.compile(r"/flags/([a-z]{2})\.svg", re.I)
TOTAL_RE = re.compile(r"(\d[\d.,]*)\s*(?:aanbiedingen|offers|Angebote|annonces|offerte|ofertas)\b", re.I)
_LABELS = ("prijs", "price", "kilometerstand", "mileage", "vermogen", "power", "carrosserie", "body",
           "verkoper", "dealer", "veilinghuis", "particulier", "fabrikant", "manufacturer", "niet voorzien")


def build_search_url(car, page=1):
    custom = (car.get("custom_url") or "").strip()
    if custom and "classic-trader" in custom:
        parts = urllib.parse.urlsplit(custom)
        q = dict(urllib.parse.parse_qsl(parts.query))
        q["page"] = str(page)
        return urllib.parse.urlunsplit(("https", parts.netloc, parts.path, urllib.parse.urlencode(q), ""))
    path = SEARCH_PATH + "/" + slug(car["make"])
    if car.get("model"):
        path += "/" + slug(car["model"])
    return BASE + path + (f"?page={page}" if page > 1 else "")


# Thousands may be split by dots, commas or spaces; one or two digits after a dot or comma are decimals.
_AMOUNT = r"(\d{1,3}(?:[.,\s]\d{3})+(?!\d)|\d+)(?:[.,](\d{1,2}))?(?![.,]?\d)([ \xa0\u202f]?[kK](?![A-Za-z/]))?"
# The last card runs into the page's own "Veilingen" links, so only the seller type or a full phrase counts.
_AUCTION = re.compile(r"\bveilinghuis\b|\bauction house\b|\bby auction\b")
MIN_PRICE = 500  # Sellers sometimes type "€ 55" for 55,000. No price is better than that one.


def _amount(m):
    value = int(re.sub(r"\D", "", m.group(1)))
    if m.group(3):  # "55k", "55,5k"
        value = round(float(f"{value}.{m.group(2) or 0}") * 1000)
    return value


def _price(text):
    """Returns (price, is_auction). Price None for 'price on request' or no price."""
    low = text.lower()
    auction = bool(_AUCTION.search(low))
    if re.search(r"op aanvraag|on request|auf anfrage|sur demande|su richiesta|a consultar", low):
        return None, auction
    m = re.search(r"€\s*" + _AMOUNT, text) or re.search(r"(?<![\d.,])" + _AMOUNT + r"\s*€", text)
    if m:
        return _amount(m), auction
    m = re.search(r"(?:estimate|schatting|schätzpreis|schätzung|estimation|stima)\D{0,20}?" + _AMOUNT + r"\s*(?:EUR|€)",
                  text, re.I)
    if m:
        return _amount(m), True
    return None, auction


def _seller(text):
    low = text.lower()
    if "veilinghuis" in low or "auction house" in low:
        return "Auction house"
    if "particulier" in low or "private" in low:
        return "Private seller"
    if "verkoper" in low or "dealer" in low or "handelaar" in low:
        return "Dealer"
    return ""


def _image(chunk):
    urls = attr_urls(chunk, r"cdn\.classic-trader\.com/.+\.(?:jpe?g|png|webp)")
    if not urls:
        return None
    return re.sub(r"/images/\d+_\d+_inset/", "/images/640_480_inset/", urls[0])


def parse_card(m, chunk):
    url = m.group("url")
    if url.startswith("/"):
        url = BASE + url
    text = text_of(chunk)
    lines = text.split("\n")
    make_word = m.group("make").replace("-", " ").lower()
    title, version = "", ""
    for i, ln in enumerate(lines):
        clean = re.sub(r"^\s*(19|20)\d{2}\s*\|\s*", "", ln)
        if clean.lower().replace("-", " ").startswith(make_word) and len(clean) < 120:
            title = clean
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if (nxt and len(nxt) <= 120 and not any(nxt.lower().startswith(l) for l in _LABELS)
                    and "€" not in nxt and not re.fullmatch(r"[\d\s.,/|kmiWhp-]+", nxt)):
                version = nxt
            break
    if not title:
        title = " ".join(w.capitalize() for w in f"{m.group('make')} {m.group('model')}".split("-"))
    price, auction = _price(text)
    if price and price < MIN_PRICE:
        price = None
    if re.search(r"\(\d+ aanbiedingen\)|\(\d+ (?:offers|angebote|listings)\)", title, re.I) or version.lower().endswith(" kopen"):
        title = re.sub(r"\s*\(\d+ [^)]*\)", "", title).strip()  # page header ("Lotus Elise (11 aanbiedingen)"), not a card title
        version = ""
    if auction:
        version = ("Auction (estimate) " + version).strip()
    flag = FLAG_RE.search(chunk)
    return make_listing(KEY, m.group("id"), url, title, price, version=version, mileage=mileage_km(text),
                        year=int(m.group("year")), description=text, power=power_hp(text), image=_image(chunk),
                        country=flag.group(1).upper() if flag else "", seller=_seller(text),
                        auction=auction, sale_state="upcoming", price_type="estimate")


def parse_page(page):
    """Returns (listings, total). Raises FetchError if the page is not a recognisable result page."""
    low = page[:5000].lower()
    if "captcha" in low or "cf-challenge" in low or "just a moment" in low:
        raise BlockedError("Classic Trader showed a bot check. Try again later.")
    t = TOTAL_RE.search(text_of(page))
    total = int(re.sub(r"\D", "", t.group(1))) if t else None
    items = [parse_card(m, c) for m, c in chunks(page, LINK_RE)]
    if not items and total is None:
        raise LayoutError("Classic Trader changed its page layout (no listings found). The tracker needs an update.")
    return items, total


def search(car, countries, max_pages=10):
    wanted = {c.upper() for c in countries}
    out, seen = [], set()
    total, complete, raw_count = None, False, 0
    for page in range(1, max_pages + 1):
        items, total_ = parse_page(http_get(build_search_url(car, page), source=NAME))
        total = total if total_ is None else total_
        raw_count += len(items)
        new = 0
        for it in items:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            new += 1
            if not it["price"]:
                continue
            if it["country"] and it["country"] not in wanted:
                continue
            out.append(it)
        if not new or len(items) < PER_PAGE or (total is not None and raw_count >= total):
            complete = True
            break
        polite_sleep()
    # total counts the whole site (all countries); only report it when it matches what we kept
    return SearchResult(out, total if len(wanted) == len(COUNTRIES) else None, complete)
