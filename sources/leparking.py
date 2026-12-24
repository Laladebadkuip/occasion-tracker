"""Leparking, a French aggregator of used-car adverts from many sites.

The owner reports that Leparking gave permission on 24 December 2026 to search it for this tracker. Only its search
pages are read, never the paths its robots.txt disallows (/tools/, /extlink/, /tag/), and a bot check is not
worked around.
"""
import html
import json
import re
import time

from ._site import (LayoutError, RESULT_DAYS, SearchResult, digits, fetch, make_listing, matches_text, soup, text,
                    when, year_of)
from .base import polite_sleep, slug

KEY = "leparking"
NAME = "Leparking"
# Every code in sources.COUNTRY_NAMES, written out because importing it here would be a cycle.
COUNTRIES = ["NL", "BE", "DE", "LU", "FR", "AT", "CH", "IT", "ES", "GB", "IE", "DK", "SE", "PL", "PT", "HU", "RO",
             "BG", "SK", "SI", "EE", "LT"]
KIND = "aggregator"
NOTES = "Prices outside the euro area are converted to euros by Leparking; searched twice a day."
BASE = "https://www.leparking.fr"
LINK = BASE + "/voiture-occasion/lotus-elise.html"
DETAILS = False
EVERY = 11.5 * 3600  # twice a day, like eBay
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
PAUSE = 3  # seconds between two result pages
# The site's country filter is in French.
FRENCH = {"PAYS-BAS": "NL", "BELGIQUE": "BE", "ALLEMAGNE": "DE", "LUXEMBOURG": "LU", "FRANCE": "FR", "AUTRICHE": "AT",
          "SUISSE": "CH", "ITALIE": "IT", "ESPAGNE": "ES", "ROYAUME-UNI": "GB", "IRLANDE": "IE", "DANEMARK": "DK",
          "SUÈDE": "SE", "POLOGNE": "PL", "PORTUGAL": "PT", "HONGRIE": "HU", "ROUMANIE": "RO", "BULGARIE": "BG",
          "SLOVAQUIE": "SK", "SLOVÉNIE": "SI", "ESTONIE": "EE", "LITUANIE": "LT"}
_ENGINE = re.compile(r"\d\.\d|^4X[24]$", re.I)  # the site's engine label is often wrong


def _fetch(url, form=None):
    return fetch(url, NAME, headers={"User-Agent": USER_AGENT}, form=form)


def _context(page):
    """The search state every result page carries."""
    m = re.search(r"var context\s*=\s*", page)
    try:
        context = json.JSONDecoder().raw_decode(page, m.end())[0]
        context["cur_page"], context["nb_results"] = int(context["cur_page"]), int(context["nb_results"])
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise LayoutError(f"{NAME}: the search data was not found") from error
    return context


def country_filter(page):
    """[(the site's id, country code or None)] for each country in the page's filter."""
    found = re.findall(r"set_criteria\('id_pays',\s*(\d+),\s*'(.*?)'\s*[,)]", html.unescape(page))
    return list(dict.fromkeys((ident, FRENCH.get(name.upper())) for ident, name in found))


def _adverts(page):
    """The JSON-LD vehicles of a page, by the file name of their Leparking address."""
    out = {}
    for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(raw, strict=False)  # the site leaves raw newlines inside strings
            if data["@type"] == "Vehicle":
                out[data["offers"]["url"].rsplit("/", 1)[-1]] = data
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return out


def _words(value):
    return set(re.findall(r"\w+", value.lower()))


def _known(value):
    value = " ".join(str(value or "").split())
    return "" if value.upper() in ("NC", "INCONNU") else value


def parse(card, data):
    """Listing fields of one card and its JSON-LD data."""
    link = card.select_one(".masquer-signaler a[data-url]")
    heading = card.select(".block-title-list h2 .title-block")
    parts = [text(part) for part in heading[:2]]
    if len(heading) > 2:
        parts += [word for part in heading[2].select(".nowrap") if not _ENGINE.search(word := text(part))]
    title = " ".join(parts).strip()
    # Page 1 shows the seller's text on the card, later pages only in the JSON-LD. Read that first, so it is stable.
    words = re.split(r"\s+Année\s", str(data.get("description") or ""))[0]
    words = " ".join(words.split()) or text(card, ".desc")
    offer = data.get("offers") or {}
    address = (offer.get("availableAtOrFrom") or {}).get("address") or {}
    flag = card.select_one(".location .sprite")
    image = card.select_one(".figure picture img")
    image = image.get("src", "") if image else ""
    origin = card.select_one("a.external[name]")
    mileage = data.get("mileageFromOdometer") or {}
    return dict(
        url=BASE + link["data-url"], title=title, version=words[:200] if _words(words) - _words(title) else "",
        price=digits(offer.get("price")) or None, currency="EUR", mileage=digits(mileage.get("value")),
        year=year_of(data.get("productionDate")), fuel=_known(data.get("fuelType")).capitalize(),
        gear=_known(data.get("vehicleTransmission")).capitalize(), color=_known(data.get("color")) or None,
        image=image if image.startswith("https://img.leparking.fr/") else None,
        country=flag["class"][1].upper() if flag and len(flag["class"]) > 1 else "",
        city=_known(address.get("addressRegion")).title(), seller=f"via {origin['name']}" if origin else "",
        listed_at=when(text(card, ".btn-publication")))


def read_page(page):
    """(context, {id: listing fields}, number of cards that could not be read)."""
    context, adverts = _context(page), _adverts(page)
    rows, unread = {}, 0
    for card in soup(page).select("li.li-result"):
        link = card.select_one(".masquer-signaler a[data-url]")
        if not link:  # an advertisement or auction teaser
            continue
        ident, path = link.get("data-id"), link.get("data-url", "")
        data = adverts.get(path.rsplit("/", 1)[-1])
        if ident and data and path.startswith("/voiture-occasion-detail/"):
            rows[ident] = parse(card, data)
        else:
            unread += 1
    if context["nb_results"] and context["cur_page"] == 1 and not rows:
        raise LayoutError(f"{NAME}: no listings recognised on the page")
    if unread and not rows:
        raise LayoutError(f"{NAME}: no card on the page could be read")
    return context, rows, unread


def _keep(car, countries, row):
    return (row["country"] in countries and row["price"] and matches_text(car, row["title"])
            and not (row["listed_at"] and time.time() - row["listed_at"] > RESULT_DAYS * 86400))


def one_per_car(rows):
    """The same car comes from several sites: keep the newest advert, on a tie the smallest id."""
    kept = {}
    for ident, row in sorted(rows.items(), key=lambda r: (-(r[1]["listed_at"] or 0), len(r[0]), r[0])):
        known = row["year"] and row["mileage"] and row["mileage"] >= 100
        kept.setdefault((row["country"], row["year"], row["mileage"], row["price"]) if known else ident, (ident, row))
    return list(kept.values())


def search(car, countries, max_pages):
    wanted = [c for c in COUNTRIES if c in countries]
    if not wanted or not car.get("make"):
        return SearchResult()
    url = f"{BASE}/voiture-occasion/{slug(car['make'] + ' ' + (car.get('model') or ''))}.html"
    page = _fetch(url)
    context = _context(page)
    if context["cur_page"] != 1:
        raise LayoutError(f"{NAME}: the first result page was not returned")
    offered = country_filter(page)
    ids = [ident for ident, code in offered if code in wanted]
    if offered and not ids:
        return SearchResult([], 0, True)
    critere = None
    if len(ids) < len(offered):  # leave the other countries to the site, and start again
        critere = {"id_pays": ids}

    def post(number):
        state = dict(context, cur_page=number, nb_results=str(context["nb_results"]))
        if critere:
            state["critere"] = critere
        polite_sleep(PAUSE)
        return _fetch(url, {"reload": "1", "ajax": json.dumps(state), "tab": '["t0"]'})

    if critere:
        page = post(1)
    rows, seen, complete, unread = {}, set(), False, 0
    # A page holds about 25 adverts. The filtered Elise needs about 26 pages, more than the 20 of a full scan.
    for number in range(1, 2 * max(1, max_pages) + 1):
        if number > 1:
            page = post(number)
        context, found, missed = read_page(page)
        if context["cur_page"] != number:  # not the page asked for: stop, so live adverts are not retired
            break
        unread += missed
        new = found.keys() - seen
        seen |= new
        rows.update((ident, found[ident]) for ident in new if _keep(car, wanted, found[ident]))
        if len(seen) >= context["nb_results"]:
            complete = True
            break
        if not new:
            break
    listings = [make_listing(KEY, ident, **row) for ident, row in one_per_car(rows)]
    return SearchResult(listings, context["nb_results"], complete and not unread)
