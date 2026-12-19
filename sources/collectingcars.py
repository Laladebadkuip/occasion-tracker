"""Reads live auctions from Collecting Cars (online auctions, UK/EU and worldwide).

The /buy page is a server-rendered Algolia InstantSearch page. It honours the InstantSearch
URL state (?query=...&refinementList[listingStage][0]=live&page=N) and embeds the Algolia
hits in the page data. Hit fields (as seen in scraper output): objectID/auctionId, title,
slug, listingStage, saleFormat, lotType, currentBid, currencyCode, dtStageEndsUTC,
location, countryCode, mainImageUrl/mainImagePath, makeName/modelName/variantName,
vendorType, noReserve, features{modelYear, mileage, fuelType, transmission, driveSide}.

Lots are worldwide (AU, NZ, US, Bahrain ...), so we keep only lots located in the
countries the user switched on. Price is the current bid, in the lot's own currency.
"""
import datetime as _dt
import html as _html
import json
import re
import urllib.parse

from exterior import paint_field

from .base import (FetchError, SearchResult, http_get, polite_sleep, digits, year_of, make_listing, matches_text)

KEY = "collectingcars"
NAME = "Collecting Cars"
COUNTRIES = ["GB", "NL", "BE", "DE", "LU", "FR", "AT", "CH", "IT", "ES"]
KIND = "classic"
NOTES = ("Online auctions, live lots only (price = current bid, in the lot's currency; 0 bids = no price). "
         "Mostly UK lots (right-hand drive), some EU; filtered on lot location. Cloudflare may block.")
BASE = "https://collectingcars.com"
IMG = "https://images.collectingcars.com"
MILE = 1.609344

COUNTRY_NAMES = {
    "united kingdom": "GB", "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "netherlands": "NL", "belgium": "BE", "germany": "DE", "luxembourg": "LU", "france": "FR", "austria": "AT",
    "switzerland": "CH", "italy": "IT", "spain": "ES",
}
CURRENCY_SYMBOLS = [("NZ$", "NZD"), ("A$", "AUD"), ("US$", "USD"), ("HK$", "HKD"), ("S$", "SGD"), ("CHF", "CHF"),
                    ("£", "GBP"), ("€", "EUR"), ("$", "USD")]


# ---------------------------------------------------------------- embedded data

def _json_or_none(text):
    try:
        return json.loads(text)
    except Exception:
        return None


def embedded_json(html):
    """JSON blobs in the page: __NEXT_DATA__ / application/json scripts and Next flight chunks."""
    docs = []
    # The Algolia results of the query itself (the other blobs hold unrelated featured lots).
    m = re.search(r'InstantSearchInitialResults"\)\]\s*=\s*', html)
    if m:
        try:
            d, _ = json.JSONDecoder().raw_decode(html[m.end():])
            docs.append({"__instantsearch__": d})
        except ValueError:
            pass
    for m in re.finditer(r'<script[^>]*type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', html, re.S):
        d = _json_or_none(m.group(1).strip())
        if d is not None:
            docs.append(d)
    flight = []
    for m in re.finditer(r'self\.__next_f\.push\((\[.*?\])\)\s*;?\s*</script>', html, re.S):
        arr = _json_or_none(m.group(1))
        if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], str):
            flight.append(arr[1])
    if flight:
        for line in re.split(r"\n(?=[0-9a-f]{1,6}:)", "".join(flight)):
            m = re.match(r"[0-9a-f]{1,6}:(.*)", line, re.S)
            if m and m.group(1)[:1] in "[{":
                d = _json_or_none(m.group(1))
                if d is not None:
                    docs.append(d)
    return docs


def _is_hit(d):
    return "slug" in d and ("listingStage" in d or "currentBid" in d or "dtStageEndsUTC" in d)


def _walk(node, out):
    if isinstance(node, dict):
        if _is_hit(node):
            out.append(node)
            return
        for v in node.values():
            _walk(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, out)


def _find_nbpages(node):
    if isinstance(node, dict):
        if isinstance(node.get("nbPages"), int) and "hits" in node:
            return node["nbPages"]
        for v in node.values():
            r = _find_nbpages(v)
            if r is not None:
                return r
    elif isinstance(node, list):
        for v in node:
            r = _find_nbpages(v)
            if r is not None:
                return r
    return None


# ---------------------------------------------------------------- parsing

def _end_time(value):
    """dtStageEndsUTC as ISO text, 'YYYY-MM-DD HH:MM:SS' or epoch seconds/ms -> aware datetime."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        v = value / 1000 if value > 1e11 else value
        return _dt.datetime.fromtimestamp(v, _dt.timezone.utc)
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?", str(value))
    if not m:
        return None
    y, mo, d, h, mi, s = (int(x or 0) for x in m.groups())
    return _dt.datetime(y, mo, d, h, mi, s, tzinfo=_dt.timezone.utc)


def _auction_version(end, extra=()):
    parts = ["Auction" + (f", ends {end.day} {end.strftime('%b')}" if end else "")]
    parts += [x for x in extra if x]
    return " · ".join(parts)


def _mileage_km(text):
    n = digits(re.sub(r"\(.*?\)", "", str(text or "")))
    if n is None:
        return None
    return round(n * MILE) if re.search(r"mile", str(text), re.I) else n


def parse_hit(hit):
    feats = hit.get("features") or {}
    slug_ = hit.get("slug") or ""
    url = f"{BASE}/for-sale/{slug_}"
    image = hit.get("mainImageUrl") or (IMG + hit["mainImagePath"] if hit.get("mainImagePath") else None)
    end = _end_time(hit.get("dtStageEndsUTC") or hit.get("stageEndsAt"))
    drive = feats.get("driveSide") or ""
    version = _auction_version(end, [hit.get("variantName") or "", drive,
                                     "No reserve" if hit.get("noReserve") else ""])
    title = hit.get("title") or " ".join(x for x in (hit.get("makeName"), hit.get("modelName")) if x)
    vendor = (hit.get("vendorType") or "").lower()
    seller = {"private": "Private seller", "trade": "Trade seller"}.get(vendor, vendor.title())
    return make_listing(KEY, hit.get("auctionId") or hit.get("objectID") or slug_, url, title,
                        digits(hit.get("currentBid")) or None, version=version,
                        color=paint_field(feats, hit),
                        mileage=_mileage_km(feats.get("mileage")),
                        year=digits(feats.get("modelYear")) or year_of(title), fuel=feats.get("fuelType") or "",
                        gear=feats.get("transmission") or "", image=image, country=hit.get("countryCode") or "",
                        city=hit.get("location") or "", seller=seller,
                        currency=(hit.get("currencyCode") or "GBP").upper(),
                        auction=True, sale_state="live", price_type="bid", sale_at=end.timestamp() if end else None)


def _keep_hit(hit):
    stage = (hit.get("listingStage") or hit.get("stage") or "live").lower()
    fmt = (hit.get("saleFormat") or "auction").lower()
    lot = (hit.get("lotType") or "car").lower()
    return stage == "live" and fmt == "auction" and lot == "car"


_TAG = re.compile(r"<[^>]+>")
_CARD = re.compile(r'<a\b[^>]*href="(?:https://collectingcars\.com)?/for-sale/([a-z0-9-]+)"[^>]*>(.*?)</a>', re.S)


def _country_from_location(loc):
    last = loc.rsplit(",", 1)[-1].strip().lower()
    return COUNTRY_NAMES.get(last, "")


def parse_cards(html, now=None):
    """Fallback: visible lot cards ('<title> <bid> <time left> <location>')."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    out, seen = [], set()
    for m in _CARD.finditer(html):
        slug_, inner = m.group(1), m.group(2)
        text = _html.unescape(re.sub(r"\s+", " ", _TAG.sub(" ", inner))).strip()
        if slug_ in seen or not text:
            continue
        bid = cur = None
        for sym, code in CURRENCY_SYMBOLS:
            bm = re.search(re.escape(sym) + r"\s?([\d,]+)", text)
            if bm:
                bid, cur = digits(bm.group(1)), code
                break
        if bid is None:
            continue
        seen.add(slug_)
        title_m = re.match(r"((?:19|20)\d{2}\s.+?)\s+(?:Current bid|Bid|Live|NZ\$|A\$|US\$|CHF|£|€|\$)", text)
        title = title_m.group(1) if title_m else slug_.replace("-", " ").title()
        end = None
        tm = re.search(r"\b(\d{1,3}):(\d{2}):(\d{2})\b", text)
        dm = re.search(r"\b(\d+)\s+days?\b", text)
        if tm:
            end = now + _dt.timedelta(hours=int(tm.group(1)), minutes=int(tm.group(2)), seconds=int(tm.group(3)))
        elif dm:
            end = now + _dt.timedelta(days=int(dm.group(1)))
        loc_m = re.search(r"([A-Z][\w .'-]+(?:,\s*[A-Z][\w .'-]+)*,\s*(?:United Kingdom|Netherlands|Belgium|Germany|"
                          r"Luxembourg|France|Austria|Switzerland|Italy|Spain))\b", text)
        loc = loc_m.group(1) if loc_m else ""
        img = re.search(r'<img[^>]+src="(https://images\.collectingcars\.com[^"]+)"', inner)
        out.append(make_listing(KEY, slug_, f"{BASE}/for-sale/{slug_}", title, bid or None,
                                version=_auction_version(end), year=year_of(title), image=img.group(1) if img else None,
                                country=_country_from_location(loc) if loc else "",
                                city=loc.rsplit(",", 1)[0].strip() if loc else "", currency=cur,
                                auction=True, sale_state="live", price_type="bid",
                                sale_at=end.timestamp() if end else None))
    return out


def parse_page(html):
    """Returns (listings, nb_pages). Only live car auctions."""
    if re.search(r"cf-chl|Just a moment\.\.\.|Attention Required", html[:6000], re.I):
        raise FetchError("Collecting Cars is behind a Cloudflare check right now. Try again later.")
    hits, nb = [], None
    for doc in embedded_json(html):
        found = []
        _walk(doc, found)
        if "__instantsearch__" in doc:  # authoritative for the query: ignore every other blob, even if empty
            nb = _find_nbpages(doc)
            hits = found
            break
        hits.extend(found)
        nb = nb if nb is not None else _find_nbpages(doc)
    if hits:
        return [parse_hit(h) for h in hits if _keep_hit(h)], nb
    if "/for-sale/" not in html and "planned maintenance" in html.lower():
        raise FetchError("Collecting Cars is down for maintenance.")
    return parse_cards(html), nb


def build_url(car, page=1):
    q = [("query", " ".join(x for x in (car.get("make"), car.get("model")) if x)),
         ("refinementList[listingStage][0]", "live")]
    if page > 1:
        q.append(("page", str(page)))
    return f"{BASE}/buy?" + urllib.parse.urlencode(q)


def search(car, countries, max_pages=1):
    wanted = {c.upper() for c in countries}
    out, seen = [], set()
    complete = False
    for page in range(1, max_pages + 1):
        if page > 1:
            polite_sleep()
        html = http_get(build_url(car, page), source=NAME)
        items, nb = parse_page(html)
        for it in items:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            if it["country"] and it["country"] not in wanted:
                continue
            if not it["country"]:  # location unknown: cannot honour the country switch
                continue
            if not matches_text(car, it["title"]):
                continue
            out.append(it)
        if not items or (nb is not None and page >= nb) or (nb is None and len(items) < 48):
            complete = True
            break
    return SearchResult(out, None, complete)
