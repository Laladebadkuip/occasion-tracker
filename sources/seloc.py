"""Reads the Cars section of SELOC Classifieds (classifieds.seloc.org), the classifieds board of the
UK's biggest Lotus Elise/Exige owners' club. Many private Elises are sold here first.

The board is a WordPress/ClassiPress site with a custom theme. Its RSS feed has no prices and mixes
in parts, so we read the Cars archive pages instead (/ads/?seloc_category=cars, newest first,
/ads/page/N/?seloc_category=cars for older ones). The card markup of the custom theme could not be
inspected from here, so the parser does not rely on CSS classes: it groups the page by advert
links (/ads/<slug>/), and reads the title, price ("£12,500.00", "180 EUR", "Offers"), photo and
location from each group. Year and mileage only exist in titles ("Lotus Elise 1998 50,000 miles").
"""
import html as _html
import re
import urllib.parse

from .base import BlockedError, LayoutError  # noqa: F401
from .base import (FetchError, SearchResult, http_get, polite_sleep, digits, make_listing, matches_text,
                   year_of)

KEY = "seloc"
NAME = "SELOC Classifieds"
COUNTRIES = ["GB"]
KIND = "classic"
NOTES = ("UK Lotus owners' club classifieds (Cars section, mostly private Elise/Exige). Prices in GBP; "
         "year and mileage only when the seller puts them in the title (miles converted to km).")
BASE = "https://classifieds.seloc.org"
LOTUS_MODELS = ("elise", "exige", "evora", "emira", "elan", "esprit", "europa", "elite", "eclat", "excel",
                "eleven", "340r", "seven", "cortina", "eletre", "emeya", "evija", "carlton")


def build_search_url(page=1):
    path = "/ads/" if page <= 1 else f"/ads/page/{page}/"
    return BASE + path + "?seloc_category=cars"


_TAG_RE = re.compile(r"<[^>]+>")
_AD_HREF = re.compile(r'<a\b[^>]*href="((?:https?://classifieds\.seloc\.org)?/ads/([a-z0-9][a-z0-9-]*)/?)"[^>]*>(.*?)</a>',
                      re.S | re.I)
_PRICE = re.compile(r"(£|€|GBP|EUR)\s?(\d(?:[\d,. \u00a0]*\d)?)|(\d(?:[\d,.]*\d)?)\s?(EUR|GBP|€|£)", re.I)
_NOT_ADS = {"page", "feed", "category", "tag", "author"}


def _text(fragment):
    return re.sub(r"\s+", " ", _html.unescape(_TAG_RE.sub(" ", fragment or ""))).strip()


def _price(text):
    m = _PRICE.search(text or "")
    if not m:
        return None, "GBP"
    sym = (m.group(1) or m.group(4) or "").upper()
    amount = digits(m.group(2) or m.group(3))
    return amount, ("EUR" if sym in ("€", "EUR") else "GBP")


def _mileage_km(title):
    m = re.search(r"(\d[\d,.]*)\s*(k)?\s*(miles|mls|mi)\b", title or "", re.I)
    if m:
        n = digits(m.group(1).replace(".", ","))
        if n is None:
            return None
        if m.group(2):
            n *= 1000
        return round(n * 1.609344)
    m = re.search(r"(\d[\d,.]*)\s*(k)?\s*km\b", title or "", re.I)
    if m:
        n = digits(m.group(1).replace(".", ","))
        return n * 1000 if (n is not None and m.group(2)) else n
    return None


def _groups(html):
    """Yields (slug, url, chunk) per advert, in page order."""
    articles = re.split(r"(?=<article\b)", html)
    if len(articles) > 2:
        for a in articles[1:]:
            a = a[:a.find("</article>")] if "</article>" in a else a
            m = next((x for x in _AD_HREF.finditer(a) if x.group(2) not in _NOT_ADS), None)
            if m:
                yield m.group(2), m.group(1), a
        return
    firsts = []
    seen = set()
    for m in _AD_HREF.finditer(html):
        if m.group(2) in _NOT_ADS or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        firsts.append((m.start(), m.group(2), m.group(1)))
    for i, (pos, slug_, url) in enumerate(firsts):
        end = firsts[i + 1][0] if i + 1 < len(firsts) else len(html)
        yield slug_, url, html[pos:end]


def parse_card(slug_, url, chunk):
    titles = [_text(m.group(3)) for m in _AD_HREF.finditer(chunk) if m.group(2) == slug_]
    hm = re.search(r"<h[1-4][^>]*>(.*?)</h[1-4]>", chunk, re.S)
    title = _text(hm.group(1)) if hm else max(titles, key=len, default="")
    if not title:
        return None
    text = _text(chunk)
    pm = re.search(r'class="[^"]*price[^"]*"[^>]*>(.*?)</', chunk, re.S | re.I)
    price, currency = _price(_text(pm.group(1)) if pm else text.replace(title, " ", 1))
    image = None
    for im in re.finditer(r"<img\b[^>]*>", chunk):
        tag = im.group(0)
        src = None
        for attr in ("data-src", "data-lazy-src", "src"):
            m = re.search(attr + r'="([^"]+)"', tag)
            if m and "/uploads/" in m.group(1):
                src = _html.unescape(m.group(1))
                break
        if src and "seloc_11" not in src:
            image = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", src)  # WordPress thumbnail -> original
            break
    city = ""
    lm = re.search(r'class="[^"]*(?:location|city)[^"]*"[^>]*>(.*?)</(?:span|div|li|p)>', chunk, re.S | re.I)
    if lm:
        city = re.sub(r",?\s*United Kingdom$", "", _text(lm.group(1)))
    pid = re.search(r'id="post-(\d+)"', chunk)
    if not city:  # "Private Car Sales · Sandbach"
        mm = re.search(r'class="seloc-ad-meta"[^>]*>(.*?)</p>', chunk, re.S)
        parts = [x.strip() for x in _text(mm.group(1)).split("·")] if mm else []
        city = parts[1] if len(parts) > 1 and not re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]? ?\d?[A-Z]{0,2}", parts[1]) else ""
    xm = re.search(r'class="seloc-ad-excerpt"[^>]*>(.*?)</', chunk, re.S)
    excerpt = _text(xm.group(1)) if xm else ""
    if not excerpt:  # no excerpt class: the first run of text after the meta line
        xm = re.search(r'seloc-ad-meta"[^>]*>.*?</p>\s*<p[^>]*>(.*?)</p>', chunk, re.S)
        excerpt = _text(xm.group(1)) if xm else ""
    year = year_of(title) or (int(m.group(0)) if (m := re.match(r"(19|20)\d{2}\b", excerpt)) else None)
    mileage = _mileage_km(title) or _mileage_km(excerpt[:120])
    return make_listing(KEY, pid.group(1) if pid else slug_, urllib.parse.urljoin(BASE, url), title, price,
                        mileage=mileage, year=year, image=image, country="GB", city=city, description=excerpt,
                        currency=currency)


def parse_page(html):
    if "/ads/" not in html:
        if re.search(r"cf-challenge|captcha|Just a moment", html, re.I):
            raise BlockedError("SELOC Classifieds showed a bot check. Try again later.")
        raise LayoutError("SELOC Classifieds changed its page layout (no adverts found). The tracker needs an update.")
    items = []
    for slug_, url, chunk in _groups(html):
        it = parse_card(slug_, url, chunk)
        if it:
            items.append(it)
    return items


def _relevant(car, title):
    if matches_text(car, title):
        return True
    # club members often omit the make: "Elise S2 111R" is a Lotus on this board
    if (car.get("make") or "").strip().lower() == "lotus" and re.search(
            r"\b(" + "|".join(LOTUS_MODELS) + r")\b", title.lower()):
        return matches_text({"model": car.get("model")}, title)
    return False


def search(car, countries, max_pages=3):
    out, seen = [], set()
    complete = False
    for page in range(1, max_pages + 1):
        try:
            html = http_get(build_search_url(page), source=NAME)
        except FetchError as e:
            if page > 1 and "HTTP 404" in str(e):  # past the last page
                complete = True
                break
            raise
        items = parse_page(html) if page == 1 else (parse_page(html) if "/ads/" in html else [])
        new = [it for it in items if it["id"] not in seen]
        for it in new:
            seen.add(it["id"])
            if _relevant(car, it["title"]):
                if not it["title"].lower().startswith("lotus") and "lotus" not in it["title"].lower() \
                        and (car.get("make") or "").lower() == "lotus":
                    it["title"] = "Lotus " + it["title"]
                out.append(it)
        if not new:
            complete = True
            break
        polite_sleep()
    return SearchResult(out, len(out) if complete else None, complete)
