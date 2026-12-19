"""Club Lotus (UK) member classifieds: complete cars for sale."""
import re
from urllib.parse import urlencode

from . import _site as site
from .base import polite_sleep, slug
from ._site import year_of

KEY = "clublotus"
NAME = "Club Lotus"
COUNTRIES = ["GB"]
KIND = "club"
NOTES = "Club Lotus member classifieds (complete cars only); cards show no mileage, colour or location."
BASE = "https://www.clublotus.co.uk"
LINK = f"{BASE}/classifieds/?type=for-sale&clc_cat=complete-cars&clc_model=elise"
# Model values offered by the site's filter form.
MODELS = {"2-eleven", "eclat", "elan", "elan-2", "eletre", "elise", "elite", "emeya", "emira", "esprit", "europa", "evija",
          "evora", "excel", "exige", "lotus-carlton", "lotus-cortina", "m100", "seven", "sunbeam"}
_SOLD = re.compile(r"\b(?:sold|reserved|sale agreed|spoken for)\b", re.I)
_GBP = re.compile(r"£\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?\b", re.I)
_THUMB = re.compile(r"url\(['\"]?(https://[^'\")]+?)(?:-\d+x\d+)?(\.\w+)['\"]?\)")


def price_of(label):
    m = _GBP.search(label or "")
    if not m:
        return None
    value = float(m[1].replace(",", "")) * (1000 if m[2] else 1)
    return int(value) or None


def parse(card):
    """One classifieds card -> listing, or None when it is not a car for sale."""
    href = card.get("href") or ""
    title = site.text(card, ".clc-card-title")
    chips = [site.text(c) for c in card.select(".clc-chip")]
    if not href.startswith(BASE + "/classifieds/") or not title or "Complete Cars" not in chips or _SOLD.search(title):
        return None
    model = site.text(card, ".clc-chip-model")
    thumb = _THUMB.search(card.select_one(".clc-card-thumb").get("style", "")) if card.select_one(".clc-card-thumb") else None
    label = site.text(card, ".clc-price").split("≈")[0]
    row = site.make_listing(KEY, slug(href.rstrip("/").rsplit("/", 1)[-1]), href.split("?")[0], title,
                            price_of(label), year=year_of(title),
                            image=thumb[1] + thumb[2] if thumb else None, country="GB", currency="GBP",
                            description=f"{title}. {label}".strip())
    row["_model"] = model
    return row


def search(car, countries, max_pages):
    if "GB" not in countries or not site.is_lotus(car):
        return site.SearchResult()
    model = slug(car.get("model"))
    query = {"type": "for-sale", "clc_cat": "complete-cars"}
    if model in MODELS:
        query["clc_model"] = model
    rows, seen, complete = [], 0, True
    for page in range(1, min(max_pages, 6) + 1):
        if page > 1:
            polite_sleep()
        html = site.fetch(f"{BASE}/classifieds/?{urlencode(dict(query, paged=page))}", NAME)
        doc = site.soup(html)
        cards = doc.select("a.clc-card")
        seen += len(cards) or bool(doc.select_one(".clc-empty"))
        for card in cards:
            row = parse(card)
            if row:
                chip = row.pop("_model")
                if site.matches_text(car, "Lotus", row["title"], chip):
                    rows.append(row)
        complete = not doc.select_one("a.next.page-numbers")
        if complete:
            break
    return site.result(NAME, rows, recognised=seen, complete=complete)
