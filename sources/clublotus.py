"""Club Lotus (UK) member classifieds: complete cars for sale."""
import re
from urllib.parse import urlencode

from . import _site as site
from .base import BlockedError, FetchError, polite_sleep, slug
from ._site import year_of

KEY = "clublotus"
NAME = "Club Lotus"
COUNTRIES = ["GB"]
KIND = "club"
NOTES = ("Club Lotus member classifieds (complete cars only); mileage and year are read from the ad pages; "
         "no location.")
DETAILS = False  # search() reads the ad pages itself, so the generic detail reader is not needed
MAX_DETAILS = 12  # ad pages per search; further ads keep the card data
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
    """One classifieds card -> its fields, or None when it is not a car for sale."""
    href = card.get("href") or ""
    title = site.text(card, ".clc-card-title")
    chips = [site.text(c) for c in card.select(".clc-chip")]
    if not href.startswith(BASE + "/classifieds/") or not title or "Complete Cars" not in chips or _SOLD.search(title):
        return None
    model = site.text(card, ".clc-chip-model")
    thumb = _THUMB.search(card.select_one(".clc-card-thumb").get("style", "")) if card.select_one(".clc-card-thumb") else None
    return {"url": href.split("?")[0], "title": title, "model": model,
            "label": site.text(card, ".clc-price").split("≈")[0],
            "image": thumb[1] + thumb[2] if thumb else None}


def mileage_km(value):
    """The ad's Mileage fact in km. The site is British, so a bare number means miles."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k(?!m))?", value, re.I)
    if not m:
        return None
    number = float(m[1].replace(",", "")) * (1000 if m[2] else 1)
    return round(number if re.search(r"km|kilomet", value, re.I) else number * 1.609344)


def listing(card, page=""):
    """Card fields plus the ad page (empty when it was not read) -> listing."""
    doc = site.soup(page)
    facts = {site.text(li, "span"): site.text(li).removeprefix(site.text(li, "span")).strip()
             for li in doc.select(".clc-facts li")}
    url, title, label = card["url"], card["title"], card["label"]
    return site.make_listing(KEY, slug(url.rstrip("/").rsplit("/", 1)[-1]), url, title, price_of(label),
                             year=year_of(facts.get("Year")) or year_of(title),
                             mileage=mileage_km(facts.get("Mileage", "")), image=card["image"], country="GB",
                             currency="GBP",
                             description=f"{title}. {label} {site.text(doc, '.clc-body')}".strip())


def search(car, countries, max_pages):
    if "GB" not in countries or not site.is_lotus(car):
        return site.SearchResult()
    model = slug(car.get("model"))
    query = {"type": "for-sale", "clc_cat": "complete-cars"}
    if model in MODELS:
        query["clc_model"] = model
    rows, seen, complete, details = [], 0, True, 0
    for page in range(1, min(max_pages, 6) + 1):
        if page > 1:
            polite_sleep()
        html = site.fetch(f"{BASE}/classifieds/?{urlencode(dict(query, paged=page))}", NAME)
        doc = site.soup(html)
        cards = doc.select("a.clc-card")
        seen += len(cards) or bool(doc.select_one(".clc-empty"))
        for card in cards:
            found = parse(card)
            if not found or not site.matches_text(car, "Lotus", found["title"], found["model"]):
                continue
            ad = ""
            if details < MAX_DETAILS:
                details += 1
                polite_sleep()
                try:
                    ad = site.fetch(found["url"], NAME)
                except BlockedError:
                    raise  # the server then keeps the old stock
                except FetchError:
                    pass
            rows.append(listing(found, ad))
        complete = not doc.select_one("a.next.page-numbers")
        if complete:
            break
    return site.result(NAME, rows, recognised=seen, complete=complete)
