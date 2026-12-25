"""Lotus listings from Simplicicar, a French chain of used-car agencies."""
import json
import re

from ._site import (SearchResult, digits, fetch, is_lotus, make_listing, matches_text, result, soup, text, year_of)

KEY = "simplicicar"
NAME = "Simplicicar"
COUNTRIES = ["FR"]
KIND = "dealer"
NOTES = "Lotus only, from the one brand page; robots.txt forbids further result pages."
BASE = "https://www.simplicicar.com"
LINK = BASE + "/brand/111-lotus"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
_GONE = re.compile(r"\b(?:vendue?|r[ée]serv[ée]e?|sold)\b", re.I)
_GEAR = {"MECANIQUE": "Manuelle", "AUTOMATIQUE": "Automatique"}


def facts(card):
    """The JSON each card carries about its car."""
    try:
        data = json.loads(text(card, ".ce-product-description-short"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def parse(car, card):
    link = card.select_one(".ce-product-name a[href]")
    title = text(link)
    gone = _GONE.search(f"{title} {text(card, '.ce-product-badges')}")
    if not link or gone or not matches_text(car, title):
        return None
    info = facts(card)
    image = card.select_one(".ce-product-image img")
    agency = re.sub(r"\s*\(.*\)$", "", info.get("agence") or "")
    gear = info.get("transmission") or ""
    return make_listing(
        KEY, card["data-id-product"], link["href"].split("?")[0], title,
        digits(re.sub(r"^Prix\s*:", "", text(card, ".ce-product-price, .elementor-widget-product-price"))) or None,
        year=year_of(info.get("year")), mileage=digits(info.get("kilometrage")), fuel=info.get("energy") or "",
        gear=_GEAR.get(gear, gear.capitalize()), power=info.get("power_din_formatted") or "",
        color=(info.get("color") or "").capitalize() or None,
        image=image["src"] if image and image.get("src", "").startswith("https") else None, country="FR",
        city=info.get("agency_city") or "", seller=f"Simplicicar {agency}" if agency else "")


def search(car, countries, max_pages):
    if "FR" not in countries or not is_lotus(car):
        return SearchResult()
    doc = soup(fetch(LINK, NAME, headers={"User-Agent": USER_AGENT}))
    cards = doc.select("article[data-id-product]")
    count = re.search(r"Il y a (\d+) (?:v[ée]hicule|produit)", text(doc, ".total-products"), re.I)
    total = int(count[1]) if count else None
    rows = [r for r in (parse(car, c) for c in cards) if r]
    return result(NAME, rows, recognised=sum(1 for c in cards if facts(c)) or total == 0,
                  complete=total is not None and len(cards) >= total)
