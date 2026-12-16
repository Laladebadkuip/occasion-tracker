"""Reads car listings from mobile.de (suchen.mobile.de), Germany's largest car marketplace.

mobile.de embeds the whole, already-structured result set in its search page, so we never
scrape visible HTML. It serves (and alternates between) several page implementations:

  A) Next.js App Router: an RSC "flight" stream of self.__next_f.push([1, "..."]) chunks
     holding a "searchResults" object whose array is `listings` (about 42 keys per listing).
  B) Legacy: window.__INITIAL_STATE__ = {...}, "searchResults" array is `items`
     (interleaved with advertising slots that have no numeric id).
  C) Reworked RSC page: `listings` items are cut down to ~15 keys; title, subtitle and photo
     only exist as props of rendered components (testIds like base-result-listing-3-title).

Listing item keys (observed in open-source scrapers of the live site): id, make, model,
title, shortTitle, subTitle, price{gross, grossAmount, grs{amount, localized}},
attr{fr: "08/2015", ml: "115.404 km", pw: "165 kW (224 PS)", ft: "Benzin", tr: "Automatik",
cn: "DE", z: "22087", loc: "Hamburg"}, previewImage{src, srcSet}, images[{uri}],
contactInfo/contact{name, typeLocalized, sellerType/enumType, location, country}, relativeUrl.

Search URL: /fahrzeuge/search.html?isSearchRequest=true&s=Car&vc=Car&ms=MAKEID;MODELID;;
with sb=doc&od=down for newest first and pageNumber=N (max ~50 pages).

mobile.de sits behind Akamai Bot Manager and robots.txt disallows the search path. This is
only meant for a few requests a day from a home connection.
"""
import json
import re
import urllib.parse

from .base import LayoutError  # noqa: F401
from .base import (FetchError, SearchResult, http_get, polite_sleep, digits as _digits, year_of, slug,
                   make_listing, matches_text)

KEY = "mobilede"
NAME = "mobile.de"
KIND = "marketplace"
NOTES = ("Germany's biggest marketplace, also lists dealers from other EU countries. Akamai bot protection: "
         "works only at low volume from a home IP (needs curl_cffi); expect occasional blocks.")
NOTES += " Blocks GitHub's servers; works when run on your own computer."
DEFAULT_ON = False

BASE = "https://suchen.mobile.de"
COUNTRIES = ["DE", "AT", "NL", "BE", "LU", "FR", "IT", "ES", "CH"]

# mobile.de numeric make ids. "verified" ids were seen in live mobile.de URLs/data quoted by
# open-source scrapers; the others are best guesses that get checked at runtime (see _resolve_ids).
MAKES = {
    "audi": (1900, True), "bmw": (3500, True), "citroen": (5900, True), "ford": (9000, True),
    "kia": (13200, True), "mclaren": (137, True), "mercedes-benz": (17200, True), "porsche": (20100, True),
    "toyota": (24100, True), "volkswagen": (25200, True),
    "lotus": (15500, False), "mazda": (16800, False),
}
MAKE_ALIASES = {"mercedes": "mercedes-benz", "vw": "volkswagen", "citroën": "citroen"}

# (make, model) -> modelId. Unknown models fall back to a make-only search filtered by model name.
MODELS = {
    ("audi", "q2"): 45, ("bmw", "320"): 10, ("porsche", "cayenne"): 18, ("volkswagen", "golf"): 14,
    ("mclaren", "750s"): 18,
}
MODEL_ALIASES = {"mx5": "mx-5", "mx 5": "mx-5", "miata": "mx-5"}

FUEL = {"B": "PETROL", "D": "DIESEL", "E": "ELECTRICITY", "2": "HYBRID", "3": "HYBRID_DIESEL", "L": "LPG"}
GEAR = {"M": "MANUAL_GEAR", "A": "AUTOMATIC_GEAR", "S": "SEMIAUTOMATIC_GEAR"}

_resolved = {}   # (make, model) -> (makeId, modelId|None), learned at runtime, per process
_warmed = False


def _make_key(make):
    k = slug(make)
    return MAKE_ALIASES.get(k, MAKE_ALIASES.get((make or "").strip().lower(), k))


def _model_key(model):
    m = (model or "").strip().lower()
    return slug(MODEL_ALIASES.get(m, m))


_ID_PATTERNS = [
    re.compile(r'ms=(\d+)(?:%3B|;)(\d*)'),
    re.compile(r'"ms"\s*:\s*"(\d+);(\d*)'),
    re.compile(r'makeId"?\s*[:=]\s*"?(\d+)"?[^{}]{0,80}?modelId"?\s*[:=]\s*"?(\d+)'),
    re.compile(r'makeId"?\s*[:=]\s*"?(\d+)()'),
]


def ids_from_page(html):
    """Find the (makeId, modelId) mobile.de embeds in a SEO landing page (/auto/<make>-<model>.html)."""
    text = html.replace('\\"', '"')
    for pat in _ID_PATTERNS:
        m = pat.search(text)
        if m:
            return int(m.group(1)), (int(m.group(2)) if m.group(2) else None)
    return None


def _resolve_ids(car):
    """Return (makeId, modelId|None). Unverified or unknown ids are looked up once on the site's own
    SEO page for the make/model; if that fails a verified/guessed table entry is used, else FetchError."""
    mk, md = _make_key(car.get("make")), _model_key(car.get("model"))
    if (mk, md) in _resolved:
        return _resolved[(mk, md)]
    make_id, verified = MAKES.get(mk, (None, False))
    model_id = MODELS.get((mk, md)) if md else None
    if not verified or (md and model_id is None):
        page = f"{BASE}/auto/{mk}{'-' + md if md else ''}.html"
        try:
            found = ids_from_page(http_get(page, source=NAME))
        except FetchError:
            found = None
        if found and (make_id is None or not verified or found[0] == make_id):
            make_id = found[0]
            model_id = model_id or (found[1] if md else None)
        polite_sleep()
    if make_id is None:
        raise FetchError(f"mobile.de: make '{car.get('make')}' not yet mapped. Paste a mobile.de search URL "
                         "as the custom URL for this car instead.")
    _resolved[(mk, md)] = (make_id, model_id)
    return make_id, model_id


def build_search_url(car, countries, page=1, ids=None):
    custom = (car.get("custom_url") or "").strip()
    if custom and "mobile.de" in custom:
        parts = urllib.parse.urlsplit(custom)
        q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k not in ("pageNumber", "sb", "od")]
        q += [("sb", "doc"), ("od", "down"), ("pageNumber", str(page))]
        return urllib.parse.urlunsplit(("https", "suchen.mobile.de", "/fahrzeuge/search.html",
                                        urllib.parse.urlencode(q), ""))
    make_id, model_id = ids if ids else _resolve_ids(car)
    q = [("isSearchRequest", "true"), ("s", "Car"), ("vc", "Car"), ("dam", "false"), ("lang", "en"),
         ("ms", f"{make_id};{model_id if model_id else ''};;"), ("sb", "doc"), ("od", "down"),
         ("pageNumber", str(page))]
    f = car.get("filters") or {}
    rng = lambda a, b: f"{a or ''}:{b or ''}" if (a or b) else None
    for param, value in (("fr", rng(f.get("year_from"), f.get("year_to"))),
                         ("p", rng(f.get("price_from"), f.get("price_to"))),
                         ("ml", rng(None, f.get("km_to")))):
        if value:
            q.append((param, value))
    for code in f.get("fuel") or []:
        if code in FUEL:
            q.append(("ft", FUEL[code]))
    for code in f.get("gear") or []:
        if code in GEAR:
            q.append(("tr", GEAR[code]))
    sel = [c for c in countries if c in COUNTRIES]
    if len(sel) == 1:   # one country: let the site filter; several: filter client-side on attr.cn
        q.append(("cn", sel[0]))
    return BASE + "/fahrzeuge/search.html?" + urllib.parse.urlencode(q, safe=";:")


# ---------------------------------------------------------------- extraction

_FLIGHT_RE = re.compile(r'self\.__next_f\.push\(\[1\s*,\s*("(?:[^"\\]|\\.)*")\s*\]\)', re.S)
_BLOCK_RE = re.compile(r"<title>[^<]*(Zugriff verweigert|Access Denied|Access denied)", re.I)
_SLOT_RE = re.compile(r'"(?:testId|data-testid)":"((?:base|tic|top)-result-listing-\d+)(-[a-z0-9-]+)?"')


def _flight(html):
    out = []
    for m in _FLIGHT_RE.finditer(html):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    return "".join(out)


def _balanced(s, start):
    """Return the balanced {...}/[...] slice starting at s[start], respecting JSON strings."""
    open_c = s[start]
    close_c = "}" if open_c == "{" else "]"
    depth, in_str, esc = 0, False, False
    for i in range(start, len(s)):
        c = s[i]
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif c == '"':
            in_str = not in_str
        elif not in_str:
            if c == open_c:
                depth += 1
            elif c == close_c:
                depth -= 1
                if depth == 0:
                    return s[start:i + 1]
    return None


def _find_search_results(haystack):
    key = '"searchResults":'
    at = haystack.find(key)
    while at != -1:
        brace = haystack.find("{", at + len(key))
        if brace != -1 and brace - at < len(key) + 5:
            raw = _balanced(haystack, brace)
            if raw:
                try:
                    obj = json.loads(raw)
                    if isinstance(obj.get("listings"), list) or isinstance(obj.get("items"), list):
                        return obj
                except ValueError:
                    pass
        at = haystack.find(key, at + 1)
    return None


def _enclosing_objects(s, offsets):
    """Innermost JSON object around each offset (single pass, inner objects close first)."""
    pending, found, stack = set(offsets), {}, []
    in_str = esc = False
    for i, c in enumerate(s):
        if not pending:
            break
        if esc:
            esc = False
            continue
        if c == "\\":
            esc = True
            continue
        if c == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if c == "{":
            stack.append(i)
        elif c == "}" and stack:
            start = stack.pop()
            for off in [o for o in pending if start < o < i]:
                pending.discard(off)
                try:
                    found[off] = json.loads(s[start:i + 1])
                except ValueError:
                    pass
    return found


def _render_tree_fields(flight):
    """Variant C: recover title/subtitle/photo from rendered component props, joined by slot testId."""
    marks = [(m.start(), m.group(1), m.group(2) or "") for m in _SLOT_RE.finditer(flight)]
    if not marks:
        return {}
    objs = _enclosing_objects(flight, [m[0] for m in marks])
    slot_to_id, by_slot = {}, {}
    for at, slot, suffix in marks:
        o = objs.get(at)
        if not isinstance(o, dict):
            continue
        if suffix == "" and o.get("listingId") is not None:
            slot_to_id.setdefault(slot, str(o["listingId"]))
        cur = by_slot.setdefault(slot, {})
        if suffix == "-title":
            for k in ("title", "subTitle", "shortTitle"):
                if o.get(k) and k not in cur:
                    cur[k] = o[k]
        elif suffix in ("-image", "-image-large") and o.get("src") and "previewImage" not in cur:
            cur["previewImage"] = {"src": o["src"]}
    out = {}
    for slot, fields in by_slot.items():
        lid = slot_to_id.get(slot)
        if lid:
            tgt = out.setdefault(lid, {})
            for k, v in fields.items():
                tgt.setdefault(k, v)
    return out


def _clean(v):
    return None if v in (None, "", "$undefined") else v


def _image(raw):
    src = None
    imgs = raw.get("images")
    if isinstance(imgs, list) and imgs and isinstance(imgs[0], dict):
        src = _clean(imgs[0].get("uri") or imgs[0].get("src"))
    prev = raw.get("previewImage") or {}
    if not src and isinstance(prev, dict):
        # srcSet: "https://...?rule=mo-160w 160w, ...?rule=mo-1024w 1024w"; take the one nearest 640w
        best = None
        for part in str(prev.get("srcSet") or "").split(","):
            bits = part.strip().split()
            if len(bits) == 2 and bits[1].endswith("w") and bits[1][:-1].isdigit():
                w = int(bits[1][:-1])
                if best is None or abs(w - 640) < abs(best[0] - 640):
                    best = (w, bits[0])
        src = best[1] if best else _clean(prev.get("src"))
    if not isinstance(src, str) or not src.strip():
        return None
    src = src.strip()
    if src.startswith("//"):
        src = "https:" + src
    elif not re.match(r"https?://", src, re.I):
        src = "https://" + src
    # the image CDN answers 400 without a size rule; thumbnails come as mo-160w
    if "rule=" not in src:
        src += ("&" if "?" in src else "?") + "rule=mo-1024w"
    else:
        src = re.sub(r"rule=mo-(160|240|360)w", "rule=mo-1024w", src)
    return src


def _price(raw):
    p = raw.get("price")
    if isinstance(p, (int, float)) and not isinstance(p, bool):
        return int(p)
    p = p if isinstance(p, dict) else {}
    grs = p.get("grs") if isinstance(p.get("grs"), dict) else {}
    for v in (p.get("grossAmount"), grs.get("amount")):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return int(round(v))
    for v in (p.get("gross"), grs.get("localized"), raw.get("p")):
        if _clean(v):
            return _digits(v)
    return None


def _text(v):
    if isinstance(v, dict):
        v = v.get("localized") or v.get("name")
    v = _clean(v)
    return str(v) if v is not None else ""


def parse_listing(raw):
    a = raw.get("attr") or {}
    contact = raw.get("contactInfo") or raw.get("contact") or {}
    lid = str(raw.get("id"))
    make, model = _text(raw.get("make")), _text(raw.get("model"))
    title = _text(raw.get("shortTitle")) or " ".join(x for x in (make, model) if x) or _text(raw.get("title"))
    version = _text(raw.get("subTitle"))
    if not version and raw.get("title") and title and _text(raw.get("title")) != title:
        version = _text(raw.get("title")).replace(title, "", 1).strip()
    stype = str(contact.get("sellerType") or contact.get("enumType") or raw.get("st") or "").upper()
    seller = _text(contact.get("name")) or _text(raw.get("sellerName"))
    if not seller and ("PRIVATE" in stype or "privat" in str(contact.get("typeLocalized") or "").lower()):
        seller = "Private seller"
    city = _text(a.get("loc")) or re.sub(r"^[A-Z]{0,2}-?\d{4,5}\s*", "", _text(contact.get("location")))
    mileage = _digits(_clean(a.get("ml")))
    return make_listing(KEY, lid, f"{BASE}/fahrzeuge/details.html?id={lid}", title, _price(raw),
                        version=version, mileage=mileage, year=year_of(_clean(a.get("fr"))),
                        fuel=_text(a.get("ft")), gear=_text(a.get("tr")), power=_text(a.get("pw")),
                        image=_image(raw), country=_text(a.get("cn")) or _text(contact.get("country")),
                        city=city, seller=seller)


def parse_page(html):
    """Return (listings, total, pages, has_next). Raises FetchError on block pages or layout changes."""
    if _BLOCK_RE.search(html[:5000]) or ("Zugriff verweigert" in html[:20000] and "searchResults" not in html):
        raise FetchError("mobile.de bot protection refused the request (access denied page). "
                         "Wait a few hours before refreshing again.")
    flight = _flight(html)
    variant, obj = "rsc", _find_search_results(flight) if flight else None
    if obj is None:
        variant, obj = "legacy", _find_search_results(html)
    if obj is None:
        raise LayoutError("mobile.de changed its page layout (no listing data found). The tracker needs an update.")
    raw_items = obj.get("listings") if isinstance(obj.get("listings"), list) else obj.get("items")
    items = [r for r in raw_items if isinstance(r, dict) and re.fullmatch(r"\d+", str(r.get("id", "")))]
    if variant == "rsc" and any(_clean(r.get("title")) is None and _clean(r.get("shortTitle")) is None
                                for r in items):
        extra = _render_tree_fields(flight)
        for r in items:
            for k, v in extra.get(str(r["id"]), {}).items():
                if _clean(r.get(k)) is None:
                    r[k] = v
    nums = lambda k: obj.get(k) if isinstance(obj.get(k), int) and not isinstance(obj.get(k), bool) else None
    has_next = obj.get("hasNextPage") if isinstance(obj.get("hasNextPage"), bool) else None
    return [parse_listing(r) for r in items], nums("numResultsTotal"), nums("numPages"), has_next


def _warm_up():
    """Land on the home page once per process so the search isn't the session's first request."""
    global _warmed
    if not _warmed:
        _warmed = True
        try:
            http_get("https://www.mobile.de/", source=NAME)
            polite_sleep(2.5)
        except FetchError:
            pass


def search(car, countries, max_pages=3):
    custom = "mobile.de" in (car.get("custom_url") or "")
    _warm_up()
    ids = None if custom else _resolve_ids(car)
    model_in_url = custom or (ids and ids[1])
    sel = set(c for c in countries if c in COUNTRIES)
    out, seen = [], set()
    total, complete, matched_any, got_any = None, False, False, False
    headers = {"Accept-Language": "de-DE,de;q=0.9,en;q=0.8", "Referer": "https://www.mobile.de/"}
    for page in range(1, max(1, max_pages) + 1):
        html = http_get(build_search_url(car, countries, page, ids), headers=headers, source=NAME)
        items, total_, pages, has_next = parse_page(html)
        total = total if total_ is None else total_
        for it in items:
            got_any = True
            if not custom:
                if it["title"] != "Listing":   # title unknown: keep it, the make filter is server-side
                    if not matches_text({"make": car.get("make")}, it["title"], it["version"]):
                        continue
                    matched_any = True
                if not model_in_url and not matches_text(car, it["title"], it["version"]):
                    continue   # make-only search: drop other models
            if it["country"] and sel and it["country"] not in sel:
                continue
            if it["id"] not in seen and it["price"]:
                seen.add(it["id"])
                out.append(it)
        if not items or has_next is False or (pages is not None and page >= pages):
            complete = bool(model_in_url) and len(sel) in (1, len(COUNTRIES))
            break
        polite_sleep(4.0)
    if got_any and not matched_any and not out and not custom:
        raise FetchError(f"mobile.de returned cars that are not {car.get('make')}: the make id in the tracker "
                         "looks wrong. Paste a mobile.de search URL as the custom URL instead.")
    return SearchResult(out, total if model_in_url else None, complete)
