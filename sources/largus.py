"""Lotus listings from L'argus Occasion, a French classifieds aggregator (dealers and private sellers)."""
import re
import unicodedata

from .base import polite_sleep, slug
from ._site import (FetchError, SearchResult, digits, fetch, ld_json, make_listing, matches_text, result, soup, text,
                    when)

KEY = "largus"
NAME = "L'argus"
COUNTRIES = ["FR"]
KIND = "aggregator"
NOTES = "French classifieds; the cards give no seller, colour or power."
BASE = "https://occasion.largus.fr"
LINK = BASE + "/auto/lotus/elise/"
MAX_REQUESTS = 12
_FUEL = {"ess.": "Essence", "dies.": "Diesel", "élec.": "Électrique", "hyb.": "Hybride"}
_GEAR = {"man.": "Manuelle", "auto.": "Automatique"}


def plain(value):
    """Lower case without accents, so 'Élise' matches 'Elise'."""
    return unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()


def parse(car, card, images):
    link = card.select_one('h3 a[href*="/auto/annonce-"]')
    ident = re.search(r"annonce-([0-9a-f-]{36})", link["href"]) if link else None
    title = text(link)
    if not ident or not matches_text(car, plain(title)):
        return None
    specs = [text(s) for s in card.select("div.flex-wrap > span")]
    year = next((int(s) for s in specs if re.fullmatch(r"(?:19|20)\d{2}", s)), None)
    km = next((digits(s) for s in specs if s.endswith("km")), None)
    others = [s for s in specs if not s.endswith("km") and not re.fullmatch(r"\d{4}", s)]
    price = digits(text(card, "p.font-bold")) if "€" in text(card, "p.font-bold") else None
    image = card.select_one("img")
    return make_listing(
        KEY, ident[1], BASE + link["href"].split("?")[0], title, price, year=year, mileage=km,
        fuel=next((_FUEL.get(s.lower(), s) for s in others if s.lower() in _FUEL), ""),
        gear=next((_GEAR.get(s.lower(), s) for s in others if s.lower() in _GEAR), ""),
        image=images.get(ident[1]) or (image["src"] if image and image.get("src", "").startswith("https") else None),
        country="FR", city=re.sub(r"\s*\(.*\)$", "", text(card, "p span.truncate")),
        listed_at=when(next((text(p) for p in card.select("p") if re.fullmatch(r"\d\d/\d\d/\d{4}", text(p))), "")))


def search(car, countries, max_pages):
    make = slug(car.get("make"))
    if "FR" not in countries or not make:
        return SearchResult()
    path = f"/auto/{make}/{slug(car['model'])}/" if car.get("model") else f"/auto/{make}/"
    rows, seen, total, complete = [], 0, None, False
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep()
        try:
            page = fetch(BASE + path + (f"?currentpage={number}" if number > 1 else ""), NAME)
        except FetchError as error:
            if number == 1 and "HTTP 404" in str(error):
                return SearchResult()  # the site has no page for this make/model
            raise
        listing = next((x for x in ld_json(page) if x.get("@type") == "ItemList"), {})
        total = listing.get("numberOfItems", total)
        images = {m[1]: x.get("image") for x in listing.get("itemListElement", [])
                  if (m := re.search(r"annonce-([0-9a-f-]{36})", x.get("url") or ""))}
        cards = [c for c in soup(page).select("article") if c.select_one('h3 a[href*="/auto/annonce-"]')]
        seen += len(cards)
        rows += [r for r in (parse(car, c, images) for c in cards) if r]
        if not cards and "Aucune annonce" in page:
            complete = True
            break
        if not cards or (total is not None and len({r["id"] for r in rows}) >= total):
            complete = bool(cards) and total is not None
            break
    return result(NAME, rows, recognised=seen or "Aucune annonce" in page, complete=complete, total=total)
