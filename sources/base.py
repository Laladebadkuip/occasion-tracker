"""Shared helpers and the contract every listing source must follow.

A source module lives in sources/<key>.py and defines:

    KEY       = "marktplaats"                 # unique id, lowercase
    NAME      = "Marktplaats"                 # display name
    COUNTRIES = ["NL"]                        # ISO 3166-1 alpha-2 codes it covers ("GB" for the UK)
    KIND      = "marketplace" | "classic" | "dealer" | "aggregator" | "auction" | "club"
    NOTES     = "one line on reliability / limits"
    DEFAULT_ON = True                         # optional; False = not pre-selected for new cars
    BASE      = "https://www.marktplaats.nl"  # host of the advert pages, needed to read their details
    LINK      = "https://..."                 # optional; search page a person can open
    DETAILS   = False                         # optional; never read this site's advert pages
    CRAWL_DELAY = 10                          # optional; seconds between two advert pages, when robots.txt asks
    EVERY = 11.5 * 3600                       # optional; seconds between searches of this site

With EVERY set, a car is searched again only that long after its last successful search, on forced scans too,
and only on full scans. Until then its listings and status stay as they are. A failed search is retried on the
next full scan.

    def search(car: dict, countries: list[str], max_pages: int) -> SearchResult

`car` looks like:
    {"make": "Lotus", "model": "Elise", "filters": {}}
The collector always requests all supported countries and passes no view filters.
`max_pages` bounds how many result pages to request (1 on quick refreshes).

search() must return SearchResult(listings, total, complete) where each listing is
a dict made with make_listing(). Raise FetchError with a short, human message
(it is shown in the UI) when the site blocks us or the layout changed.
Never invent data: if a field is unknown leave it None/"".
"""
import random
import re
import time
from dataclasses import dataclass, field

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9,nl;q=0.8,de;q=0.7,fr;q=0.6",
}

try:  # curl_cffi mimics a real Chrome TLS handshake; many bot filters accept it where urllib is blocked
    from curl_cffi import requests as _cffi  # type: ignore
    _session = _cffi.Session(impersonate="chrome")
except Exception:  # pragma: no cover
    _session = None


class FetchError(Exception):
    pass


class BlockedError(FetchError):
    """The site refused us (HTTP 401/403/429/503 or a bot check)."""


class LayoutError(FetchError):
    """The page or API no longer looks the way the parser expects."""


@dataclass
class SearchResult:
    listings: list = field(default_factory=list)
    total: int | None = None
    complete: bool = False   # True only if every matching listing on the site was returned
    unavailable_countries: tuple = ()  # Preserve prior stock where a regional scan failed.


RETRY_STATUSES = (403, 429, 503)


def http_get(url, headers=None, json_body=None, method="GET", timeout=30, source="the site"):
    """GET/POST a URL and return the response text. Raises FetchError on blocks/errors.

    A 403/429/503 is retried once after a short random pause before giving up."""
    status, text = _request(url, headers, json_body, method, timeout, source)
    if status in RETRY_STATUSES:
        time.sleep(random.uniform(3, 6))
        status, text = _request(url, headers, json_body, method, timeout, source)
    _dump(source, url, status, text)
    if status in (401, 403, 429, 503):
        raise BlockedError(f"Blocked by {source} (HTTP {status})")
    if status >= 400:
        raise FetchError(f"{source} returned HTTP {status}")
    return text


def _request(url, headers, json_body, method, timeout, source):
    h = dict(HEADERS)
    h.update(headers or {})
    if _session is not None:
        try:
            if method == "POST":
                r = _session.post(url, headers=h, json=json_body, timeout=timeout)
            else:
                r = _session.get(url, headers=h, timeout=timeout)
        except Exception as e:
            raise FetchError(f"Could not reach {source} ({e.__class__.__name__})")
        return r.status_code, r.text
    import json as _json
    import urllib.error
    import urllib.request
    data = _json.dumps(json_body).encode() if json_body is not None else None
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, headers=h, data=data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        raise FetchError(f"Could not reach {source} ({e})")


def classify_error(err):
    """Map an exception or message to 'blocked' or 'broken'."""
    if isinstance(err, BlockedError):
        return "blocked"
    if isinstance(err, LayoutError):
        return "broken"
    t = str(err).lower()
    if re.search(r"http (401|403|429|503)|blocked|bot check", t):
        return "blocked"
    return "broken"


def _dump(source, url, status, text):
    """Debug aid: with OT_DUMP_DIR set, save the first response per source (used to fix parsers)."""
    import os
    d = os.environ.get("OT_DUMP_DIR")
    if not d:
        return
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, slug(source) + ".html")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"<!-- {status} {url} -->\n{text or ''}")


def polite_sleep(seconds=1.5):
    time.sleep(seconds)


def digits(value):
    """'€ 12.950,-' -> 12950 ; 54000 -> 54000 ; None -> None"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value)
    s = re.split(r"[.,]\d{1,2}(?!\d)\s*$", s)[0] if re.search(r"[.,]\d{1,2}\s*$", s) and not re.search(r"[.,]\d{3}\s*$", s) else s
    d = re.sub(r"[^0-9]", "", s)
    return int(d) if d else None


def year_of(value):
    m = re.search(r"(19|20)\d{2}", str(value or ""))
    return int(m.group(0)) if m else None


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")


def make_listing(source, id, url, title, price, *, version="", mileage=None, year=None, fuel="", gear="",
                 power="", image=None, country="", city="", seller="", currency="EUR", listed_at=None,
                 color=None, description=None, url_color=None,
                 auction=False, sale_state="", sale_at=None, price_type="", estimate=""):
    """Normalised listing. `price` is an int in `currency` (the app converts GBP/CHF to EUR for display).

    Auction lots set auction=True and may have no price yet:
      sale_state  "upcoming" | "live" | "available" (unsold, still offered) | "sold" (a past result)
      sale_at     unix time the sale takes place, closes or took place
      price_type  "bid" | "estimate" (the low estimate) | "sold"
      estimate    the advertised range as text, e.g. "£20,000 - £25,000"
    """
    import exterior
    from vehicle_specs import advertised
    listing = {
        "id": f"{source}:{id}", "source": source, "url": url, "title": (title or "Listing").strip(),
        "version": (version or "").strip(), "price": price, "currency": currency, "mileage": mileage, "year": year,
        "fuel": fuel or "", "gear": gear or "", "power": power or "", "image": image, "country": (country or "").upper(),
        "city": city or "", "seller": seller or "", "listed_at": listed_at,
    }

    paint = exterior.color_from_text(dict(listing, color=color, description=description))
    if paint and exterior.explicit_paint(color):
        rank = exterior.FEED
    elif paint and exterior.color_from_text({"description": description}):
        rank = exterior.DESCRIPTION
    elif url_color and not color:
        paint, rank = exterior.explicit_paint(url_color), exterior.URL
    else:
        rank = exterior.TITLE
    if exterior.mixed_paint(color):
        listing.update(color="", color_rank=exterior.FEED)
    elif paint:
        listing.update(color=paint, color_rank=rank)
    listing.update(advertised(description, listing["title"]))
    if auction:
        listing.update(auction=1, sale_state=sale_state, sale_at=sale_at, price_type=price_type if price else "",
                       estimate=estimate)
    return listing


def matches_text(car, *texts):
    """True if make (and model, when set) appear in the given text. Use for sites without make/model filters."""
    blob = " ".join(t for t in texts if t).lower()
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    blob = norm(blob)
    for part in (car.get("make"), car.get("model")):
        if part and norm(part) not in blob:
            return False
    return True


_FUEL_WORDS = {"B": ("petrol", "gasoline", "benzin", "benzine", "essence", "super"), "D": ("diesel",),
               "E": ("electric", "elektr", "électrique"), "L": ("lpg",), "2": ("hybrid",), "3": ("hybrid",)}
_GEAR_WORDS = {"A": ("auto",), "M": ("manu", "handgeschakeld", "schalt", "manuelle"), "S": ("semi", "sequen")}


def apply_filters(car, listings):
    """Client-side filter pass, used for every source. Unknown values are kept (never hidden)."""
    f = car.get("filters") or {}
    out = []
    for l in listings:
        if f.get("year_from") and l["year"] and l["year"] < f["year_from"]: continue
        if f.get("year_to") and l["year"] and l["year"] > f["year_to"]: continue
        if f.get("price_from") and l["price"] and l["price"] < f["price_from"]: continue
        if f.get("price_to") and l["price"] and l["price"] > f["price_to"]: continue
        if f.get("km_to") and l["mileage"] and l["mileage"] > f["km_to"]: continue
        if f.get("fuel") and l["fuel"]:
            words = [w for c in f["fuel"] for w in _FUEL_WORDS.get(c, ())]
            if words and not any(w in l["fuel"].lower() for w in words): continue
        if f.get("gear") and l["gear"]:
            words = [w for c in f["gear"] for w in _GEAR_WORDS.get(c, ())]
            if words and not any(w in l["gear"].lower() for w in words): continue
        if f.get("keyword") and f["keyword"].lower() not in f"{l['title']} {l['version']}".lower(): continue
        out.append(l)
    return out


_MONTHS = {m: i + 1 for i, names in enumerate([
    ("jan", "januari", "januar", "janv"), ("feb", "februari", "februar", "févr", "fev"), ("mrt", "maart", "mar", "märz", "mars"),
    ("apr", "april", "avr"), ("mei", "mai", "may"), ("jun", "juni", "juin"), ("jul", "juli", "juil"),
    ("aug", "augustus", "august", "août"), ("sep", "sept", "september"), ("okt", "oct", "oktober", "october"),
    ("nov", "november"), ("dec", "dez", "december", "dezember", "déc")]) for m in names}


def parse_listed_date(text, now=None):
    """'Vandaag', 'Gisteren', 'Heute, 14:05', 'Gestern', '5 dec 26', '02.12.2026', ISO -> unix ts (local midnight-ish) or None."""
    import datetime as _dt
    if not text:
        return None
    s = str(text).strip().lower()
    now = now or time.time()
    today = _dt.datetime.fromtimestamp(now).replace(hour=12, minute=0, second=0, microsecond=0)
    tm = re.search(r"(\d{1,2}):(\d{2})", s)
    def at(d):
        if tm:
            d = d.replace(hour=int(tm.group(1)), minute=int(tm.group(2)))
        return d.timestamp()
    if s.startswith(("vandaag", "heute", "today", "aujourd")):
        return at(today)
    if s.startswith(("gisteren", "gestern", "yesterday", "hier")):
        return at(today - _dt.timedelta(days=1))
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return _dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12).timestamp()
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", s)
    if m:
        y = int(m.group(3)); y += 2000 if y < 100 else 0
        try:
            return _dt.datetime(y, int(m.group(2)), int(m.group(1)), 12).timestamp()
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})\s+([a-zäéû]+)\.?\s*(\d{2,4})?", s)
    if m and m.group(2)[:4] in _MONTHS or (m and m.group(2) in _MONTHS):
        mon = _MONTHS.get(m.group(2)) or _MONTHS.get(m.group(2)[:4]) or _MONTHS.get(m.group(2)[:3])
        y = int(m.group(3)) if m.group(3) else today.year
        y += 2000 if y < 100 else 0
        try:
            ts = _dt.datetime(y, mon, int(m.group(1)), 12).timestamp()
        except (ValueError, TypeError):
            return None
        return ts if ts <= now + 86400 else None
    return None
