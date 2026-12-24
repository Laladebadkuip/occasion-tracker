"""Lotus Elise adverts and auctions on eBay's European sites, read through eBay's official Browse API.

One free API key covers every country. A country without an eBay site of its own is searched on a neighbour's.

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
from ._cardscan import MILES_TO_KM
from ._site import BlockedError, FetchError, LayoutError, SearchResult, digits, fetch, make_listing, matches_text, when

KEY = "ebay"
NAME = "eBay"
# Countries without an eBay site of their own: the neighbouring site that is asked for cars located there.
SITES = {"LU": "FR", "PT": "ES", **dict.fromkeys(("DK", "SE", "HU", "RO", "BG", "SK", "SI", "EE", "LT"), "DE")}
COUNTRIES = ["GB", "DE", "FR", "IT", "ES", "NL", "BE", "AT", "CH", "IE", "PL", *SITES]
KIND = "marketplace"
NOTES = "Needs a free eBay API key (EBAY_CLIENT_ID / EBAY_CLIENT_SECRET); searched twice a day; no seller details."
BASE = "https://www.ebay.co.uk"
LINK = BASE + "/sch/9801/i.html?_nkw=lotus+elise"
DETAILS = False
EVERY = 11.5 * 3600  # twice a day; not 12 h, so an hourly scan starting a few minutes early does not wait until 13 h
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
API = "https://api.ebay.com/buy/browse/v1/item_summary/search"
ITEM = "https://api.ebay.com/buy/browse/v1/item/"
CARS = "9801"  # Cars category on eBay's European sites
PAGE = 200
MAX_REQUESTS = 12  # result pages per country
# Mileage is only in an advert's details, one call each. A car is searched twice a day (EVERY), but failed searches are
# retried hourly and each car adds its own calls to the default limit of 5,000 a day. So one search reads at most this
# many over all countries.
MAX_DETAILS = 80
LANGUAGES = {"GB": "en-GB", "DE": "de-DE", "FR": "fr-FR", "IT": "it-IT", "ES": "es-ES", "NL": "nl-NL", "BE": "nl-BE",
             "AT": "de-AT", "CH": "de-CH", "IE": "en-IE", "PL": "pl-PL"}
CURRENCIES = {"GB": "GBP", "CH": "CHF", "PL": "PLN"}  # the others use the euro
_cache = {"token": None, "until": 0}
# The search is limited to eBay's Cars category, so only clear misplacements are dropped.
_NOT_A_CAR = re.compile(
    r"\b(breaking|brochures?|posters?|diecast|scale|1[:/]\d{2}|stickers?|wanted"
    r"|prospekte?|broschüre|modellautos?|miniatur[ea]?|affiche|maquette|modellino|depliant|maqueta|modelauto|schaalmodel"
    r"|kupię)\b"
    # "Wanted" in other languages, only at the start: "new owner wanted" is a car for sale.
    r"|^\W*(?:(?:ich )?suche(?!\s+(?:ein(?:en)?\s+)?neu)|gesucht|(?:je )?recherche|cerco|(?:se )?busco|se busca|gezocht"
    r"|poszukuję)\b", re.I)
_PART = re.compile(
    r"\b(parts?|wheels?|alloys?|badges?|bumpers?|bonnets?|clamshells?|chassis|manuals?|catalogues?"
    r"|ersatzteile?|teile|felgen?|stoßstange|motorhaube|scheinwerfer|rückleuchten?|auspuff|handbuch|katalog"
    r"|pièces?|jantes?|pare-chocs|capot|phares?|échappement"
    r"|ricambi|ricambio|cerchi|paraurti|cofano|fanale|fari|scarico|catalogo"
    r"|piezas?|recambios?|llantas?|parachoques|capó|faros?|catálogo"
    r"|onderdelen|velgen|motorkap|uitlaat|koplampen|koplamp"
    r"|części|felgi|zderzak|maska|lampy|lampa)\b", re.I)

# Sellers add other models to a title to be found more often: "2019 Lotus Elise S3 220 Sport exige".
_LOTUS = re.compile(r"\b(elise|exige|evora|esprit|elan|europa|emira)\b", re.I)
_SISTER = re.compile(r"\b(?:vauxhall|opel)\b.*\b(?:vx ?220|speedster)\b", re.I)  # built by Lotus, sold as "Lotus Elise"

# Aspect names are localized. The English ones are confirmed by live replies, the others are assumed. Any other is ignored.
_ASPECTS = {field: set(names.split("|")) for field, names in {
    "mileage": "mileage|kilometerstand|kilométrage|kilometrage|chilometraggio|chilometri|kilometraje|kilómetros|kilometros"
               "|przebieg|tellerstand",
    "year": "year|model year|year of manufacture|baujahr|erstzulassung|année|année-modèle|anno|año|bouwjaar|rok|rok produkcji",
    "color": "colour|color|exterior colour|exterior color|farbe|außenfarbe|couleur|couleur extérieure|colore|colore esterno"
             "|color exterior|kleur|kolor",
    "fuel": "fuel|fuel type|kraftstoff|kraftstoffart|carburant|type de carburant|alimentazione|carburante|combustible"
            "|tipo de combustible|brandstof|brandstoftype|paliwo|rodzaj paliwa",
    "make": "manufacturer|make|marke|hersteller|marque|marca|merk|marka",
    "drive": "drive side|steering side|lenkung|volante|guida|stuur",
    "gear": "transmission|getriebe|getriebeart|boîte de vitesses|cambio|trasmissione|transmisión|transmisja|skrzynia biegów"
            "|transmissie|versnellingsbak",
}.items()}
_NUMBER = r"(\d{1,3}(?:[.,\s'’]\d{3})+|\d+)\s*(k(?!m))?\s*"
_UNIT = r"(km|kms|kilomet\w+|mi|mls|miles?|meilen|miglia)"
# In a title only a number with a unit counts, and not a speed or the distance since some repair.
_TITLE_KM = re.compile(r"(?<![\w.,/–-])" + _NUMBER + _UNIT + r"\b(?!\s*(?:/|since|ago|seit))", re.I)


def _km(number, thousands, miles):
    n = int(re.sub(r"\D", "", number)) * (1000 if thousands else 1)
    km = round(n * MILES_TO_KM) if miles else n
    return km if 0 < km <= 1_000_000 else None


def _is_miles(unit):
    return not unit.lower().startswith("k")


def title_mileage(title):
    found = {_km(m[1], m[2], _is_miles(m[3])) for m in _TITLE_KM.finditer(title)} - {None}
    return found.pop() if len(found) == 1 else None  # two different distances: unclear which is the odometer


def details(item, country):
    """The listing fields found in a getItem reply's localizedAspects."""
    out = {}
    for aspect in item.get("localizedAspects") or []:
        if not isinstance(aspect, dict):
            continue
        name, value = str(aspect.get("name") or "").strip().lower(), str(aspect.get("value") or "").strip()
        label = re.sub(r"\s*\(.*?\)|\s*:$", "", name)
        field = next((f for f, names in _ASPECTS.items() if label in names), None)
        if not field or not value or field in out:
            continue
        if field == "mileage":
            m = re.fullmatch(r"(?:(?:ca|circa|approx)\.?\s*)?" + _NUMBER + _UNIT + r"?\.?",
                             re.sub(r"\s*\(.*?\)", "", value), re.I)  # ranges and "less than" do not match
            if not m:
                continue
            if m[3]:
                miles = _is_miles(m[3])
            elif re.search(r"\bkm\b|kilom|kilóm|chilom", name):
                miles = False
            else:
                miles = country == "GB" or bool(re.search(r"\bmiles\b|meilen|\(mi\)", name))
            value = _km(m[1], m[2], miles)
        elif field == "year":
            m = re.fullmatch(r"(?:\d{1,2}[./]){0,2}((?:19|20)\d{2})", value)
            value = int(m[1]) if m else None
        elif field == "drive":
            m = re.match(r"(?:(rhd|right)|(lhd|left))\b", value, re.I)
            value = ("RHD" if m[1] else "LHD") if m else None
        if value:
            out[field] = value
    return out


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


def parse(car, row, country, extra=None):
    """One listing from a search result, with the fields read from its details (extra) when there are any."""
    if not isinstance(row, dict):
        return None
    title = row.get("title") or ""
    ident = str(row.get("itemId") or "").split("|")
    if len(ident) < 2 or not row.get("itemWebUrl") or not matches_text(car, title) or _NOT_A_CAR.search(title):
        return None
    if _PART.search(title) and not year_of(title):  # "2004 Lotus Elise, new alloys" is a car
        return None
    if car["make"].strip().lower() == "lotus":
        named = _LOTUS.search(title)
        if _SISTER.search(title) or (car.get("model") and named and named[1].lower() not in car["model"].lower()):
            return None  # the model named first is the car itself
    if extra and extra.get("make") and not matches_text({"make": car["make"]}, extra["make"]):
        return None
    options = row.get("buyingOptions") or []
    auction = "AUCTION" in options
    money = (row.get("currentBidPrice") or row.get("price")) if auction else row.get("price")
    money = money if isinstance(money, dict) else {}
    kind = dict(auction=True, sale_state="live", price_type="bid", sale_at=when(row.get("itemEndDate"))) if auction else {}
    extra = extra or {}
    location = row.get("itemLocation") or {}
    # The title's year wins: quick scans have only the title, and the two must not take turns.
    listing = make_listing(
        KEY, ident[1], row["itemWebUrl"].split("?")[0], title, digits(float(money["value"])) if money.get("value") else None,
        year=year_of(title) or extra.get("year"), mileage=extra.get("mileage"), fuel=extra.get("fuel"), gear=extra.get("gear"),
        color=extra.get("color"), image=(row.get("image") or {}).get("imageUrl"),
        currency=money.get("currency") or CURRENCIES.get(country, "EUR"), country=location.get("country") or country,
        city=location.get("city") or "", listed_at=when(row.get("itemCreationDate")), description=row.get("shortDescription"),
        **kind)
    if extra.get("drive"):
        listing["drive"] = extra["drive"]
    if listing["mileage"] is None:
        listing["mileage"] = title_mileage(title)
        listing["mileage_from_title"] = listing["mileage"] is not None  # never replaces a stored figure from details
    return listing


def _headers(key, country):
    site = SITES.get(country, country)  # the search and the details of its ads ask the same site
    return {"Authorization": f"Bearer {key}", "X-EBAY-C-MARKETPLACE-ID": f"EBAY_{site}", "Accept": "application/json",
            "Accept-Language": LANGUAGES[site]}


def _read(url, key, country):
    try:
        data = json.loads(fetch(url, NAME, headers=_headers(key, country)))
    except ValueError as error:
        raise LayoutError(f"{NAME}: the reply could not be read") from error
    if not isinstance(data, dict):
        raise LayoutError(f"{NAME}: the reply could not be read")
    return data


def _search_country(car, key, country, max_pages):
    """([(listing, search row)], total, complete) for the ads located in one country, from its eBay site (SITES)."""
    # The location filter keeps an ad that several eBay sites show from appearing twice.
    query = urllib.parse.urlencode({
        "category_ids": CARS, "q": f"{car['make']} {car.get('model') or ''}".strip(), "limit": PAGE,
        "fieldgroups": "EXTENDED",
        "filter": "buyingOptions:{FIXED_PRICE|AUCTION|CLASSIFIED_AD},itemLocationCountry:" + country})
    found, seen, total = [], 0, None
    for number in range(min(max_pages, MAX_REQUESTS)):
        if number:
            polite_sleep()
        data = _read(f"{API}?{query}&offset={number * PAGE}", key, country)
        if "itemSummaries" not in data and "total" not in data:
            raise LayoutError(f"{NAME}: the reply has no result list")
        items = data.get("itemSummaries") or []
        total, seen = data.get("total", total), seen + len(items)
        if not seen and total != 0:
            raise LayoutError(f"{NAME}: no listings recognised in the reply")
        found += [(listing, row) for row in items if (listing := parse(car, row, country))]
        if not items or seen >= (total or 0):
            return found, total, True
    return found, total, False


def _add_details(car, key, found):
    """Replace listings in found {id: (listing, row, country)} with detailed ones, as far as the call limit goes."""
    ids = [i for i, (listing, _, _) in found.items() if listing["price"] or listing.get("auction")]
    if len(ids) > MAX_DETAILS:  # take turns by the half day, the pace of searches, so every ad is read eventually
        start = int(time.time() // (12 * 3600)) * MAX_DETAILS % len(ids)
        ids = ids[start:] + ids[:start]
    for ident in ids[:MAX_DETAILS]:
        _, row, country = found[ident]
        try:
            item = _read(ITEM + urllib.parse.quote(row["itemId"], safe=""), key, country)
        except BlockedError:  # over the call limit or refused: more calls would not help
            break
        except FetchError:
            continue  # this ad stays without details
        listing = parse(car, row, country, details(item, country))
        if listing:
            found[ident] = (listing, row, country)
        else:  # the details name another make
            del found[ident]


def search(car, countries, max_pages):
    wanted = [c for c in COUNTRIES if c in countries]
    if not wanted or not car.get("make"):
        return SearchResult()
    key = token()  # raises before any request when there is no API key
    found, totals, errors, unavailable, complete = {}, [], [], [], True
    for country in wanted:
        try:
            rows, total, done = _search_country(car, key, country, max_pages)
        except FetchError as error:
            print(f"{country}: {error}")
            errors.append(error)
            unavailable.append(country)
            continue
        for listing, row in rows:
            found.setdefault(listing["id"], (listing, row, country))
        totals.append(total)
        complete = complete and done
    if len(unavailable) == len(wanted):
        raise errors[0]
    if max_pages > 1:  # quick scans stay cheap; the server keeps the details an earlier full scan stored
        _add_details(car, key, found)
    total = None if unavailable or None in totals else sum(totals)
    return SearchResult([listing for listing, _, _ in found.values()], total, complete and not unavailable, tuple(unavailable))
