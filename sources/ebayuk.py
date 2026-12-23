"""Lotus Elise adverts and auctions on eBay UK, read through eBay's official Browse API (a free API key is needed).

eBay's terms do not allow reading its web pages automatically, so this module never touches them.
Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET (a free developer keyset at developer.ebay.com).
"""
import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .base import HEADERS, polite_sleep
from ._site import year_of
from ._site import BlockedError, FetchError, LayoutError, SearchResult, digits, fetch, make_listing, matches_text, result, when

KEY = "ebayuk"
NAME = "eBay UK"
COUNTRIES = ["GB"]
KIND = "marketplace"
NOTES = "Needs a free eBay API key (EBAY_CLIENT_ID / EBAY_CLIENT_SECRET); no mileage, colour or seller details."
BASE = "https://www.ebay.co.uk"
LINK = BASE + "/sch/9801/i.html?_nkw=lotus+elise"
DETAILS = False
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
API = "https://api.ebay.com/buy/browse/v1/item_summary/search"
CARS = "9801"  # eBay UK Cars category
PAGE = 200
MAX_REQUESTS = 12
_cache = {"token": None, "until": 0}
# The search is limited to eBay's Cars category, so only clear misplacements are dropped.
_NOT_A_CAR = re.compile(r"\b(breaking|brochures?|posters?|diecast|scale|1[:/]\d{2}|stickers?|wanted)\b", re.I)
_PART = re.compile(r"\b(parts?|wheels?|alloys?|badges?|bumpers?|bonnets?|clamshells?|chassis|manuals?|catalogues?)\b", re.I)


def token():
    """An application token from the client-credentials grant. The credentials are never logged or put in messages."""
    if _cache["token"] and time.time() < _cache["until"]:
        return _cache["token"]
    ident, secret = os.environ.get("EBAY_CLIENT_ID"), os.environ.get("EBAY_CLIENT_SECRET")
    if not ident or not secret:
        raise FetchError("eBay needs a free API key")
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"})
    headers = {"User-Agent": HEADERS["User-Agent"], "Content-Type": "application/x-www-form-urlencoded",
               "Authorization": "Basic " + base64.b64encode(f"{ident}:{secret}".encode()).decode()}
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, body.encode(), headers), timeout=25) as response:
            data = json.loads(response.read(1_000_000))
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403, 429):
            raise BlockedError(f"Blocked by {NAME} (HTTP {error.code}; check the API key)") from None
        raise FetchError(f"{NAME} returned HTTP {error.code}") from None
    except (OSError, ValueError) as error:
        raise FetchError(f"Could not reach {NAME} ({type(error).__name__})") from None
    if not isinstance(data, dict) or not data.get("access_token"):
        raise LayoutError(f"{NAME}: no access token in the reply")
    _cache.update(token=data["access_token"], until=time.time() + int(data.get("expires_in") or 7200) - 300)
    return _cache["token"]


def parse(car, row):
    if not isinstance(row, dict):
        return None
    title = row.get("title") or ""
    ident = str(row.get("itemId") or "").split("|")
    if len(ident) < 2 or not row.get("itemWebUrl") or not matches_text(car, title) or _NOT_A_CAR.search(title):
        return None
    if _PART.search(title) and not year_of(title):  # "2004 Lotus Elise, new alloys" is a car
        return None
    options = row.get("buyingOptions") or []
    auction = "AUCTION" in options
    money = (row.get("currentBidPrice") or row.get("price")) if auction else row.get("price")
    money = money if isinstance(money, dict) else {}
    kind = dict(auction=True, sale_state="live", price_type="bid", sale_at=when(row.get("itemEndDate"))) if auction else {}
    return make_listing(
        KEY, ident[1], row["itemWebUrl"].split("?")[0], title, digits(float(money["value"])) if money.get("value") else None,
        year=year_of(title), image=(row.get("image") or {}).get("imageUrl"), currency=money.get("currency") or "GBP",
        country=(row.get("itemLocation") or {}).get("country") or "GB", city=(row.get("itemLocation") or {}).get("city") or "",
        listed_at=when(row.get("itemCreationDate")), description=row.get("shortDescription"), **kind)


def search(car, countries, max_pages):
    if "GB" not in countries or not car.get("make"):
        return SearchResult()
    key = token()  # raises before any request when there is no API key
    query = urllib.parse.urlencode({"category_ids": CARS, "q": f"{car['make']} {car.get('model') or ''}".strip(),
                                    "limit": PAGE, "filter": "buyingOptions:{FIXED_PRICE|AUCTION|CLASSIFIED_AD}"})
    headers = {"Authorization": f"Bearer {key}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_GB", "Accept": "application/json"}
    rows, seen, total, complete = [], 0, None, False
    for number in range(min(max_pages, MAX_REQUESTS)):
        if number:
            polite_sleep()
        try:
            data = json.loads(fetch(f"{API}?{query}&offset={number * PAGE}", NAME, headers=headers))
        except ValueError as error:
            raise LayoutError(f"{NAME}: the reply could not be read") from error
        if not isinstance(data, dict) or ("itemSummaries" not in data and "total" not in data):
            raise LayoutError(f"{NAME}: the reply has no result list")
        items = data.get("itemSummaries") or []
        total, seen = data.get("total", total), seen + len(items)
        rows += [r for r in (parse(car, i) for i in items) if r]
        if not items or seen >= (total or 0):
            complete = True
            break
    return result(NAME, rows, recognised=seen or total == 0, complete=complete, total=total)
