"""Reads car listings from Gaspedaal.nl, a Dutch aggregator of many NL portals and dealer sites.

Search pages live at /{make}/{model} (100 listings per page) with query params
srt (sort; dt-d = newest ads), page, pmin/pmax (price), bmin/bmax (year), kmin/kmax (km).
Two structured sources are read, whichever the page carries:
  1. the Next.js __NEXT_DATA__ blob: listing dicts with Dutch keys (ad_id, price.totaal,
     car_data.algemeen/geschiedenis/motor, provider.aanbiedergegevens, photos, portals[].klik_url, url)
  2. JSON-LD ItemList of schema.org Car items (name, url, image, offers, mileageFromOdometer ...).
The listing url prefers the original portal/dealer URL; otherwise the Gaspedaal redirect or search#id.
The JSON helpers are reused by autotrack.py (same publisher, same data shape).
"""
import html as _html
import json
import re
import urllib.parse

from .base import BlockedError, LayoutError  # noqa: F401
from .base import (FetchError, SearchResult, http_get, polite_sleep, digits, year_of, slug, make_listing)

KEY = "gaspedaal"
NAME = "Gaspedaal"
COUNTRIES = ["NL"]
KIND = "aggregator"
NOTES = ("Dutch aggregator (AutoTrack, Marktplaats, dealer sites...). Reads embedded JSON; links go to the "
         "original portal where known. 100 results per page.")
BASE = "https://www.gaspedaal.nl"
PAGE_SIZE = 100

_FUEL = {"B": "benzine", "D": "diesel", "E": "elektrisch", "L": "lpg", "2": "hybride", "3": "hybride"}


def build_search_url(car, countries=None, page=1):
    custom = (car.get("custom_url") or "").strip()
    q = {}
    if custom and "gaspedaal" in custom:
        parts = urllib.parse.urlsplit(custom)
        path = parts.path or "/zoeken"
        q = dict(urllib.parse.parse_qsl(parts.query))
    else:
        path = "/" + slug(car["make"])
        if car.get("model"):
            path += "/" + slug(car["model"])
        f = car.get("filters") or {}
        fuels = {_FUEL[c] for c in (f.get("fuel") or []) if c in _FUEL}
        if len(fuels) == 1:  # the site takes one fuel as a path segment, e.g. /volkswagen/golf/diesel
            path += "/" + fuels.pop()
        for key, param in {"price_from": "pmin", "price_to": "pmax", "year_from": "bmin",
                           "year_to": "bmax", "km_to": "kmax"}.items():
            if f.get(key):
                q[param] = str(f[key])
    q["srt"] = "dt-d"
    if page > 1:
        q["page"] = str(page)
    else:
        q.pop("page", None)
    return BASE + path + "?" + urllib.parse.urlencode(q)


# ---------------------------------------------------------------- shared JSON helpers

_NEXT_RE = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I)
_BLOCK_RE = re.compile(r"captcha|cf-challenge|Just a moment\.\.\.|Access denied|px-captcha|datadome", re.I)
_ID_KEYS = ("ad_id", "advertentie_id", "advertentieId", "adId")


def g(d, *path):
    """Safe nested get: g(raw, 'car_data', 'algemeen', 'merknaam')."""
    for p in path:
        if isinstance(d, dict):
            d = d.get(p)
        elif isinstance(d, list) and isinstance(p, int) and -len(d) <= p < len(d):
            d = d[p]
        else:
            return None
    return d


def first(*vals):
    for v in vals:
        if v not in (None, "", [], {}):
            return v
    return None


def next_data(html):
    m = _NEXT_RE.search(html)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def find_ads(node, depth=0):
    """Locate the list of listing dicts (they carry ad_id / advertentie_id) anywhere in a JSON tree."""
    if depth > 12:
        return None
    if isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node[:3]) and any(k in node[0] for k in _ID_KEYS):
            return node
        for item in node:
            found = find_ads(item, depth + 1)
            if found:
                return found
    elif isinstance(node, dict):
        for v in node.values():
            found = find_ads(v, depth + 1)
            if found:
                return found
    return None


def find_total(node, depth=0):
    """Best-effort result count from common key names."""
    if depth > 6 or not isinstance(node, (dict, list)):
        return None
    items = node.items() if isinstance(node, dict) else enumerate(node)
    for k, v in items:
        if isinstance(k, str) and k.lower() in ("total", "totalcount", "total_count", "totalresults", "numberofresults",
                                                "aantal_resultaten", "aantalresultaten", "totaal_aantal",
                                                "totaalaantal") and isinstance(v, (int, str)):
            n = digits(v)
            if n is not None:
                return n
    for _, v in (node.items() if isinstance(node, dict) else enumerate(node)):
        if isinstance(v, (dict, list)):
            n = find_total(v, depth + 1)
            if n is not None:
                return n
    return None


def json_ld_cars(html):
    """Return (cars, numberOfItems) from JSON-LD ItemList / Car blocks."""
    cars, count = [], None

    def walk(node):
        nonlocal count
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            t = node.get("@type")
            types = t if isinstance(t, list) else [t]
            if "ItemList" in types:
                if digits(node.get("numberOfItems")) is not None:
                    count = digits(node.get("numberOfItems"))
                for el in node.get("itemListElement") or []:
                    walk(el.get("item", el) if isinstance(el, dict) else el)
            elif any(x in ("Car", "Vehicle", "Product", "Offer") for x in types if x):
                if "Offer" in types and isinstance(node.get("itemOffered"), dict):
                    item = dict(node["itemOffered"])
                    item.setdefault("offers", {k: v for k, v in node.items() if k != "itemOffered"})
                    cars.append(item)
                else:
                    cars.append(node)
            elif "@graph" in node:
                walk(node["@graph"])

    for m in _LD_RE.finditer(html):
        try:
            walk(json.loads(_html.unescape(m.group(1)).strip()))
        except ValueError:
            continue
    return cars, count


def _name(v):
    if isinstance(v, dict):
        return v.get("name") or ""
    if isinstance(v, list):
        return _name(v[0]) if v else ""
    return str(v) if v else ""


def ld_fields(raw, base):
    """Normalise a schema.org Car dict into keyword args for make_listing (plus id/url/title/price)."""
    offers = raw.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    seller = offers.get("seller") or raw.get("seller") or {}
    addr = seller.get("address") or {} if isinstance(seller, dict) else {}
    url = raw.get("url") or offers.get("url") or ""
    if url.startswith("/"):
        url = base + url
    image = raw.get("image")
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get("url") or image.get("contentUrl")
    if isinstance(image, str) and image.startswith("//"):
        image = "https:" + image
    mileage = raw.get("mileageFromOdometer")
    if isinstance(mileage, dict):
        mileage = mileage.get("value")
    engine = raw.get("vehicleEngine") or {}
    if isinstance(engine, list):
        engine = engine[0] if engine else {}
    power = engine.get("enginePower") if isinstance(engine, dict) else None
    if isinstance(power, dict):
        power = f"{power.get('value')} {power.get('unitText') or power.get('unitCode') or ''}".strip() if power.get("value") else ""
    rid = first(raw.get("sku"), raw.get("productID"), raw.get("identifier"), raw.get("@id"))
    if isinstance(rid, dict):
        rid = rid.get("value")
    if not rid and "#" in url:
        rid = url.rsplit("#", 1)[1]
    if not rid:
        m = re.search(r"(\d{6,})(?:\D*$)", url)
        rid = m.group(1) if m else url
    brand, model = _name(raw.get("brand") or raw.get("manufacturer")), _name(raw.get("model"))
    title = raw.get("name") or " ".join(x for x in (brand, model) if x)
    return {
        "id": str(rid), "url": url, "title": title,
        "price": digits(offers.get("price") or g(offers, "priceSpecification", "price")),
        "currency": offers.get("priceCurrency") or "EUR",
        "version": raw.get("vehicleConfiguration") or "",
        "mileage": digits(mileage),
        "year": year_of(first(raw.get("vehicleModelDate"), raw.get("productionDate"),
                              raw.get("dateVehicleFirstRegistered"), raw.get("modelDate"))),
        "fuel": _name(raw.get("fuelType") or engine.get("fuelType") if isinstance(engine, dict) else raw.get("fuelType")),
        "gear": _name(raw.get("vehicleTransmission")), "power": str(power or ""), "image": image,
        "city": addr.get("addressLocality") or "" if isinstance(addr, dict) else "",
        "seller": seller.get("name") or "" if isinstance(seller, dict) else "",
    }


def ad_fields(raw):
    """Normalise a Dutch-keyed listing dict (shared by Gaspedaal and AutoTrack) into common fields."""
    data = first(raw.get("car_data"), raw.get("autogegevens"), raw.get("carData")) or {}
    alg = data.get("algemeen") or {}
    hist = data.get("geschiedenis") or {}
    motor = data.get("motor") or {}
    prov = first(raw.get("provider"), raw.get("aanbieder")) or {}
    pg = prov.get("aanbiedergegevens") or {}
    price_obj = first(raw.get("price"), raw.get("prijs"))
    if isinstance(price_obj, dict):
        price = digits(first(price_obj.get("totaal"), price_obj.get("totaal_inclusief_btw"), price_obj.get("bedrag"),
                             price_obj.get("bedrag_inclusief_btw")))
    else:
        price = digits(price_obj)
    pk, kw = digits(motor.get("vermogen_pk")), digits(motor.get("vermogen_kw"))
    power = f"{pk} pk" if pk else (f"{kw} kW" if kw else "")
    make, model = alg.get("merknaam") or "", alg.get("modelnaam") or ""
    version = first(alg.get("uitvoering"), alg.get("commerciele_uitvoering"), alg.get("vehicle_configuration")) or ""
    seller = pg.get("naam") or ""
    if not seller and (prov.get("soort_slug") or "").startswith("particulier"):
        seller = "Private seller"
    return {
        "id": str(first(*(raw.get(k) for k in _ID_KEYS)) or ""),
        "title": " ".join(x for x in (make, model) if x) or raw.get("title") or "",
        "price": price, "version": version,
        "mileage": digits(first(hist.get("kilometerstand"), raw.get("kilometerstand"))),
        "year": year_of(first(hist.get("bouwjaar"), hist.get("datum_eerste_toelating_internationaal"), raw.get("bouwjaar"))),
        "fuel": alg.get("brandstofsoort") or "", "gear": alg.get("transmissietype") or "", "power": power,
        "city": pg.get("plaatsnaam") or "", "seller": seller,
    }


def is_block_page(html):
    return bool(_BLOCK_RE.search(html[:20000])) and "__NEXT_DATA__" not in html and "ld+json" not in html


# ---------------------------------------------------------------- Gaspedaal specifics

def _photo(raw):
    photos = raw.get("photos")
    if isinstance(photos, list):
        photos = photos[0] if photos else None
    if isinstance(photos, dict):
        url = first(photos.get("foto_groot"), photos.get("foto_xl"), photos.get("foto_klein"),
                    photos.get("foto_xxl"), photos.get("foto_origineel"))
    else:
        url = photos if isinstance(photos, str) else None
    if not url:
        media = raw.get("media") or {}
        lst = media.get("photos") if isinstance(media, dict) else None
        url = lst[0] if isinstance(lst, list) and lst and isinstance(lst[0], str) else None
        if isinstance(lst, list) and lst and isinstance(lst[0], dict):
            url = first(lst[0].get("foto_groot"), lst[0].get("url"))
    if isinstance(url, str) and url.startswith("//"):
        url = "https:" + url
    elif isinstance(url, str) and url.startswith("/"):
        url = BASE + url
    return url if isinstance(url, str) and url.startswith("http") else None


def _outbound(raw, ad_id, search_url):
    url = raw.get("url") or ""
    if isinstance(url, str) and url.startswith("http") and "gaspedaal.nl" not in url:
        return url  # original portal / dealer listing
    for p in raw.get("portals") or []:
        if isinstance(p, dict):
            u = first(p.get("klik_url"), p.get("url"))
            if isinstance(u, str) and u:
                return BASE + u if u.startswith("/") else u
    if isinstance(url, str) and url:
        return BASE + url if url.startswith("/") else url
    return f"{search_url.split('?')[0]}#{ad_id}"


def parse_ad(raw, search_url=BASE + "/zoeken"):
    f = ad_fields(raw)
    url = _outbound(raw, f["id"], search_url)
    return make_listing(KEY, f["id"] or url, url, f["title"], f["price"], version=f["version"], mileage=f["mileage"],
                        year=f["year"], fuel=f["fuel"], gear=f["gear"], power=f["power"], image=_photo(raw),
                        color=raw.get("color") or raw.get("kleur"), description=raw.get("description"),
                        country="NL", city=f["city"], seller=f["seller"])


def parse_ld(raw):
    f = ld_fields(raw, BASE)
    return make_listing(KEY, f["id"], f["url"], f["title"], f["price"], version=f["version"], mileage=f["mileage"],
                        year=f["year"], fuel=f["fuel"], gear=f["gear"], power=f["power"], image=f["image"],
                        color=raw.get("color"), description=raw.get("description"),
                        country="NL", city=f["city"], seller=f["seller"])


# The current site is an App Router build: no __NEXT_DATA__, the ads travel in the RSC flight data
# (self.__next_f.push) as "occasions":[{advertentieId, autogegevens, prijs.totaalInclusiefBtw, gpFotos,
# portalen:[{klikUrl, portaalBeschrijving}]}] with camelCase keys.
_RSC_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_AS24_THUMB = re.compile(r"/\d+x\d+(\.\w+)$")


def rsc_occasions(html):
    """Return (occasions, numberOfPages) from the RSC flight payload, or (None, None)."""
    chunks = []
    for m in _RSC_RE.finditer(html):
        try:
            chunks.append(json.loads(m.group(1)))
        except ValueError:
            continue
    s = "".join(chunks)
    i = s.find('"occasions":[')
    if i < 0:
        return None, None
    try:
        occ, _ = json.JSONDecoder().raw_decode(s[i + len('"occasions":'):])
    except ValueError:
        return None, None
    pages = re.search(r'"numberOfPages":(\d+)', s[max(0, i - 400):i])
    return [o for o in occ if isinstance(o, dict)], int(pages.group(1)) if pages else None


def _big_image(url):
    """Gaspedaal's cdn URL wraps the portal's own picture in ?source=; use that, at a larger size where known."""
    if not isinstance(url, str):
        return None
    m = re.search(r"[?&]source=(https?://[^&]+)", url)
    src = m.group(1) if m else url
    if "pictures.autoscout24.net" in src:
        src = _AS24_THUMB.sub(r"/720x540\1", src)
    return src


def parse_occasion(o, search_url=BASE + "/zoeken"):
    ad_id = o.get("advertentieId")
    alg = g(o, "autogegevens", "algemeen") or {}
    hist = g(o, "autogegevens", "geschiedenis") or {}
    motor = g(o, "autogegevens", "motor") or {}
    pg = g(o, "aanbieder", "aanbiedergegevens") or {}
    clean = lambda v: "" if v in (None, "$undefined") else v
    url = ""
    portals = [p for p in o.get("portalen") or [] if isinstance(p, dict) and p.get("klikUrl")]
    if portals:
        url = portals[0]["klikUrl"]
        url = BASE + url if url.startswith("/") else url
    else:
        url = f"{search_url.split('?')[0]}#{ad_id}"
    kw = digits(motor.get("vermogenKw"))
    foto = o.get("gpFotos") or {}
    title = " ".join(x for x in (alg.get("merknaam"), alg.get("modelnaam")) if x)
    ver = alg.get("uitvoering") or ""
    return make_listing(
        KEY, ad_id, url, title, digits(g(o, "prijs", "totaalInclusiefBtw")), version=ver,
        mileage=digits(hist.get("kilometerstand")), year=year_of(hist.get("bouwjaar")),
        fuel=(alg.get("brandstofsoort") or "").capitalize(), gear=(alg.get("transmissietype") or "").capitalize(),
        color=alg.get("kleur") or alg.get("basiskleur"),
        power=f"{kw} kW" if kw else "", image=_big_image(first(foto.get("fotoGroot"), foto.get("fotoKlein"))),
        country="NL", city=clean(pg.get("plaatsnaam")), seller=clean(pg.get("naamsvermelding")))


def parse_page(html, search_url=BASE + "/zoeken"):
    """Return (listings, total)."""
    data = next_data(html)
    ads = find_ads(data) if data else None
    if ads:
        props = g(data, "props", "pageProps") or data
        return [parse_ad(a, search_url) for a in ads if isinstance(a, dict)], find_total(props)
    occ, pages = rsc_occasions(html)
    if occ:
        return [parse_occasion(o, search_url) for o in occ], (len(occ) if pages == 1 else None)
    cars, count = json_ld_cars(html)
    if cars:
        out = [parse_ld(c) for c in cars]
        for l in out:  # JSON-LD carries no outbound link: fall back to the search page anchored at the ad
            if l["id"].startswith("gaspedaal:http"):
                l["id"] = "gaspedaal:" + l["id"].rsplit("#", 1)[-1]
            if not l["url"]:
                l["url"] = f"{search_url.split('?')[0]}#{l['id'].split(':', 1)[1]}"
        return out, None  # ItemList numberOfItems is the page count, not the total
    if is_block_page(html):
        raise BlockedError("Gaspedaal blocked the request (bot check). Try again later.")
    if data is not None or re.search(r"geen (resultaten|auto'?s) gevonden|0 auto'?s", html, re.I):
        return [], 0
    raise LayoutError("Gaspedaal changed its page layout (no listing data found). The tracker needs an update.")


def search(car, countries, max_pages=10):
    out, seen = [], set()
    total, complete, page_len = None, False, None
    for page in range(1, max_pages + 1):
        url = build_search_url(car, countries, page)
        items, total_ = parse_page(http_get(url, source=NAME), url)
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
