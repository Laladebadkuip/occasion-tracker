"""Club Lotus France forum (phpBB) 'Ventes (public)': Lotus cars for sale; details come from the first post."""
import re
import time
from urllib.parse import parse_qs, urljoin, urlsplit

from . import _site as site
from .base import polite_sleep
from .lotusforumde import ACTIVE_DAYS, MAX_THREADS, details, iso

KEY = "clublotusfr"
NAME = "Club Lotus France"
COUNTRIES = ["FR"]
KIND = "club"
NOTES = "French Lotus forum threads; only the 8 most recently active matching threads per scan, no price = skipped."
BASE = "https://forum.club-lotus.fr"
LINK = f"{BASE}/viewforum.php?f=80"
_UNWANTED = re.compile(r"\b(?:vendu[es]?|sold|recherche|cherche|jantes?|porte[- ]bagages?|pneus?|capot|"
                       r"plateau|caterham|yokohama|achète)\b|c'est vendu", re.I)
_SOLD = re.compile(r"\bvendu[es]?\b|\bsold\b", re.I)


def parse_board(page):
    """(threads, rows seen, next page url)."""
    doc = site.soup(page)
    out, seen = [], 0
    for row in doc.select("li.row"):
        link = row.select_one("a.topictitle")
        if not link:
            continue
        seen += 1
        query = parse_qs(urlsplit(link["href"]).query)
        stamps = [t.get("datetime") for t in row.select("time")]
        if "t" in query:
            out.append({"id": query["t"][0], "url": f"{BASE}/viewtopic.php?t={query['t'][0]}", "title": site.text(link),
                        "started": iso(stamps[1]) if len(stamps) > 1 else None, "active": iso(stamps[0]) if stamps else None})
    nxt = doc.select_one(".pagination li.next a")
    return out, seen, re.sub(r"[&?]sid=\w+", "", urljoin(BASE + "/", nxt["href"])) if nxt else None


def parse_thread(page):
    """(text of the first post, first attached photo)."""
    post = site.soup(page).select_one("div.post")
    if post is None or post.select_one(".content") is None:
        return None, None
    img = post.select_one(".attachbox img[src]")
    photo = urljoin(BASE + "/", img["src"]) if img else None
    return " ".join(post.select_one(".content").get_text(" ").split()), photo


def search(car, countries, max_pages):
    if "FR" not in countries or not site.is_lotus(car):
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
        if post and _SOLD.search(post[:80]):
            continue
        info = details(t["title"], post or "")
        if info["price"]:
            rows.append(site.make_listing(KEY, t["id"], t["url"], t["title"], info["price"], mileage=info["mileage"],
                                          year=info["year"], power=info["power"], image=photo, country="FR",
                                          listed_at=t["started"], description=(post or "")[:600]))
    return site.result(NAME, rows, recognised=seen, complete=False)
