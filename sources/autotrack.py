"""Read the Dutch AutoTrack brand inventory and match the requested model locally."""
import re
import time
import urllib.parse

from bs4 import BeautifulSoup

from exterior import paint_field

from .base import BlockedError, LayoutError, SearchResult, polite_sleep, slug, make_listing, matches_text, year_of
from ._cardscan import mileage_km
from ._inventory import euro, link, photo, public_text, text
from .gaspedaal import (ad_fields, find_ads, find_total, first, g, is_block_page, json_ld_cars, ld_fields, next_data, rsc_occasions)

KEY = "autotrack"
NAME = "AutoTrack"
COUNTRIES = ["NL"]
KIND = "marketplace"
NOTES = "Dutch dealer inventory. Searches the make and filters the model locally. Also covered by Gaspedaal."
DEFAULT_ON = False

BASE = "https://www.autotrack.nl"
CDN = "https://cdn.autotrack.nl"
PAGE_SIZE = 30
REUSE = 600  # seconds
_pages = {}  # url -> (time, html). Every saved car of a make reads the same pages.


def build_search_url(car, countries=None, page=1):
    custom = (car.get("custom_url") or "").strip()
    if custom and "autotrack" in custom:
        parts = urllib.parse.urlsplit(custom)
        path = parts.path or "/aanbod"
        q = dict(urllib.parse.parse_qsl(parts.query))
    else:
        brand = slug(car["make"])
        if page == 1:
            return BASE + "/aanbod/merk/" + brand
        path = "/aanbod"
        q = {"data.merkModel.filter.0.slug": brand}
    q.update(sortField="relevance", sortOrder="asc", pageNumber=str(page), pageSize=str(PAGE_SIZE))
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
                        color=paint_field(raw), description=raw.get("description"),
                        country="NL", city=f["city"], seller=f["seller"])


def parse_ld(raw):
    f = ld_fields(raw, BASE)
    if not f["id"] or not re.fullmatch(r"\d+", f["id"]):
        m = re.search(r"-(\d{6,})(?:[/?#]|$)", f["url"])
        f["id"] = m.group(1) if m else f["id"]
    return make_listing(KEY, f["id"], f["url"], f["title"], f["price"], version=f["version"], mileage=f["mileage"],
                        year=f["year"], fuel=f["fuel"], gear=f["gear"], power=f["power"], image=f["image"],
                        color=paint_field(raw), description=raw.get("description"),
                        country="NL", city=f["city"], seller=f["seller"])


def parse_page(html):
    """Return (listings, total)."""
    # Only import actual listing cards. The page can embed recommendations for other vehicles.
    if "data-vehicle-id" in html:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("a[data-vehicle-id][href]")
        rows = []
        for card in cards:
            def field(key):
                return text(card, f'[data-testid="{key}"]').rstrip(" ,")
            url = link(card, BASE, "/a/")
            title = field("vehicle-heading-naam")
            if not url or not title or not card["data-vehicle-id"]:
                continue
            rows.append(make_listing(KEY, card["data-vehicle-id"], url, title, euro(field("price-tag")),
                                     version=field("vehicle-tag-uitvoering"), year=year_of(field("vehicle-tag-bouwjaar")),
                                     mileage=mileage_km(field("vehicle-tag-kilometerstand")),
                                     power=field("vehicle-tag-power"), fuel=field("vehicle-tag-fuel"),
                                     gear=field("vehicle-tag-transmission"), seller=field("dealer-info-naam"),
                                     city=field("dealer-info-plaatsnaam"), country="NL", image=photo(card, BASE)))
        if rows and any(row["price"] for row in rows):
            return rows, None
        if cards:
            raise LayoutError("AutoTrack: no priced inventory cards recognised")
    data = next_data(html)
    ads = find_ads(data) if data else None
    if ads:
        props = g(data, "props", "pageProps") or data
        return [parse_ad(a) for a in ads if isinstance(a, dict)], find_total(props)
    occ, pages = rsc_occasions(html)  # App Router build (same publisher as Gaspedaal): camelCase occasions in the RSC payload
    if occ:
        from .gaspedaal import parse_occasion
        out = []
        for o in occ:
            l = parse_occasion(o, BASE + "/aanbod")
            l["id"], l["source"] = "autotrack:" + str(o.get("advertentieId")), KEY
            l["url"] = f"{BASE}/a/{o.get('advertentieId')}" if "gaspedaal.nl" in l["url"] or "#" in l["url"] else l["url"]
            out.append(l)
        return out, (len(out) if pages == 1 else None)
    cars, _ = json_ld_cars(html)
    if cars:
        return [parse_ld(c) for c in cars], None
    if is_block_page(html):
        raise BlockedError("AutoTrack blocked the request (bot check). Try again later.")
    if re.search(r"geen (resultaten|auto'?s|occasions) gevonden", html, re.I):
        return [], 0
    raise LayoutError("AutoTrack changed its page layout (no listing data found). The tracker needs an update.")


def search(car, countries, max_pages=10):
    out, seen = [], set()
    for page in range(1, max_pages + 1):
        url = build_search_url(car, countries, page)
        at, html = _pages.get(url, (0, None))
        if time.time() - at > REUSE:
            # A second visit within a minute often gets a page without ads.
            if page > 1:
                polite_sleep()
            at, html = time.time(), public_text(url, NAME)
        items, total = parse_page(html)
        _pages[url] = at, html
        before = len(seen)
        for it in items:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            if it["price"] and matches_text(car, it["title"]):
                out.append(it)
        if len(seen) == before or len(items) < PAGE_SIZE or (total is not None and len(seen) >= total):
            break
    # A missing advert in a partial make-wide scan is not evidence that it sold.
    return SearchResult(out, complete=False)
