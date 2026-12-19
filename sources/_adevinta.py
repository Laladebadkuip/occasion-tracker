"""Shared code for the two Adevinta Benelux marketplaces: Marktplaats.nl and 2dehands.be.

Both sites serve their search pages from the same JSON endpoint:

    GET https://<host>/lrp/api/search?l1CategoryId=91&l2CategoryIds[]=<make>&...

  l1CategoryId=91          "Auto's" (cars)
  l2CategoryIds[]=<id>     the make (Lotus=127). The API honours the plural form; the
                           singular l2CategoryId is sent too for older deployments.
  attributesById[]=<id>    attribute values: model (Lotus Elise=10817), fuel (Benzine=473),
                           transmission (Automaat=534, Handgeschakeld=535). The ids are the
                           same on both sites (seen in the /f/<name>/<id>/ filter links).
  attributeRanges[]=Key:from:to   PriceCents, constructionYear, mileage ("null" = open end)
  sortBy=SORT_INDEX&sortOrder=DECREASING   newest first
  limit/offset             offset is aligned to a multiple of limit by the API

Make ids come from the category tree vendored by jensjeflensje/marktplaats-py (shared by
2dehands). Models are resolved through MODEL_IDS, then through the "model" facet the API
returns for a make search, and finally through a free-text query plus matches_text().
"""
import json
import re
import urllib.parse

from .base import parse_listed_date, BlockedError, LayoutError  # noqa: F401
from .base import FetchError, SearchResult, digits, http_get, make_listing, matches_text, polite_sleep, slug

CARS_L1 = 91
PAGE_SIZE = 100

MAKE_IDS = {
    "abarth": 2932, "aiways": 3217, "aixam": 2152, "alfa-romeo": 92, "alpina": 2937, "aston-martin": 2153,
    "alpine": 2936, "audi": 93, "austin": 2154, "bentley": 2148, "bmw": 96, "bugatti": 2938, "buick": 97,
    "byd": 3213, "cadillac": 98, "chevrolet": 99, "chrysler": 100, "citroen": 101, "cupra": 3051, "dacia": 2660,
    "daewoo": 103, "daihatsu": 105, "dodge": 108, "dongfeng": 3227, "donkervoort": 109, "ds": 2933,
    "ferrari": 110, "fiat": 111, "fisker": 2829, "ford": 112, "ford-usa": 113, "genesis": 3223, "gmc": 2949,
    "honda": 114, "hummer": 2149, "hongqi": 3221, "hyundai": 115, "infiniti": 2659, "isuzu": 3212,
    "jaguar": 117, "jeep": 118, "kia": 119, "lada": 2155, "lamborghini": 122, "lancia": 123,
    "land-rover": 124, "landwind": 2831, "leapmotor": 3226, "lexus": 125, "lincoln": 2150, "lotus": 127,
    "lucid": 3218, "lynk-co": 3211, "maserati": 128, "mazda": 129, "mclaren": 2935, "mercedes-benz": 130,
    "mercury": 131, "mg": 132, "mini": 133, "mitsubishi": 134, "nio": 3214, "nissan": 135, "oldsmobile": 136,
    "opel": 138, "peugeot": 140, "polestar": 2934, "pontiac": 143, "porsche": 144, "renault": 146,
    "rolls-royce": 2156, "rover": 147, "saab": 148, "seat": 150, "seres": 3220, "skoda": 151, "smart": 152,
    "spyker": 2939, "ssangyong": 2151, "subaru": 153, "suzuki": 154, "tesla": 2830, "toyota": 155,
    "triumph": 156, "vinfast": 3216, "volkswagen": 157, "volvo": 158, "voyah": 3225, "xpeng": 3215,
    "zeekr": 3224,
}
MAKE_ALIASES = {"mercedes": "mercedes-benz", "vw": "volkswagen", "citroen": "citroen", "alfa": "alfa-romeo",
                "landrover": "land-rover", "rolls": "rolls-royce", "lynk-and-co": "lynk-co"}

# Model attribute ids observed in the /f/<model>/<id>/ links of the Lotus pages (same on both sites).
MODEL_IDS = {
    ("lotus", "2-eleven"): 10815, ("lotus", "elan"): 10816, ("lotus", "eletre"): 14017,
    ("lotus", "elise"): 10817, ("lotus", "elite"): 10818, ("lotus", "esprit"): 10819,
    ("lotus", "europa"): 10820, ("lotus", "evora"): 10821, ("lotus", "exige"): 10822,
    ("lotus", "super-seven"): 10823,
}
FUEL_IDS = {"B": 473, "D": 474, "E": 11756, "2": 13838, "3": 13839, "L": 475}
GEAR_IDS = {"A": 534, "M": 535}

_model_cache = {}  # (host, make_id, model_slug) -> attribute id or None


def make_id(make):
    s = slug((make or "").replace("ë", "e").replace("&", ""))
    s = MAKE_ALIASES.get(s, s)
    return MAKE_IDS.get(s)


def _range(key, lo, hi, scale=1):
    if not lo and not hi:
        return None
    fmt = lambda v: str(int(v) * scale) if v else "null"
    return f"{key}:{fmt(lo)}:{fmt(hi)}"


def build_params(car, page=1, model_attr=None, extra=()):
    """Query parameters for one result page, as a list of (key, value) pairs."""
    f = car.get("filters") or {}
    mid = make_id(car.get("make"))
    text = []
    if not mid and car.get("make"):
        text.append(car["make"])
    if car.get("model") and not model_attr:
        text.append(car["model"])
    p = [("l1CategoryId", str(CARS_L1))]
    if mid:
        p += [("l2CategoryIds[]", str(mid)), ("l2CategoryId", str(mid))]
    p += [("query", " ".join(text)), ("searchInTitleAndDescription", "true"),
          ("limit", str(PAGE_SIZE)), ("offset", str((page - 1) * PAGE_SIZE)),
          ("sortBy", "SORT_INDEX"), ("sortOrder", "DECREASING"), ("viewOptions", "list-view")]
    for r in (_range("PriceCents", f.get("price_from"), f.get("price_to"), 100),
              _range("constructionYear", f.get("year_from"), f.get("year_to")),
              _range("mileage", None, f.get("km_to"))):
        if r:
            p.append(("attributeRanges[]", r))
    ids = []
    if model_attr:
        ids.append(model_attr)
    # Only send a single fuel/gear value: how the API combines several ids of one group is unverified.
    fuels = f.get("fuel") or []
    if len(fuels) == 1 and fuels[0] in FUEL_IDS:
        ids.append(FUEL_IDS[fuels[0]])
    gears = f.get("gear") or []
    if len(gears) == 1 and gears[0] in GEAR_IDS:
        ids.append(GEAR_IDS[gears[0]])
    p += [("attributesById[]", str(i)) for i in ids]
    p += list(extra)
    return p


def build_url(host, car, page=1, model_attr=None, extra=()):
    return f"https://{host}/lrp/api/search?" + urllib.parse.urlencode(build_params(car, page, model_attr, extra))


def parse_json(text, name):
    try:
        data = json.loads(text)
    except ValueError:
        low = (text or "")[:4000].lower()
        if "captcha" in low or "access denied" in low or "challenge" in low:
            raise BlockedError(f"{name} showed a bot check instead of results. Try again later.")
        raise LayoutError(f"{name} returned an unexpected page (no JSON). The tracker needs an update.")
    if not isinstance(data, dict) or "listings" not in data:
        raise LayoutError(f"{name} changed its search API (no listings field). The tracker needs an update.")
    return data


def model_from_facets(data, model):
    """Find the attribute id of `model` in the API's facets (e.g. the "model" facet of a make search)."""
    want = slug(model)
    for facet in data.get("facets") or []:
        if not isinstance(facet, dict) or "model" not in str(facet.get("key", "")).lower():
            continue
        for g in facet.get("attributeGroup") or []:
            if not isinstance(g, dict) or g.get("attributeValueId") is None:
                continue
            if want in (slug(g.get("attributeValueLabel")), slug(g.get("attributeValueKey"))):
                return int(g["attributeValueId"])
    return None


def attributes(raw):
    out = {}
    for a in list(raw.get("attributes") or []) + list(raw.get("extendedAttributes") or []):
        if not isinstance(a, dict) or not isinstance(a.get("key"), str):
            continue
        v = a.get("value")
        if v is None and a.get("values"):
            v = ", ".join(str(x) for x in a["values"])
        if v is not None:
            out.setdefault(a["key"], str(v))
    return out


def _image(raw):
    for pic in raw.get("pictures") or []:
        if isinstance(pic, dict):
            u = pic.get("largeUrl") or pic.get("mediumUrl") or pic.get("url")
            if isinstance(u, str) and u:
                return _abs_img(u)
    for u in raw.get("imageUrls") or []:
        if isinstance(u, str) and u:
            return _abs_img(u).replace("$_82.", "$_83.")
    return None


def _abs_img(u):
    if u.startswith("//"):
        u = "https:" + u
    return u.replace("$_#.", "$_83.")


def parse_listing(raw, key, host, country):
    item_id = str(raw.get("itemId") or "")
    vip = raw.get("vipUrl") or ""
    if vip.startswith("/"):
        url = f"https://{host}{vip}"
    elif vip:
        url = vip
    else:
        url = f"https://link.{host.removeprefix('www.')}/{item_id}"
    pi = raw.get("priceInfo") or {}
    cents = pi.get("priceCents")
    price = int(cents) // 100 if isinstance(cents, (int, float)) and cents > 0 else None
    attrs = attributes(raw)
    loc = raw.get("location") or {}
    seller = (raw.get("sellerInformation") or {}).get("sellerName") or ""
    year = digits(attrs.get("constructionYear"))
    year = year if year and 1900 <= year <= 2100 else None
    return make_listing(
        key, item_id or url, url, raw.get("title") or "", price,
        mileage=digits(attrs.get("mileage")), year=year, fuel=attrs.get("fuel") or "",
        gear=attrs.get("transmission") or "", power=attrs.get("power") or attrs.get("enginePower") or "",
        color=attrs.get("color") or attrs.get("colour") or attrs.get("carColor"),
        description=raw.get("description") or raw.get("descriptionText"),
        image=_image(raw), country=loc.get("countryAbbreviation") or country,
        city=loc.get("cityName") or "", seller=seller, listed_at=parse_listed_date(raw.get("date")))


def parse_page(data, key, host, country):
    items = [parse_listing(r, key, host, country) for r in (data.get("listings") or [])[:PAGE_SIZE]
             if isinstance(r, dict) and r.get("itemId")]
    return items, digits(data.get("totalResultCount"))


def search(car, max_pages, *, key, name, host, country, extra=()):
    """Run a newest-first search over up to max_pages pages and return a SearchResult."""
    mid = make_id(car.get("make"))
    model = (car.get("model") or "").strip()
    model_attr = None
    first = None
    if model and mid:
        ck = (host, mid, slug(model))
        model_attr = MODEL_IDS.get((slug(car.get("make")), slug(model))) or _model_cache.get(ck)
        if model_attr is None and ck not in _model_cache:
            # Ask for the make once; its facets list the models with their attribute ids.
            first = parse_json(http_get(build_url(host, car, 1, None, extra), headers=_json_headers(host),
                                        source=name), name)
            model_attr = _model_cache[ck] = model_from_facets(first, model)
            if model_attr is not None:
                first = None
                polite_sleep()
    out, seen = [], set()
    total, complete = None, False
    for page in range(1, max_pages + 1):
        if page == 1 and first is not None:
            data = first
        else:
            data = parse_json(http_get(build_url(host, car, page, model_attr, extra),
                                       headers=_json_headers(host), source=name), name)
        raw = (data.get("listings") or [])[:PAGE_SIZE]
        total_ = digits(data.get("totalResultCount"))
        total = total if total_ is None else total_
        for r in raw:
            if not isinstance(r, dict) or not r.get("itemId"):
                continue
            it = parse_listing(r, key, host, country)
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            if (not mid or (model and not model_attr)) and not matches_text(
                    car, it["title"], attributes(r).get("model"), attributes(r).get("brand"), car.get("make") if mid else ""):
                continue
            out.append(it)
        if len(raw) < PAGE_SIZE or (total is not None and page * PAGE_SIZE >= total):
            complete = True
            break
        if page < max_pages:
            polite_sleep()
    return SearchResult(out, total if (mid and (not model or model_attr)) else None, complete)


def _json_headers(host):
    return {"Accept": "application/json, text/plain, */*", "Referer": f"https://{host}/l/auto-s/",
            "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin"}
