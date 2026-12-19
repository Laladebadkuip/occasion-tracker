"""Lotus-Forum.de (WoltLab) 'Biete' threads for Lotus cars; price and details come from the first post."""
import datetime
import re
import time
from urllib.parse import urljoin

from . import _site as site
from .base import digits, polite_sleep
from ._site import year_of

KEY = "lotusforumde"
NAME = "Lotus-Forum.de"
COUNTRIES = ["DE"]
KIND = "club"
NOTES = "German Lotus forum threads; only the 8 most recently active matching threads per scan, no price = skipped."
BASE = "https://www.lotus-forum.de"
LINK = f"{BASE}/WBB/index.php?board/51-lotus-or-seven-cars/"
ACTIVE_DAYS, MAX_THREADS = 120, 8
_SKIP_LABEL = {"suche", "gesucht", "verkauft", "erledigt"}
_UNWANTED = re.compile(r"\b(?:verkauft|sold|reserviert|suche|gesucht|felgen|räder|teile|ersatzteile|spoiler|modellautos?|"
                       r"jantes|porte[- ]bagage)\b", re.I)
_NUM = r"(\d{1,3}(?:[ .\u00a0'’]\d{3})+|\d{4,6})"
_NOT_MONEY = r"(?!\d|\s*(?:km|miles?|meilen|ps|ch)\b)"
_PRICE = re.compile(rf"{_NUM}(?:,-)?\s*(?:€|eur\b|euros?\b)|(?:€|prix\s*:?|preis\s*:?|vb\s*:?)\s*{_NUM}{_NOT_MONEY}", re.I)
_ASKING = re.compile(r"\b(?:(?:verkaufs|fest)?preis(?:vorstellung)?|prix(?: de vente| demandé)?|vh?b)\b[\s:=-]{0,6}(?:€\s*)?"
                     + _NUM + _NOT_MONEY, re.I)
_KM = re.compile(r"(\d{1,3}(?:[ .\u00a0'’,]\d{3})+|\d{3,6})\s*(km|miles?|mi|meilen)\b", re.I)
_LESS = re.compile(r"\b(?:unter|keine|kaum|nur|weniger als|moins de|under|alle|tous les)\s+$", re.I)
_POWER = re.compile(r"\b(\d{2,3})\s*(ps|hp|bhp|ch|cv|kw)\b", re.I)
_YEAR = re.compile(r"(?:EZ|Erstzulassung|Baujahr|BJ|Ann[ée]e|circulation)\D{0,25}?(?:\d{1,2}[/.])?((?:19|20)\d{2})", re.I)


def price_in(text):
    """The labelled asking price, else the first amount in euros. Under 2000 is a part or a deposit.

    "Neupreis 65.000 €, VB 38.000 €" is for sale at 38000.
    """
    for pattern in (_ASKING, _PRICE):
        for m in pattern.finditer(text or ""):
            value = digits(next(g for g in m.groups() if g))
            if value and value >= 2000:
                return value
    return None


def km_in(text):
    """Mileage in km: the largest figure stated, since owners also quote the mileage at purchase."""
    best = 0
    for m in _KM.finditer(text or ""):
        value = digits(m[1])
        # "unter 1.000 km gefahren" is about the tyres or the last years
        if value and value < 400_000 and not _LESS.search(text[max(0, m.start() - 20):m.start()]):
            best = max(best, round(value * (1.609344 if m[2].lower().startswith("m") else 1)))
    return best or None


def power_in(text):
    m = _POWER.search(text or "")
    return f"{m[1]} {m[2].upper() if m[2].lower() in ('ps', 'kw') else m[2].lower()}" if m else None


def details(title, post):
    """Price, mileage, year and power from the title, falling back to the first post."""
    text = f"{title}\n{post}"
    year = year_of(title) or (int(m[1]) if (m := _YEAR.search(post)) else None)
    return dict(price=price_in(title) or price_in(post), mileage=km_in(title) or km_in(post), year=year,
                power=power_in(title) or power_in(post) or "")


def iso(value):
    try:
        return datetime.datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def parse_board(page):
    """(threads, cards seen, next page url). A thread is {id, url, title, started, active}."""
    doc = site.soup(page)
    out, seen = [], 0
    for ol in doc.select("ol.wbbThread"):
        link = ol.select_one("a.wbbTopicLink")
        if not link:
            continue
        seen += 1
        label = site.text(ol, ".labelList a").lower()
        if ol.get("data-is-sticky") == "1" or ol.get("data-is-announcement") == "1" or ol.get("data-is-link") == "1" \
                or ol.get("data-is-closed") == "1" or label in _SKIP_LABEL:
            continue
        stamps = [t.get("date") for t in ol.select("woltlab-core-date-time")]
        out.append({"id": str(ol.get("data-thread-id")), "url": urljoin(BASE, link["href"]).split("&")[0],
                    "title": site.text(link), "started": iso(stamps[0]) if stamps else None,
                    "active": iso(stamps[-1]) if stamps else None})
    nxt = doc.select_one('link[rel="next"]')
    return out, seen, nxt["href"] if nxt else None


def parse_thread(page):
    """(text of the first post, first photo)."""
    body = site.soup(page).select_one(".wbbPost .messageText, .message .messageText")
    if body is None:
        return None, None
    post = body.find_parent(class_=["wbbPost", "message"]) or body
    images = body.select("img[src]") + post.select("img.attachmentThumbnailImageScalable[src]")
    photo = next((i["src"] for i in images if "smiley" not in (i.get("class") or [])
                  and i["src"].startswith("https://")), None)
    return " ".join(body.get_text(" ").split()), photo


def search(car, countries, max_pages):
    if "DE" not in countries or not site.is_lotus(car):
        return site.SearchResult()
    url, threads, seen = LINK, [], 0
    for n in range(min(max_pages, 3)):
        if n:
            polite_sleep()
        rows, count, url = parse_board(site.fetch(url, NAME))
        threads += rows
        seen += count
        if not url:
            break
    cutoff = time.time() - ACTIVE_DAYS * 86400
    wanted = [t for t in threads if site.matches_text(car, "Lotus", t["title"]) and not _UNWANTED.search(t["title"])
              and (t["active"] or 0) >= cutoff]
    wanted.sort(key=lambda t: -t["active"])
    rows = []
    for t in wanted[:MAX_THREADS]:
        polite_sleep()
        post, photo = parse_thread(site.fetch(t["url"], NAME))
        info = details(t["title"], post or "")
        if info["price"]:
            rows.append(site.make_listing(KEY, t["id"], t["url"], t["title"], info["price"], mileage=info["mileage"],
                                          year=info["year"], power=info["power"], image=photo, country="DE",
                                          listed_at=t["started"], description=(post or "")[:600]))
    return site.result(NAME, rows, recognised=seen, complete=False)
