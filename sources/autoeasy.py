"""Lotus listings from AutoEasy, a French car agency selling its clients' used cars."""
import re

from .base import polite_sleep, slug
from ._site import (FetchError, SearchResult, digits, fetch, make_listing, matches_text, money, result, soup, text,
                    year_of)

KEY = "autoeasy"
NAME = "AutoEasy"
COUNTRIES = ["FR"]
KIND = "dealer"
NOTES = "A small French agency stock; the cards give no colour, power or advert date."
BASE = "https://www.autoeasy.fr"
LINK = BASE + "/acheter-voiture-lotus"
MAX_REQUESTS = 6
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
_GONE = re.compile(r"\b(?:vendue?|réservée?|reservee?)\b", re.I)


def parse(car, card):
    link = card.select_one("a.product-name")
    ident = re.search(r"/(\d+)-[^/]*\.html$", link.get("href", "").split("?")[0]) if link else None
    if not ident:
        return None
    title = link.get("title") or text(link)
    version = text(card, ".product-caract")
    flags = " ".join(text(f) for f in card.select(".sale-box, .new-box, .availability, .product-flags, .ribbon"))
    stock = card.select_one('[itemprop="availability"]')
    if not matches_text(car, title) or _GONE.search(f"{title} {flags}"):
        return None
    if stock is not None and not stock.get("content", "").endswith("InStock"):
        return None
    specs = {}
    for box in card.select(".vehicule-options .text-center"):
        parts = list(box.stripped_strings)
        if len(parts) == 2:
            specs[parts[0]] = parts[1]
    label = text(card, ".product-price")
    price, currency = money(label) if "€" in label else (None, "EUR")
    city = re.match(r"(.+?)\s*-\s*\d{5}$", text(card, "div.city"))
    picture = card.select_one('img[itemprop="image"]')
    image = picture.get("src", "").replace("-cart_default/", "-large_default/") if picture else ""
    about = card.select_one('meta[itemprop="description"]')
    return make_listing(
        KEY, ident[1], link["href"].split("?")[0], title, price, currency=currency, version=version,
        year=year_of(specs.get("Année")), mileage=digits(specs.get("Kilométrage")),
        fuel=specs.get("Carburant", "").capitalize(), gear=specs.get("Boite de vitesse", ""),
        image=image if image.startswith("https") else None, country="FR", city=city[1] if city else "",
        description=about.get("content") if about else None)


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "FR" not in countries or not make:
        return SearchResult()
    path = f"/acheter-voiture-{make}/{slug(car['model'])}" if car.get("model") else f"/acheter-voiture-{make}"
    rows, seen, total, complete, empty = [], set(), None, False, False
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep()
        try:
            page = fetch(BASE + path + (f"?p={number}" if number > 1 else ""), NAME,
                         headers={"User-Agent": USER_AGENT})
        except FetchError as error:
            if number == 1 and "HTTP 404" in str(error):
                return SearchResult()  # the site has no page for this make/model
            raise
        doc = soup(page)
        stated = re.search(r"sur\s+(\d+)", text(doc, ".product-count"))
        total = int(stated[1]) if stated else total
        cards = doc.select("ul.product_list > li")
        empty = not cards and (total == 0 or any("Aucun véhicule" in text(a) for a in doc.select(".alert")))
        new = [c for c in cards if (a := c.select_one("a.product-name[href]")) and a["href"] not in seen]
        seen.update(c.select_one("a.product-name")["href"] for c in new)
        rows += [r for r in (parse(car, c) for c in new) if r]
        complete = empty or (total is not None and len(seen) >= total)
        if complete or not new:
            break
    return result(NAME, rows, recognised=len(seen) or empty, complete=complete, total=total)
