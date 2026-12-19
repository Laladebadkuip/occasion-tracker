"""Reads car listings from PistonHeads classifieds (UK).

PistonHeads is a Next.js site backed by a GraphQL API (/api/graphql). Its search and
make/model landing pages are server-rendered: the first ~16 adverts of each page are in
the HTML, both as visible cards and as the GraphQL "Advert" objects in the embedded
page data (headline, price, year, specificationData, seller, fullSizeImageUrls ...).
The "View more" button then pages through GraphQL client-side; the exact query is not
public, so we stick to the server-rendered pages:

  1. /buy/<make>            -> make id + the model landing pages (Elise is split into
                               elise-s1 / elise-s2 / elise-s3)
  2. /buy/<make>/<model-x>  -> one page per matching model, newest adverts ("Latest")
  3. fallback: /buy/search?make-id=<id>[&keywords=<model>]

Structured data is preferred; the visible cards are parsed only if no data blob is found.
Mileage is converted from miles to km so the app's km filters work.
"""
import html as _html
import json
import re
import urllib.parse

from exterior import paint_field

from .base import BlockedError, LayoutError  # noqa: F401
from .base import (FetchError, SearchResult, http_get, polite_sleep, digits, year_of, slug, make_listing,
                   matches_text)

KEY = "pistonheads"
NAME = "PistonHeads"
COUNTRIES = ["GB"]
KIND = "classic"
NOTES = ("UK enthusiast classifieds, many Elises (all right-hand drive). Reads the server-rendered pages "
         "(~16 newest adverts per model page, the rest needs their private GraphQL API). Prices in GBP, miles converted to km.")
BASE = "https://www.pistonheads.com"
MILE = 1.609344
MAX_MODEL_PAGES = 8


# ---------------------------------------------------------------- embedded data

def _json_or_none(text):
    try:
        return json.loads(text)
    except Exception:
        return None


def embedded_json(html):
    """Every JSON document embedded in the page: __NEXT_DATA__, Next app-router flight
    chunks (self.__next_f.push), Apollo state, ld+json and other application/json scripts."""
    docs = []
    for m in re.finditer(r'<script[^>]*type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', html, re.S):
        d = _json_or_none(m.group(1).strip())
        if d is not None:
            docs.append(d)
    m = re.search(r'__APOLLO_STATE__\s*=\s*(\{.*?\});?\s*</script>', html, re.S)
    if m:
        d = _json_or_none(m.group(1))
        if d is not None:
            docs.append(d)
    flight = []
    for m in re.finditer(r'self\.__next_f\.push\((\[.*?\])\)\s*;?\s*</script>', html, re.S):
        arr = _json_or_none(m.group(1))
        if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], str):
            flight.append(arr[1])
    if flight:
        payload = "".join(flight)
        for line in re.split(r"\n(?=[0-9a-f]{1,6}:)", payload):
            m = re.match(r"[0-9a-f]{1,6}:(.*)", line, re.S)
            if m and m.group(1)[:1] in "[{":
                d = _json_or_none(m.group(1))
                if d is not None:
                    docs.append(d)
    return docs


def _resolve(node, refs, depth=0):
    """Inline Apollo-style {"__ref": "Seller:1"} references."""
    if depth > 6:
        return node
    if isinstance(node, dict):
        if set(node) == {"__ref"} and node["__ref"] in refs:
            return _resolve(refs[node["__ref"]], refs, depth + 1)
        return {k: _resolve(v, refs, depth + 1) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, refs, depth + 1) for v in node]
    return node


def _walk(node, pred, out, refs):
    if isinstance(node, dict):
        if pred(node):
            out.append(_resolve(node, refs))
            return
        for v in node.values():
            _walk(v, pred, out, refs)
    elif isinstance(node, list):
        for v in node:
            _walk(v, pred, out, refs)


def _g(d, *keys):
    """First present key, accepting camelCase or snake_case spellings."""
    for k in keys:
        for kk in (k, re.sub(r"([A-Z])", lambda m: "_" + m.group(1).lower(), k)):
            if isinstance(d, dict) and d.get(kk) not in (None, ""):
                return d[kk]
    return None


def _is_advert(d):
    return ("headline" in d and "price" in d and ("id" in d or "advertId" in d)) or d.get("__typename") == "Advert"


def find_adverts(html):
    adverts, refs, docs = [], {}, embedded_json(html)
    for doc in docs:
        if isinstance(doc, dict):
            refs.update({k: v for k, v in doc.items() if isinstance(v, dict) and ":" in k})
    for doc in docs:
        _walk(doc, _is_advert, adverts, refs)
    return adverts


# ---------------------------------------------------------------- parsing

def _km(miles):
    m = digits(miles)
    return round(m * MILE) if m is not None else None


def _city(location):
    loc = (location or "").strip()
    return re.sub(r",\s*(United Kingdom|UK|England|Scotland|Wales|Northern Ireland)$", "", loc, flags=re.I)


def _seller(sell):
    t = (_g(sell, "sellerType") or "").lower()
    name = _g(sell, "name") or ""
    if t.startswith("priv"):
        return "Private seller"
    return name or ("Trade seller" if t else "")


def parse_advert(raw, car=None):
    spec = _g(raw, "specificationData") or {}
    sell = _g(raw, "seller") or {}
    adv_id = str(_g(raw, "id", "advertId") or "")
    url = f"{BASE}/buy/listing/{adv_id}"
    make = _g(raw, "makeAnalyticsName", "make") or (car or {}).get("make") or ""
    model = _g(raw, "modelAnalyticsName", "model") or (car or {}).get("model") or ""
    headline = _g(raw, "headline") or ""
    title = " ".join(x for x in (make, model) if x) or headline
    images = _g(raw, "fullSizeImageUrls", "imageUrls", "thumbnailImageUrls") or []
    image = images[0] if isinstance(images, list) and images else (images if isinstance(images, str) else None)
    if isinstance(image, dict):
        image = image.get("url")

    price = digits(_g(raw, "price"))
    version = headline
    auction = _g(raw, "auctionDetails")
    on_auction = bool(_g(raw, "isPriceOnAuction") or auction)
    if on_auction:
        version = ("Auction, " + version).strip(", ")
        if isinstance(auction, dict):
            price = digits(_g(auction, "currentBid", "currentBidAmount")) or price
    if _g(raw, "isPriceOnApplication"):
        price = None
    power = _g(spec, "enginePower")
    power = f"{power} bhp" if isinstance(power, (int, float)) else (power or "")
    return make_listing(KEY, adv_id, url, title, price, version=version, mileage=_km(_g(spec, "mileage")),
                        year=digits(_g(raw, "year")) or year_of(headline), fuel=_g(spec, "fuelType") or "",
                        gear=_g(spec, "transmissionType", "transmission") or "", power=power, image=image,
                        color=paint_field(spec, raw), description=_g(raw, "description"),
                        country="GB", city=_city(_g(sell, "location")), seller=_seller(sell),
                        currency=(_g(raw, "currencyCode") or "GBP").upper(),
                        auction=on_auction, sale_state="live", price_type="bid")


_TAG = re.compile(r"<[^>]+>")
_CARD = re.compile(r'<a\b[^>]*href="(?:https://www\.pistonheads\.com)?/buy/listing/(\d+)[^"]*"[^>]*>(.*?)</a>', re.S)
_FUELS = ("Petrol", "Diesel", "Electric", "Hybrid", "Plug-in hybrid")
_GEARS = ("Manual", "Automatic", "Auto", "Semi-Auto")


def parse_cards(html, title_hint=""):
    """Fallback: read the visible advert cards."""
    out, seen = [], set()
    for m in _CARD.finditer(html):
        adv_id, inner = m.group(1), m.group(2)
        if adv_id in seen:
            continue
        text = _html.unescape(re.sub(r"\s+", " ", _TAG.sub(" ", inner))).strip()
        price = re.search(r"£\s?([\d,]+)", text)
        if not price:
            continue
        seen.add(adv_id)
        img = re.search(r'<img[^>]+(?:src|data-src)="(https://[^"]*pistonheads[^"]+)"', inner)
        after = text[price.end():].strip()
        hm = re.match(r"(.+?)\s(?:19|20)\d{2}\s", after + " ")  # card: "<headline> <year> <body> <miles> ..."
        headline = hm.group(1).strip() if hm else after[:80]
        miles = re.search(r"([\d,]+)\s*miles", text)
        yr = re.search(r"\b(19[5-9]\d|20[0-4]\d)\b(?!\s*miles)", after[len(headline):] or after)
        fuel = next((f for f in _FUELS if re.search(rf"\b{f}\b", text)), "")
        gear = next((g for g in _GEARS if re.search(rf"\b{g}\b", text)), "")
        seller = "Private seller" if "Private seller" in text else ("Trade seller" if "Trade seller" in text else "")
        title = title_hint or headline
        out.append(make_listing(KEY, adv_id, f"{BASE}/buy/listing/{adv_id}", title, digits(price.group(1)),
                                version=headline, mileage=_km(miles.group(1)) if miles else None,
                                year=int(yr.group(1)) if yr else year_of(headline), fuel=fuel, gear=gear,
                                image=img.group(1) if img else None, country="GB", seller=seller, currency="GBP"))
    return out


def parse_page(html, car=None, title_hint=""):
    """Returns (listings, total) for a PistonHeads search or landing page."""
    if re.search(r"captcha|cf-chl|Attention Required|Access denied", html[:5000], re.I):
        raise BlockedError("PistonHeads showed a bot check. Try again later or slow the refresh interval.")
    raw = find_adverts(html)
    items = [parse_advert(r, car) for r in raw if _g(r, "id", "advertId")]
    if not items:
        items = parse_cards(html, title_hint)
    m = (re.search(r"([\d,]+)\s+[^<>]{0,80}?cars?\s+found", html)
         or re.search(r"We have\s+([\d,]+)\s", html) or re.search(r"of\s+([\d,]+)\s+results", html))
    total = digits(m.group(1)) if m else None
    return items, total


def model_pages(html, make_slug, model):
    """Model landing slugs on /buy/<make> that belong to `model` (elise -> elise-s1, elise-s2 ...)."""
    want = slug(model)
    found = []
    for s in re.findall(rf'href="(?:{re.escape(BASE)})?/buy/{re.escape(make_slug)}/([a-z0-9-]+)"', html):
        if s in ("year", "colour", "fuel", "body-type") or s in found:
            continue
        if s == want or s.startswith(want + "-"):
            found.append(s)
    return found


def make_id(html):
    m = re.search(r"make-id=(\d+)", html)
    return m.group(1) if m else None


def search_url(mid, car, model_kw=True):
    q = [("make-id", mid)]
    if car.get("model") and model_kw:
        q.append(("keywords", car["model"]))
    f = car.get("filters") or {}
    if f.get("price_from") or f.get("price_to"):
        q += [("price", str(f.get("price_from") or 0)), ("price", str(f.get("price_to") or 9999999))]
    return f"{BASE}/buy/search?" + urllib.parse.urlencode(q)


def search(car, countries, max_pages=1):
    make_slug = slug(car.get("make"))
    if not make_slug:
        raise FetchError("PistonHeads needs a make to search.")
    try:
        landing = http_get(f"{BASE}/buy/{make_slug}", source=NAME)
    except FetchError as e:
        if "HTTP 404" in str(e):
            raise FetchError(f"PistonHeads has no make page for '{car.get('make')}'.")
        raise
    mid = make_id(landing)
    pages = []  # (url, from_model_page)
    if car.get("model"):
        for s in model_pages(landing, make_slug, car["model"])[:MAX_MODEL_PAGES]:
            pages.append((f"{BASE}/buy/{make_slug}/{s}", True))
    if pages and mid:
        # the make page only lists popular sub-models (e.g. Exige S3 but not S1/S2): also run a keyword search
        pages.append((search_url(mid, car), False))
    if not pages:
        if not mid:
            raise LayoutError("PistonHeads changed its page layout (no make id found). The tracker needs an update.")
        pages.append((search_url(mid, car), False))

    out, seen, total = [], set(), 0
    for i, (url, from_model) in enumerate(pages):
        if i:
            polite_sleep()
        html = http_get(url, source=NAME)
        hint = ""
        if from_model:  # e.g. "Lotus Elise S2" for /buy/lotus/elise-s2 (only used when cards are parsed)
            hint = f"{car['make']} " + url.rsplit("/", 1)[1].replace("-", " ").title()
        items, t = parse_page(html, car, hint)
        if from_model or len(pages) == 1:
            total = None if (t is None or total is None) else total + t
        for it in items:
            if it["id"] in seen or not it["price"]:
                continue
            if not from_model and not matches_text(car, it["title"], it["version"]):
                continue
            if from_model and not _keep_on_model_page(car, it):
                continue
            seen.add(it["id"])
            out.append(it)
    complete = total is not None and len(out) >= total
    return SearchResult(out, total or None, complete)


def _keep_on_model_page(car, l):
    """Model pages carry sponsored adverts of other models of the same make; drop those
    when their headline clearly names the make but not the model."""
    head = l["version"].lower()
    make = (car.get("make") or "").lower()
    if make and make in head and not matches_text(car, l["version"]):
        return False
    return True
