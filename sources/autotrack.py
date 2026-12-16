"""Reads car listings from AutoTrack.nl (Dutch marketplace, same publisher as Gaspedaal).

Search pages: /aanbod/merk/{make}/model/{model}?sortField=datumGeplaatst&sortOrder=desc&pageNumber=N&pageSize=30
Data is read from the Next.js __NEXT_DATA__ blob (listing dicts with Dutch keys: advertentie_id, prijs.totaal,
autogegevens.algemeen/geschiedenis/motor, aanbieder.aanbiedergegevens, media.photos, url) or, failing that,
from JSON-LD ItemList / Car blocks. Photos are relative paths served from cdn.autotrack.nl.
"""
import re
import urllib.parse

from .base import FetchError, SearchResult, http_get, polite_sleep, slug, make_listing
from .gaspedaal import (ad_fields, find_ads, find_total, first, g, is_block_page, json_ld_cars, ld_fields, next_data)

KEY = "autotrack"
NAME = "AutoTrack"
COUNTRIES = ["NL"]
KIND = "marketplace"
NOTES = "Large Dutch marketplace (mostly dealers). Reads embedded JSON; 30 results per page, newest first."
BASE = "https://www.autotrack.nl"
CDN = "https://cdn.autotrack.nl"
PAGE_SIZE = 30


def build_search_url(car, countries=None, page=1):
    custom = (car.get("custom_url") or "").strip()
    if custom and "autotrack" in custom:
        parts = urllib.parse.urlsplit(custom)
        path = parts.path or "/aanbod"
        q = dict(urllib.parse.parse_qsl(parts.query))
    else:
        path = "/aanbod/merk/" + slug(car["make"])
        if car.get("model"):
            path += "/model/" + slug(car["model"])
        q = {}
    # Filters (price/year/km/fuel/gear) are applied afterwards by the app: AutoTrack's own filter params are unverified.
    q.update(sortField="datumGeplaatst", sortOrder="desc", pageNumber=str(page), pageSize=str(PAGE_SIZE))
    return BASE + path + "?" + urllib.parse.urlencode(q)


def _photo(raw):
    media = raw.get("media") or {}
    photos = media.get("photos") if isinstance(media, dict) else None
    if not photos:
        photos = first(raw.get("photos"), raw.get("fotos"), raw.get("images"))
    p = photos[0] if isinstance(photos, list) and photos else photos
    if isinstance(p, dict):
        p = first(p.get("foto_groot"), p.get("url"), p.get("src"), p.get("path"))
    if not isinstance(p, str) or not p:
        return None
    if p.startswith("//"):
        p = "https:" + p
    elif not p.startswith("http"):
        p = CDN + "/" + p.lstrip("/")
    if "cdn.autotrack.nl" in p and "?" not in p:
        p += "?h=338&w=450"
    return p


def _url(raw, ad_id):
    u = raw.get("url") or raw.get("detailUrl") or ""
    if isinstance(u, str) and u.startswith("/"):
        u = BASE + u
    if isinstance(u, str) and u.startswith("http"):
        return u
    return f"{BASE}/a/{ad_id}" if ad_id else BASE + "/aanbod"


def parse_ad(raw):
    f = ad_fields(raw)
    url = _url(raw, f["id"])
    return make_listing(KEY, f["id"] or url, url, f["title"], f["price"], version=f["version"], mileage=f["mileage"],
                        year=f["year"], fuel=f["fuel"], gear=f["gear"], power=f["power"], image=_photo(raw),
                        country="NL", city=f["city"], seller=f["seller"])


def parse_ld(raw):
    f = ld_fields(raw, BASE)
    if not f["id"] or not re.fullmatch(r"\d+", f["id"]):
        m = re.search(r"-(\d{6,})(?:[/?#]|$)", f["url"])
        f["id"] = m.group(1) if m else f["id"]
    return make_listing(KEY, f["id"], f["url"], f["title"], f["price"], version=f["version"], mileage=f["mileage"],
                        year=f["year"], fuel=f["fuel"], gear=f["gear"], power=f["power"], image=f["image"],
                        country="NL", city=f["city"], seller=f["seller"])


def parse_page(html):
    """Return (listings, total)."""
    data = next_data(html)
    ads = find_ads(data) if data else None
    if ads:
        props = g(data, "props", "pageProps") or data
        return [parse_ad(a) for a in ads if isinstance(a, dict)], find_total(props)
    cars, _ = json_ld_cars(html)
    if cars:
        return [parse_ld(c) for c in cars], None
    if is_block_page(html):
        raise FetchError("AutoTrack blocked the request (bot check). Try again later.")
    if data is not None or re.search(r"geen (resultaten|auto'?s|occasions) gevonden", html, re.I):
        return [], 0
    raise FetchError("AutoTrack changed its page layout (no listing data found). The tracker needs an update.")


def search(car, countries, max_pages=10):
    out, seen = [], set()
    total, complete, page_len = None, False, None
    for page in range(1, max_pages + 1):
        items, total_ = parse_page(http_get(build_search_url(car, countries, page), source=NAME))
        page_len = page_len or len(items)
        total = total if total_ is None else total_
        new = 0
        for it in items:
            if it["id"] not in seen and it["price"]:
                seen.add(it["id"])
                out.append(it)
                new += 1
        if not items or new == 0 or len(items) < min(page_len, PAGE_SIZE) or (total is not None and len(out) >= total):
            complete = True
            break
        polite_sleep()
    return SearchResult(out, total, complete)
