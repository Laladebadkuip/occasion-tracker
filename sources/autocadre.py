"""Lotus listings from Autocadre, a French classifieds site (dealers and private sellers)."""
import re

from .base import slug
from ._site import (FetchError, SearchResult, digits, fetch, make_listing, matches_text, money, result, soup, text,
                    year_of)

KEY = "autocadre"
NAME = "Autocadre"
COUNTRIES = ["FR", "BE"]
KIND = "marketplace"
NOTES = "One page per model: robots.txt forbids the query strings further pages would need."
BASE = "https://www.autocadre.com"
LINK = BASE + "/lotus-elise_0.html"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
_FUELS = ("essence", "diesel", "hybride", "électrique", "gpl", "bioéthanol")
_GEARS = ("manuelle", "automatique", "semi-automatique", "séquentielle")
_GONE = re.compile(r"\b(?:vendue?|réservée?|reservee?)\b(?! avec)", re.I)


def place(label):
    """'78 Buchelay' -> ('Buchelay', 'FR'); 'Loncin · Belgique' -> ('Loncin', 'BE')."""
    city, _, other = label.partition(" · ")
    if other:
        return city, "BE" if other == "Belgique" else ""
    m = re.match(r"(?:\d{2,3}|2[AB])\s+(.+)$", label)
    return (m[1], "FR") if m else ("", "")


def parse(car, card):
    link = card.select_one("a.lv-carte")
    ident = re.search(r"-(\d{6,})\.html$", link.get("href", "")) if link else None
    title = text(card, ".lv-t").replace("%2B", "+")
    badges = " ".join(text(b) for b in card.select(".lv-pas"))
    if not ident or not matches_text(car, title) or _GONE.search(f"{title} {badges}"):
        return None
    specs = [s.strip() for s in text(card, ".lv-f").split("·")]
    label = text(card, ".lv-p")
    price, currency = money(label) if "€" in label else (None, "EUR")
    city, country = place(text(card, ".lv-lieu"))
    picture, date = card.select_one("img.lv-img"), card.select_one("[data-hb-ts]")
    image = picture.get("src", "") if picture else ""
    stamp = date["data-hb-ts"] if date else ""
    href = link["href"].split("?")[0]
    return make_listing(
        KEY, ident[1], href if href.startswith("https://") else BASE + "/" + href.lstrip("/"), title, price,
        currency=currency, version=text(card, ".lv-v").replace("%2B", "+"),
        year=next((year_of(s) for s in specs if re.fullmatch(r"(?:19|20)\d{2}", s)), None),
        mileage=next((digits(s) for s in specs if s.endswith(" km")), None),
        fuel=next((s for s in specs if s.lower() in _FUELS), ""),
        gear=next((s for s in specs if s.lower() in _GEARS), ""),
        image=image if image.startswith("https://photos.") else None, country=country, city=city,
        listed_at=float(stamp) if stamp.isdigit() else None, description=text(card, ".lv-d") or None)


def search(car, countries, max_pages):
    make, model = slug(car.get("make")), slug(car.get("model"))
    if not set(COUNTRIES) & set(countries) or not make or not model:
        return SearchResult()
    try:
        page = fetch(f"{BASE}/{make}-{model}_0.html", NAME, headers={"User-Agent": USER_AGENT})
    except FetchError as error:
        if "HTTP 404" in str(error):
            return SearchResult()  # the site has no page for this model
        raise
    doc = soup(page)
    cards = doc.select("#resultList li.lv-li")
    stated = re.search(r"\d+", text(doc, ".lv-compte").replace(" ", ""))
    total = int(stated[0]) if stated else None
    empty = doc.select_one("#zero-resultats") is not None
    rows = [r for r in (parse(car, c) for c in cards) if r]
    complete = empty or (bool(cards) and (len(cards) >= total if total is not None
                                          else doc.select_one("#fin-liste") is not None))
    readable = sum(1 for c in cards if c.select_one("a.lv-carte") and c.select_one(".lv-t"))
    return result(NAME, rows, recognised=readable or empty, complete=complete, total=0 if empty else total)
