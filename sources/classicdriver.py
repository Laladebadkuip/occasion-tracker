"""Reads dealer listings from Classic Driver (classicdriver.com) through its public JSON API.

Classic Driver documents a read-only API in https://www.classicdriver.com/llms.txt:
  /en/api/options/makes?type=car              -> {"items": [{"id", "label", "alias", "count", ...}]}
  /en/api/options/models?type=car&make={id}   -> same shape (Lotus: Elise=13565, Elise S1=1487, ...)
  /en/api/search/cars?make=&model=&location=&year_min=&year_max=&price_min=&price_max=&mileage_max=
                      &sort=ds_created&sort_order=desc&nit=<=50&offset=
      -> {"count": int, "items": [{"nid", "alias", "title", "img", "country", "seller_name", "seller_type",
          "manufactured_year", "mileage": {"quantity", "unit"}, "price": [{"type", "amount", "currency"}], ...}]}
Make/model take numeric ids, so we resolve them first. `location` takes one ISO country per request.
Prices are in each dealer's own currency (EUR, GBP, CHF, USD, ...); we keep that currency as is and
skip "price on request" listings (no amount). The site asks for at most ~1 request/second.
"""
import json
import re
import urllib.parse

from exterior import paint_field

from .base import BlockedError, LayoutError  # noqa: F401
from .base import FetchError, SearchResult, http_get, make_listing, matches_text, polite_sleep

KEY = "classicdriver"
NAME = "Classic Driver"
KIND = "classic"
COUNTRIES = ["NL", "BE", "DE", "LU", "FR", "AT", "CH", "IT", "ES", "GB"]
NOTES = ("Premium dealer marketplace across Europe, via Classic Driver's public JSON API. Prices in the dealer's "
         "currency; 'price on request' cars are skipped. Newest first.")
NOTES += " Blocks GitHub's servers; works when run on your own computer."
DEFAULT_ON = False

BASE = "https://www.classicdriver.com"
API = BASE + "/en/api"
PAGE_SIZE = 50
_cache = {}


def _get_json(url):
    text = http_get(url, headers={"Accept": "application/json"}, source=NAME)
    try:
        return json.loads(text)
    except ValueError:
        if "captcha" in text.lower() or "<html" in text[:500].lower():
            raise BlockedError("Classic Driver returned a web page instead of data (blocked or API changed).")
        raise LayoutError("Classic Driver's API answered with unreadable data. The tracker needs an update.")


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _pick(items, name):
    """Options whose label/alias starts with name (normalised); an exact match first.

    Classic Driver splits some models (Lotus has both "Elise" and "Elise S1"), so a search for "Elise"
    must not be narrowed to one model id when several start with that name.
    """
    n = _norm(name)
    hits = [i for i in items if _norm(i.get("label")).startswith(n) or _norm(i.get("alias")).startswith(n)]
    hits.sort(key=lambda i: n not in (_norm(i.get("label")), _norm(i.get("alias"))))
    return hits


def resolve_ids(car):
    """Returns (make_id, model_id). model_id is None when the model is missing or ambiguous."""
    key = (_norm(car.get("make")), _norm(car.get("model")))
    if key in _cache:
        return _cache[key]
    makes = _get_json(API + "/options/makes?type=car").get("items") or []
    found = _pick(makes, car["make"])
    if not found:
        raise FetchError(f"Classic Driver has no make called '{car['make']}'.")
    make_id, model_id = found[0]["id"], None
    if car.get("model"):
        polite_sleep(1.0)
        models = _get_json(API + f"/options/models?type=car&make={make_id}").get("items") or []
        hits = _pick(models, car["model"])
        if len(hits) == 1:  # several (e.g. Elise + Elise S1): search the make and match the title instead
            model_id = hits[0]["id"]
    _cache[key] = (make_id, model_id)
    return make_id, model_id


def build_search_url(car, make_id, model_id=None, location=None, offset=0):
    q = {"make": make_id, "sort": "ds_created", "sort_order": "desc", "nit": PAGE_SIZE, "offset": offset}
    if model_id:
        q["model"] = model_id
    if location:
        q["location"] = location
    f = car.get("filters") or {}
    for k, p in {"year_from": "year_min", "year_to": "year_max", "price_from": "price_min",
                 "price_to": "price_max", "km_to": "mileage_max"}.items():
        if f.get(k):
            q[p] = int(f[k])
    return API + "/search/cars?" + urllib.parse.urlencode(q)


def _price(prices):
    if isinstance(prices, dict):
        prices = [prices]
    for p in prices or []:
        if isinstance(p, dict) and isinstance(p.get("amount"), (int, float)) and p["amount"] > 0:
            return int(p["amount"]), (p.get("currency") or "EUR").upper(), p.get("type") or ""
    return None, "EUR", ""


def parse_item(raw):
    alias = (raw.get("alias") or "").lstrip("/")
    url = f"{BASE}/en/{alias}" if alias else ""
    title_full = re.sub(r"\s+", " ", raw.get("title") or "").strip()
    a = raw.get("analytics") or {}
    title, _, version = title_full.partition(" - ")
    title = re.sub(r"^(19|20)\d{2}\s+", "", title).strip() or " ".join(x for x in [a.get("make"), a.get("model")] if x)
    price, currency, ptype = _price(raw.get("price"))
    auction = "auction" in (ptype or "").lower()
    if auction:
        version = ("Auction " + version).strip()
    mil = raw.get("mileage") or {}
    mileage = mil.get("quantity") if isinstance(mil, dict) else None
    if isinstance(mileage, (int, float)):
        mileage = int(round(mileage * 1.609344)) if str(mil.get("unit", "")).lower().startswith("mile") else int(mileage)
    else:
        mileage = None
    year = raw.get("manufactured_year")
    year = int(year) if isinstance(year, (int, str)) and str(year).isdigit() else None
    img = raw.get("img") or None
    if img and img.startswith("/"):
        img = BASE + img
    return make_listing(KEY, raw.get("nid") or alias, url, title, price, version=version.strip(), mileage=mileage,
                        description=raw.get("description"), color=paint_field(raw, a),
                        year=year, image=img, country=raw.get("country") or a.get("country") or "",
                        seller=raw.get("seller_name") or raw.get("seller_type") or "", currency=currency,
                        auction=auction, sale_state="upcoming", price_type="estimate")


def parse_page(data):
    if not isinstance(data, dict) or "items" not in data:
        raise LayoutError("Classic Driver's API changed (no 'items' in the answer). The tracker needs an update.")
    raw = [r for r in data.get("items") or [] if isinstance(r, dict)]
    items = [parse_item(r) for r in raw if not r.get("sold")]
    count = data.get("count")
    return items, int(count) if isinstance(count, (int, float)) else None, len(raw)


def search(car, countries, max_pages=10):
    wanted = [c.upper() for c in countries]
    make_id, model_id = resolve_ids(car)
    # The API takes one country per request: query per country for small selections, else one
    # unfiltered query and filter on each listing's country here.
    locations = wanted if len(wanted) <= 3 else [None]
    out, seen, complete_all = [], set(), True
    for loc in locations:
        complete = False
        for page in range(max_pages):
            polite_sleep(1.0)
            items, count, n_raw = parse_page(_get_json(build_search_url(car, make_id, model_id, loc, page * PAGE_SIZE)))
            for it in items:
                if it["id"] in seen or not it["price"]:
                    continue
                if it["country"] and it["country"] not in wanted:
                    continue
                if not model_id and not matches_text(car, it["title"], it["version"]):
                    continue
                seen.add(it["id"])
                out.append(it)
            if n_raw < PAGE_SIZE or (count is not None and (page + 1) * PAGE_SIZE >= count):
                complete = True
                break
        complete_all = complete_all and complete
    return SearchResult(out, None, complete_all)
