"""LotusElan.net marketplace (Discourse): Elan adverts that state a UK price or location in the title."""
import json
import re

from . import _site as site
from .base import polite_sleep
from ._site import year_of
from .clublotus import price_of

KEY = "lotuselan"
NAME = "LotusElan.net"
COUNTRIES = ["GB"]
KIND = "club"
NOTES = "Elan and Elan +2 threads only; kept only when the title shows a £ price or a UK place; many have no price."
BASE = "https://forums.lotuselan.net"
LINK = f"{BASE}/c/marketplace/lotus-elans-and-plus-2s-for-sale/24"
_UK = re.compile(r"£|\b(?:UK|U\.K\.|England|Scotland|Wales|Great Britain|Devon|Kent|Surrey|Essex|Sussex|Yorkshire|"
                 r"Cornwall|Norfolk|Suffolk|London|Cheshire|Lancashire|Somerset|Dorset|Hampshire)\b", re.I)
_WANTED = re.compile(r"\b(?:wanted|wtb|looking for|want to buy|sold)\b", re.I)
_PLUS2 = re.compile(r"\+\s*2|plus[ -]?2", re.I)


def parse(data, model):
    """The topic list of a category JSON -> (listings, topics seen)."""
    topics = (data.get("topic_list") or {}).get("topics")
    if not isinstance(topics, list):
        raise site.LayoutError(f"{NAME}: no topic list in the response")
    rows = []
    for t in topics:
        try:
            title, tags = t["title"], " ".join(x["name"] if isinstance(x, dict) else str(x) for x in t.get("tags") or [])
            if t.get("pinned") or t.get("closed") or t.get("archived") or not t.get("visible", True):
                continue
            if _WANTED.search(title) or not _UK.search(title) or (model == "elan 2" and not _PLUS2.search(f"{title} {tags}")):
                continue
            created = site.when(t.get("created_at"))
            rows.append(site.make_listing(KEY, t["id"], f"{BASE}/t/{t['slug']}/{t['id']}", title, price_of(title),
                                          year=year_of(title), image=t.get("image_url"), country="GB", currency="GBP",
                                          listed_at=created, description=title))
        except (KeyError, TypeError):
            continue
    return rows, len(topics)


def search(car, countries, max_pages):
    model = re.sub(r"[^a-z0-9]+", " ", (car.get("model") or "").lower()).strip()
    if "GB" not in countries or not site.is_lotus(car) or model not in ("elan", "elan 2"):
        return site.SearchResult()
    rows, seen = [], 0
    for page in range(min(max_pages, 2)):
        if page:
            polite_sleep()
        try:
            data = json.loads(site.fetch(f"{LINK}.json?page={page}", NAME, headers={"Accept": "application/json"}))
        except ValueError as error:
            raise site.LayoutError(f"{NAME}: the response was not JSON") from error
        got, count = parse(data, model)
        rows += got
        seen += count
        if count < 30:
            break
    return site.result(NAME, rows, recognised=seen, complete=False)
