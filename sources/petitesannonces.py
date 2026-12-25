"""Lotus listings from Petitesannonces.ch, a Swiss classifieds site (its Lotus category, all models on one table)."""
import datetime
import re
from urllib.parse import urljoin

from .base import polite_sleep
from ._site import (SearchResult, digits, fetch, is_lotus, make_listing, matches_text, money, result, soup, text,
                    year_of)

KEY = "petitesannonces"
NAME = "Petitesannonces.ch"
COUNTRIES = ["CH"]
KIND = "marketplace"
NOTES = "Lotus only; the table gives no fuel, gearbox or seller, and the date has no year."
BASE = "https://www.petitesannonces.ch"
LINK = BASE + "/recherche/?cy=7&tid=140338"
USER_AGENT = "OccasionTracker/1.0 (personal used-car search)"
MAX_REQUESTS = 10
PLACEHOLDERS = (1, 111, 1111, 9999999)
_NOT_A_SALE = re.compile(r"\b(?:cherche|recherch\w*|ach[eè]te\w*|achat|rachat|votre r[ée]f[ée]rence|location|[àa] louer"
                         r"|vendue?|r[ée]serv[ée]e?)\b|^(?:lotus )?(?:pi[èe]ces?|jantes|hard[ -]?top|moteur)\b", re.I)


def listed(label, today=None):
    """'18.12' is the most recent 18 December that is not in the future."""
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{2}|\d{4}))?", label)
    if not m:
        return None
    today = today or datetime.date.today()
    day, month = int(m[1]), int(m[2])
    year = int(m[3]) % 100 + 2000 if m[3] else today.year - ((month, day) > (today.month, today.day))
    try:
        return datetime.datetime(year, month, day, 12, tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        return None


def parse(car, row):
    """One table row, or None when it is not a sale of the requested car."""
    link = row.select_one(".elcm a[href]")
    number = re.fullmatch(r"/a/(\d+)", link["href"]) if link else None
    title = text(link)
    if not number or not matches_text(car, "Lotus " + title) or _NOT_A_SALE.search(title):
        return None
    amount = text(row, ".elsp")
    price = money(amount, "CHF")[0] if re.match(r"\d", amount) else None
    image = row.select_one(".elsi img[src]")
    return make_listing(
        KEY, number[1], BASE + link["href"], title, None if price in PLACEHOLDERS else price, currency="CHF",
        year=year_of(text(row, ".elcy")), mileage=digits(text(row, ".elck")), country="CH",
        city=re.sub(r"\s*\([A-Z]{2}\)$", "", text(row, ".elsl")),
        image=urljoin(BASE, image["src"]) if image else None, listed_at=listed(text(row, ".elss")))


def next_page(document, url, number):
    """The address of result page `number`, taken from the page's own links."""
    for a in document.select('a[href*="tid=140338"]'):
        if text(a) == str(number):
            found = urljoin(url, a["href"])
            if found.startswith(BASE + "/recherche/"):
                return found
    return None


def search(car, countries, max_pages):
    if "CH" not in countries or not is_lotus(car):
        return SearchResult()
    url, rows, seen, total = LINK, [], set(), None
    for number in range(1, min(max_pages, MAX_REQUESTS) + 1):
        if number > 1:
            polite_sleep(3)
        document = soup(fetch(url, NAME, headers={"User-Agent": USER_AGENT}))
        stated = re.search(r"Annonces [\d'’]+ - [\d'’]+ sur ([\d'’]+)", text(document))
        total = digits(stated[1]) if stated else total
        found = [r for r in document.select("div.ele") if r.select_one('.elcm a[href^="/a/"]')]
        seen.update(r.select_one('.elcm a[href^="/a/"]')["href"] for r in found)
        rows += [r for r in (parse(car, r) for r in found) if r]
        url = next_page(document, url, number + 1)
        if not found or not url or (total is not None and len(seen) >= total):
            break
    empty = total == 0 or "Aucune annonce" in text(document)
    complete = empty or (total is not None and len(seen) >= total)
    total = None if car.get("model") else total  # the site counts every Lotus
    return result(NAME, rows, recognised=len(seen) or empty, total=total, complete=complete)
