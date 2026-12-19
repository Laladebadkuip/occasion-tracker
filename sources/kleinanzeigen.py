"""Reads car listings from Kleinanzeigen.de (formerly eBay Kleinanzeigen), Germany's biggest
classifieds site. Many private Lotus Elise owners sell here and never list on mobile.de.

The site has no make/model filter in its public search form, so we use the search form URL
(/s-suchanfrage.html, which redirects to the canonical result URL) with the keywords
"<make> <model>" in the cars category (216), newest first, offers only. Result cards are
<article data-adid=... data-href=...> elements (the Astro-based layout used since autumn 2026;
the older "aditem" layout is parsed too). Unrelated hits are dropped with matches_text().
"""
import html as _html
import re
import urllib.parse

from .base import BlockedError, LayoutError  # noqa: F401
from .base import (parse_listed_date, FetchError, SearchResult, http_get, polite_sleep, digits, make_listing, matches_text)

KEY = "kleinanzeigen"
NAME = "Kleinanzeigen.de"
COUNTRIES = ["DE"]
KIND = "marketplace"
NOTES = ("German classifieds (lots of private sellers). Free-text search in the cars category, "
         "newest first; 25 results per page. Detail fields (fuel, gearbox) are not on the result cards.")
BASE = "https://www.kleinanzeigen.de"
CARS_CATEGORY = 216


def build_search_url(car, page=1):
    f = car.get("filters") or {}
    words = " ".join(x for x in [car.get("make"), car.get("model"), f.get("keyword")] if x)
    q = {"keywords": words, "categoryId": str(CARS_CATEGORY), "adType": "OFFER", "sortingField": "SORTING_DATE"}
    if f.get("price_from"):
        q["minPrice"] = str(f["price_from"])
    if f.get("price_to"):
        q["maxPrice"] = str(f["price_to"])
    if page > 1:
        q["pageNum"] = str(page)
    return BASE + "/s-suchanfrage.html?" + urllib.parse.urlencode(q)


_TAG_RE = re.compile(r"<[^>]+>")


def _text(fragment):
    return re.sub(r"\s+", " ", _html.unescape(_TAG_RE.sub(" ", fragment or ""))).strip()


def _attr(tag_html, name):
    m = re.search(r'\b' + name + r'\s*=\s*"([^"]*)"', tag_html)
    return _html.unescape(m.group(1)) if m else None


def _large_image(src):
    if not src:
        return None
    if src.startswith("//"):
        src = "https:" + src
    return re.sub(r"\?rule=\$_\d+\.(AUTO|JPG)", "?rule=$_59.AUTO", src)


def parse_card(chunk):
    """chunk = the HTML of one <article ...> ... </article>. Returns a listing or None."""
    open_tag = chunk[:chunk.find(">") + 1]
    ad_id = _attr(open_tag, "data-adid")
    if not ad_id:
        return None
    href = _attr(open_tag, "data-href")
    hm = re.search(r"<h[23][^>]*>(.*?)</h[23]>", chunk, re.S)
    title = _text(hm.group(1)) if hm else ""
    if not href and hm:
        href = _attr(hm.group(1), "href")
    url = urllib.parse.urljoin(BASE + "/", href) if href else f"{BASE}/s-anzeige/{ad_id}"

    after_title = chunk[hm.end():] if hm else chunk
    price = None
    for p in re.findall(r"<p[^>]*>(.*?)</p>", after_title, re.S):
        t = _text(p)
        if "€" in t:
            price = digits(re.search(r"[\d.]+(?:,\d{1,2})?\s*€", t).group(0)) if re.search(r"\d", t) else None
            break
    snippet = ""
    for p in re.findall(r"<p[^>]*>(.*?)</p>", after_title, re.S):
        t = _text(p)
        if t and "€" not in t:
            snippet = t
            break

    spans = [_text(s) for s in re.findall(r"<span[^>]*>(.*?)</span>", chunk, re.S)]
    spans = [s for s in spans if s]
    mileage = year = None
    city = ""
    for s in spans:
        if mileage is None and re.fullmatch(r"[\d.]+\s*km", s):
            mileage = digits(s)
        elif year is None and re.search(r"(?:EZ\s*)?\b\d{1,2}/((?:19|20)\d{2})\b", s):
            year = int(re.search(r"/((?:19|20)\d{2})\b", s).group(1))
        elif not city and re.match(r"\d{5}\s+\S", s):
            city = re.sub(r"^\d{5}\s+", "", s)
    if not city:  # old layout: <div class="aditem-main--top--left"> 10115 Berlin </div>
        lm = re.search(r'aditem-main--top--left[^>]*>(.*?)</div>', chunk, re.S)
        if lm:
            city = re.sub(r"^\d{5}\s+", "", _text(lm.group(1)))
    if year is None:
        ym = re.search(r"\bEZ\s*(?:\d{1,2}/)?((?:19|20)\d{2})\b", _text(chunk))
        year = int(ym.group(1)) if ym else None

    seller = ""
    pm = re.search(r'<a[^>]+href="/pro/[^"]*"[^>]*>(.*?)</a>', chunk, re.S)
    if pm and _text(pm.group(1)) not in ("", "PRO"):
        seller = _text(pm.group(1))

    im = re.search(r"<img\b[^>]*>", chunk)
    image = None
    if im:
        image = _large_image(_attr(im.group(0), "src") or _attr(im.group(0), "data-imgsrc"))
    else:
        dm = re.search(r'data-imgsrc="([^"]+)"', chunk)
        image = _large_image(_html.unescape(dm.group(1))) if dm else None

    dm = re.search(r">\s*((?:Heute|Gestern)[^<]{0,12}|\d{2}\.\d{2}\.\d{4})\s*<", chunk)
    when = dm.group(1) if dm else ""
    listing = make_listing(KEY, ad_id, url, title, price, mileage=mileage, year=year, image=image,
                           description=snippet, country="DE", city=city, seller=seller, listed_at=parse_listed_date(when.strip()))
    listing["_snippet"] = snippet
    return listing


def parse_page(html):
    if re.search(r"captcha|Ich bin kein Roboter|Zugriff verweigert", html[:20000], re.I) and "data-adid" not in html:
        raise BlockedError("Kleinanzeigen.de showed a bot check. Try again later.")
    cut = html.find('id="srchrslt-adtable-altads"')  # "alternative ads" further away / other searches
    main = html[:cut] if cut > 0 else html
    chunks = re.split(r"(?=<article\b)", main)
    items = []
    for c in chunks:
        if not c.startswith("<article"):
            continue
        end = c.find("</article>")
        it = parse_card(c[:end] if end > 0 else c)
        if it:
            items.append(it)
    text = _text(main)
    total = None
    tm = re.search(r"\d[\d.]*\s*-\s*\d[\d.]*\s+von\s+(\d[\d.]*)", text)
    if tm:
        total = digits(tm.group(1))
    elif re.search(r"Es wurden keine Ergebnisse", text, re.I):
        total = 0
    if not items and total is None and "srchrslt" not in html and "<article" not in html:
        raise LayoutError("Kleinanzeigen.de changed its page layout (no result list found). The tracker needs an update.")
    return items, total


def search(car, countries, max_pages=5):
    out, seen = [], set()
    total, complete = None, False
    for page in range(1, max_pages + 1):
        items, total_ = parse_page(http_get(build_search_url(car, page), source=NAME))
        if total_ is not None:
            total = total_
        new = 0
        for it in items:
            snippet = it.pop("_snippet", "")
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            new += 1
            if matches_text(car, it["title"], snippet):
                out.append(it)
        if not items or new == 0 or len(items) < 25 or (total is not None and len(seen) >= total):
            complete = True
            break
        polite_sleep()
    # `total` counts keyword hits before the make/model check, so report what we kept when complete
    return SearchResult(out, len(out) if complete else total, complete)
