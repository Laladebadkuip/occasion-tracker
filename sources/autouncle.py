"""Reads car listings from AutoUncle, a price-comparison aggregator with one site per country.

Why it matters for Lotus hunting: AutoUncle collects ads from many smaller portals and dealer
sites. In the UK it carries dealer stock from Cazoo/Motors and independent specialists; in France
it carries ads from sites that block scrapers outright (La Centrale, leboncoin, L'argus).

Each unfiltered make/model page (/{locale}/{used-cars-path}/{Make}/{Model}?page=N) embeds a
schema.org JSON-LD block whose ItemList holds a Product+Vehicle record per listing (price,
currency, mileage, year, fuel, gearbox, power, one image). Filtered pages deliberately drop that
JSON-LD, so we always read the unfiltered pages and let the app filter afterwards.
Listings link to AutoUncle's own detail page, which links on to the original ad.
"""
import json
import re
import urllib.parse

from bs4 import BeautifulSoup

from classify import exige_names, series_tags
from exterior import paint_field, TITLE, color_from_text
from vehicle_specs import advertised

from .base import BlockedError, LayoutError  # noqa: F401
from .base import (FetchError, SearchResult, http_get, polite_sleep, digits, make_listing, matches_text)

KEY = "autouncle"
NAME = "AutoUncle"
KIND = "aggregator"
NOTES = ("Price-comparison aggregator (one site per country). Best for GB dealer stock and French ads "
         "(La Centrale/leboncoin). Overlaps with AutoScout24/Marktplaats in NL/DE. Links go via AutoUncle. "
         "25 per page; filters are applied by the tracker, not the site. UK mileage converted from miles.")

# country -> (host, locale, localized "used cars" path segment); all seen on the live sites
DOMAINS = {
    "GB": ("www.autouncle.co.uk", "en-gb", "used-cars"),
    "FR": ("www.autouncle.fr", "fr", "voitures-occasion"),
    "NL": ("www.autouncle.nl", "nl-nl", "gebruikte-auto"),
    "DE": ("www.autouncle.de", "de", "gebrauchtwagen"),
    "CH": ("www.autouncle.ch", "de-ch", "gebrauchtwagen"),
}
COUNTRIES = list(DOMAINS)
PAGE_SIZE = 25


def _seg(name):
    name = (name or "").strip()
    if name and name == name.lower():
        name = " ".join(w[:1].upper() + w[1:] for w in name.split(" "))
    return urllib.parse.quote(name, safe="-")


def build_search_url(car, country, page=1):
    host, locale, path = DOMAINS[country]
    url = f"https://{host}/{locale}/{path}/{_seg(car['make'])}"
    if car.get("model"):
        url += "/" + _seg(car["model"])
    if page > 1:
        url += f"?page={page}"
    return url


_LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def _find_item_list(html):
    found_ld = False
    for m in _LD_RE.finditer(html):
        found_ld = True
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
        for n in nodes if isinstance(nodes, list) else []:
            if isinstance(n, dict) and n.get("@type") == "ItemList":
                return n, True
    return None, found_ld


def _mileage_km(odo):
    if not isinstance(odo, dict):
        return None
    v = digits(odo.get("value"))
    if v is None:
        return None
    unit = str(odo.get("unitCode") or odo.get("unitText") or "").upper()
    if unit in ("SMI", "MI", "MILES", "MILE"):
        v = round(v * 1.609344)
    return v


def _power(engine):
    if not isinstance(engine, dict):
        return ""
    p = engine.get("enginePower")
    if not isinstance(p, dict) or p.get("value") is None:
        return ""
    kw = p.get("additionalProperty") or {}
    s = f"{p.get('value')} {p.get('unitText') or ''}".strip()
    if isinstance(kw, dict) and kw.get("value") is not None:
        s += f" ({kw.get('value')} kW)"
    return s


def parse_vehicle(item, country):
    if not isinstance(item, dict):
        return None
    offers = item.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    url = (offers.get("url") or item.get("@id") or "").split("#")[0]
    m = re.search(r"/d/(\d+)", url)
    if not url or not m:
        return None
    brand = item.get("brand") or {}
    brand = brand.get("name", "") if isinstance(brand, dict) else str(brand)
    model = item.get("model") or ""
    title = " ".join(x for x in [brand, model] if x) or item.get("name") or ""
    name = item.get("name") or ""
    version = name.split(model, 1)[1].strip() if model and model in name else ""
    image = item.get("image")
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get("url") or image.get("contentUrl")
    place = (offers.get("availableAtOrFrom") or {}).get("address") or {}
    if not isinstance(place, dict):
        place = {}
    seller = offers.get("seller") or {}
    seller = seller.get("name", "") if isinstance(seller, dict) else ""
    return make_listing(
        KEY, f"{country.lower()}-{m.group(1)}", url, title, digits(offers.get("price")), version=version,
        mileage=_mileage_km(item.get("mileageFromOdometer")), year=digits(item.get("vehicleModelDate")),
        fuel=item.get("fuelType") or "", gear=item.get("vehicleTransmission") or "",
        color=paint_field(item), description=item.get("description"),
        power=_power(item.get("vehicleEngine")), image=image if isinstance(image, str) else None,
        country=_country(place.get("addressCountry")) or country, city=place.get("addressLocality") or "",
        seller=seller, currency=(offers.get("priceCurrency") or "EUR").upper())


def _country(value):
    if isinstance(value, dict):
        value = value.get("name") or value.get("identifier") or ""
    return value if isinstance(value, str) and len(value) == 2 else ""


def parse_page(html, country):
    item_list, found_ld = _find_item_list(html)
    if item_list is None:
        if found_ld:  # a real AutoUncle page without results (unknown model or nothing in stock)
            return [], 0
        raise LayoutError("AutoUncle changed its page layout (no listing data found). The tracker needs an update.")
    items = []
    # The JSON-LD name often contains only the power. The adjacent seller
    # headline identifies the variant even when the detail page is unavailable.
    headlines = {}
    mobile_ids = set()
    if "listing-item--details" in html:
        soup = BeautifulSoup(html, "html.parser")
        for link in soup.select('h3 > a[data-testid="listing-item--details"][href]'):
            # Match the outbound provider to the same vehicle, never to surrounding cards.
            article = link.find_parent("article")
            if country == "DE" and article:
                for offer in article.select('a[href*="/mobile/"][title]'):
                    match = re.fullmatch(r"/de/das_wiedersehen/mobile/(\d+)/\d+", offer["href"])
                    if (match and " bei mobile.de " in offer["title"].lower()
                            and re.search(r"/d/" + match[1] + r"(?:-|$)", link["href"])):
                        mobile_ids.add("autouncle:de-" + match[1])
            subtitle = link.parent.find_next_sibling()
            if subtitle and subtitle.name == "p":
                headlines[urllib.parse.urlsplit(link["href"]).path] = subtitle.get_text(" ", strip=True)
    for el in item_list.get("itemListElement") or []:
        it = parse_vehicle((el or {}).get("item") if isinstance(el, dict) else None, country)
        if it:
            headline = headlines.get(urllib.parse.urlsplit(it["url"]).path)
            if headline:
                if "color" not in it and (paint := color_from_text({"title": headline})):
                    it.update(color=paint, color_rank=TITLE)
                for field, value in advertised(headline, it["title"]).items():
                    it.setdefault(field, value)
            if headline and (it["title"].lower() == "lotus elise" and series_tags(headline)
                             or it["title"].lower() == "lotus exige" and exige_names(headline)):
                it["version"] = headline
            if it["id"] in mobile_ids:
                it["publisher"] = "mobilede"
            items.append(it)
    return items, digits(item_list.get("numberOfItems"))


def search(car, countries, max_pages=4):
    out, seen = [], set()
    total, complete = 0, True
    errors = []
    blocked_any = False
    last_err = None
    first = True
    for country in [c for c in countries if c in DOMAINS]:
        got, country_total, done = 0, None, False
        for page in range(1, max_pages + 1):
            if not first:
                polite_sleep()
            first = False
            try:
                items, t = parse_page(http_get(build_search_url(car, country, page), source=NAME), country)
            except BlockedError:
                # Stop this domain. Other countries have their own independent inventory.
                blocked_any = True
                errors.append(country)
                break
            except FetchError as e:
                if "HTTP 404" in str(e) and page == 1:  # model unknown on this country site
                    items, t = [], 0
                else:
                    errors.append(country)
                    last_err = e
                    break
            country_total = t if t is not None else country_total
            new = 0
            for it in items:
                if it["id"] not in seen and matches_text(car, it["title"], it["version"]):
                    seen.add(it["id"])
                    out.append(it)
                    new += 1
                got += 1
            if not items or new == 0 or (country_total is not None and got >= country_total) or len(items) < PAGE_SIZE:
                done = True
                break
        total += country_total or 0
        complete = complete and done
    if errors and not out:
        if blocked_any:
            raise BlockedError(f"Blocked by {NAME} (HTTP 403)")
        raise FetchError(f"{NAME} failed in {', '.join(errors)}: {last_err}")
    return SearchResult(out, total if complete else (total or None), complete and not errors, unavailable_countries=tuple(errors))
