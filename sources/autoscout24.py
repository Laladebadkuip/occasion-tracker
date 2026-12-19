"""Reads car listings from AutoScout24 search pages.

AutoScout24 renders each search page with a JSON blob (<script id="__NEXT_DATA__">)
that holds the listings. We read that blob instead of scraping visible HTML, which
is far more stable. One site covers 8 countries through its `cy` parameter.
"""
import json
import re
import urllib.parse

from .base import LayoutError  # noqa: F401
from .base import (FetchError, SearchResult, http_get, polite_sleep, digits as _digits, slug, make_listing)

KEY = "autoscout24"
NAME = "AutoScout24"
KIND = "marketplace"
NOTES = "Largest European marketplace. Reads the JSON embedded in search pages; max ~400 results per search."
BASE = "https://www.autoscout24.com"

CY_FROM_ISO = {"NL": "NL", "BE": "B", "DE": "D", "LU": "L", "FR": "F", "AT": "A", "IT": "I", "ES": "E"}
COUNTRIES = list(CY_FROM_ISO)


def build_search_url(car, countries, page=1):
    custom = (car.get("custom_url") or "").strip()
    if custom and "autoscout24" in custom:
        parts = urllib.parse.urlsplit(custom)
        q = dict(urllib.parse.parse_qsl(parts.query))
        q.update(page=str(page), sort="age", desc="1")
        return urllib.parse.urlunsplit(("https", parts.netloc, parts.path, urllib.parse.urlencode(q, safe=","), ""))
    path = "/lst/" + slug(car["make"])
    if car.get("model"):
        path += "/" + slug(car["model"])
    q = {"atype": "C", "sort": "age", "desc": "1", "ustate": "N,U", "page": str(page),
         "cy": ",".join(CY_FROM_ISO[c] for c in countries if c in CY_FROM_ISO)}
    f = car.get("filters") or {}
    for key, param in {"year_from": "fregfrom", "year_to": "fregto", "price_from": "pricefrom",
                       "price_to": "priceto", "km_to": "kmto"}.items():
        if f.get(key):
            q[param] = str(f[key])
    if f.get("fuel"):
        q["fuel"] = ",".join(f["fuel"])
    if f.get("gear"):
        q["gear"] = ",".join(f["gear"])
    return BASE + path + "?" + urllib.parse.urlencode(q, safe=",")


_NEXT_RE = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def _find_listings(node):
    if isinstance(node, list):
        if node and isinstance(node[0], dict) and "price" in node[0] and ("vehicle" in node[0] or "url" in node[0]):
            return node
        for item in node:
            found = _find_listings(item)
            if found:
                return found
    elif isinstance(node, dict):
        for v in node.values():
            found = _find_listings(v)
            if found:
                return found
    return None


def _image(images):
    if not images:
        return None
    first = images[0]
    if isinstance(first, dict):
        first = first.get("url") or first.get("src") or next(iter(first.values()), None)
    if not isinstance(first, str):
        return None
    # thumbnails end in /250x188.webp; ask for a sharper one
    return re.sub(r"/\d+x\d+\.(webp|jpg|jpeg)$", r"/720x540.\1", first)


def offer_paint(url):
    """The token after the fuel is paint. Ignore color words in trim names."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    if parts.netloc not in ("www.autoscout24.com", "autoscout24.com") or not parts.path.startswith("/offers/"):
        return ""
    match = re.search(r"-(?:gasoline|diesel|electric|hybrid|lpg|cng|ethanol|hydrogen|petrol)-"
                      r"(black|white|red|blue|green|silver|gr[ae]y|yellow|orange|brown|beige|violet|purple|gold|pink)"
                      r"(?:-cat_[a-z0-9_]+)?-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}/?$", parts.path, re.I)
    return match[1] if match else ""


def parse_listing(raw):
    vehicle = raw.get("vehicle") or {}
    tracking = raw.get("tracking") or {}
    location = raw.get("location") or {}
    seller = raw.get("seller") or {}
    price_obj = raw.get("price") or {}
    details = {d.get("iconName"): d.get("data") for d in (raw.get("vehicleDetails") or []) if isinstance(d, dict)}

    price = _digits(tracking.get("price"))
    if price is None:
        price = _digits(price_obj.get("priceFormatted") if isinstance(price_obj, dict) else price_obj)
    mileage = _digits(tracking.get("mileage")) or _digits(vehicle.get("mileageInKm")) or _digits(details.get("mileage_road"))
    reg = tracking.get("firstRegistration") or details.get("calendar") or ""
    m = re.search(r"(19|20)\d{2}", str(reg))
    year = int(m.group(0)) if m else None

    url = raw.get("url") or ""
    if url.startswith("/"):
        url = BASE + url

    title = " ".join(x for x in [vehicle.get("make"), vehicle.get("model")] if x)
    seller_name = seller.get("companyName") or ("Private seller" if seller.get("type") == "Private" else seller.get("type") or "")
    return make_listing(KEY, raw.get("id") or url, url, title, price,
                        version=vehicle.get("modelVersionInput") or vehicle.get("variant") or "",
                        mileage=mileage, year=year, fuel=vehicle.get("fuel") or details.get("gas_pump") or "",
                        gear=vehicle.get("transmission") or details.get("transmission") or details.get("gearbox") or "",
                        color=vehicle.get("exteriorColor") or vehicle.get("bodyColor") or vehicle.get("color")
                              or tracking.get("color"), url_color=offer_paint(url),
                        description=raw.get("description") or vehicle.get("description"),
                        power=details.get("speedometer") or "", image=_image(raw.get("images")),
                        country=location.get("countryCode") or "", city=location.get("city") or "", seller=seller_name)


def parse_page(html):
    m = _NEXT_RE.search(html)
    if not m:
        raise LayoutError("AutoScout24 changed its page layout (no listing data found). The tracker needs an update.")
    data = json.loads(m.group(1))
    props = data.get("props", {}).get("pageProps", {})
    raw = props.get("listings")
    if raw is None:
        raw = _find_listings(props) or []
    total = _digits(props.get("numberOfResults"))
    pages = _digits(props.get("numberOfPages"))
    return [parse_listing(r) for r in raw if isinstance(r, dict)], total, pages


def search(car, countries, max_pages=10):
    out, seen = [], set()
    total, complete = None, False
    for page in range(1, max_pages + 1):
        html = http_get(build_search_url(car, countries, page), source=NAME)
        items, total_, pages = parse_page(html)
        total = total if total_ is None else total_
        for it in items:
            if it["id"] not in seen and it["price"]:
                seen.add(it["id"])
                out.append(it)
        if not items or (pages is not None and page >= pages) or (total is not None and len(out) >= total):
            complete = True
            break
        polite_sleep()
    return SearchResult(out, total, complete)
