"""Shared helpers for plain public pages: marketplaces, club classifieds and auction houses.

One ordinary request per page. A refusal or bot check is reported as blocked and never worked around.
"""
import datetime
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from bs4 import BeautifulSoup

from .base import (HEADERS, BlockedError, FetchError, LayoutError, SearchResult, _dump, digits, make_listing,
                   matches_text)

RESULT_DAYS = 365
_BOT = re.compile(r"verify(?:ing)? (?:that )?you(?: are|['’]re) (?:a human|human|not a robot)|complete the automatic check"
                  r"|verifying your browser|captcha challenge|pardon our interruption"
                  r"|<title>\s*(?:just a moment|access denied|attention required)", re.I)


def fetch(url, name, *, headers=None, json_body=None, form=None, timeout=25):
    """GET a public page (or POST json_body or the form fields) and return its text, decoded with the charset the site states."""
    h = dict(HEADERS, **(headers or {}))
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode()
        h.setdefault("Content-Type", "application/json")
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as response:
            raw = response.read(12_000_001)
            charset = response.headers.get_content_charset()
            size = response.headers.get("Content-Length") or ""
    except urllib.error.HTTPError as error:
        _dump(name, url, error.code, "")
        exc = BlockedError if error.code in (401, 403, 429, 503) else FetchError
        raise exc(f"{'Blocked by ' + name if exc is BlockedError else name + ' returned'}"
                  f" {'(' if exc is BlockedError else ''}HTTP {error.code}{')' if exc is BlockedError else ''}") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise FetchError(f"Could not reach {name} ({type(error).__name__})") from error
    if len(raw) > 12_000_000:
        raise LayoutError(f"{name} returned an unexpectedly large page")
    if size.isdigit() and len(raw) < int(size):  # half a page would make the missing ads look sold
        raise FetchError(f"{name} sent an incomplete page")
    if not charset:
        stated = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4000], re.I)
        charset = stated[1].decode() if stated else "utf-8"
    try:
        text = raw.decode(charset, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    _dump(name, url, 200, text)
    if _BOT.search(text[:20000]):
        raise BlockedError(f"Blocked by {name} (bot check)")
    return text


def soup(page):
    return BeautifulSoup(page, "html.parser")


def text(node, selector=None):
    """Visible text of a node (or of its first match for selector), on one line."""
    if node is not None and selector:
        node = node.select_one(selector)
    return " ".join(" ".join(node.stripped_strings).split()) if node is not None else ""


def next_data(page, name):
    """The JSON a Next.js site embeds in its page."""
    m = re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise LayoutError(f"{name}: the page data was not found")
    try:
        return json.loads(m[1])
    except ValueError as error:
        raise LayoutError(f"{name}: the page data could not be read") from error


def ld_json(page):
    """Every JSON-LD object on the page, with @graph lists flattened."""
    out = []
    for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                out.extend(x for x in item.get("@graph", [item]) if isinstance(x, dict))
    return out


_SYMBOLS = (("€", "EUR"), ("£", "GBP"), ("zł", "PLN"), ("Ft", "HUF"), ("kr", None), ("lei", "RON"))


def year_of(value):
    """A build year standing on its own, so '19900€' and '20500 miles' are not years."""
    m = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", str(value or ""))
    return int(m[0]) if m else None


def money(label, default="EUR"):
    """'34 900 €' -> (34900, 'EUR'); '£12,950' -> (12950, 'GBP'); '149.900 kr.' -> (149900, default)."""
    s = re.sub(r"[\s\u00a0\u202f\u2009]+", " ", str(label or ""))
    m = re.search(r"\d{1,3}(?:[ .,'’]\d{3})+(?!\d)|\d+", s)
    if not m:
        return None, default
    cur = next((c or default for sign, c in _SYMBOLS if sign.lower() in s.lower()), None)
    code = re.search(r"\b(EUR|GBP|PLN|HUF|DKK|SEK|RON|CHF|CZK|USD)\b", s, re.I)
    return int(re.sub(r"\D", "", m[0])) or None, code[1].upper() if code else cur or default


_MONTH = {m: i for i, names in enumerate((
    "jan janv ene sty", "feb fév fev", "mar mrt mär maa mars", "apr avr abr kwi", "may mei mai maj mag", "jun juin giu cze",
    "jul juil lug lip", "aug août aou ago sie", "sep set wrz", "oct okt ott paź", "nov lis", "dec dez déc dic gru"), 1)
    for m in names.split()}


def when(label):
    """The first full date in a text, past or future, as unix time (noon UTC, or the stated hour)."""
    s = str(label or "").lower()
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})(?:[t ](\d{2}):(\d{2}))?", s)
    if m:
        y, mo, d, hh, mm = (int(x) if x else None for x in m.groups())
    else:
        m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th|\.|er)?(?: of)?[ /.-]+([a-zà-ÿź]{3,10}|\d{1,2})[.,]?[ /.-]+(\d{4})"
                      r"(?:[^\d]{1,12}(\d{1,2})[:.](\d{2}))?", s)
        if m:
            d, mon, y, hh, mm = m.groups()
        else:
            m = re.search(r"\b([a-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", s)
            if not m:
                return None
            mon, d, y = m.groups()
            hh = mm = None
        mo = int(mon) if mon.isdigit() else _MONTH.get(mon[:4]) or _MONTH.get(mon[:3])
        y, d = int(y), int(d)
        hh, mm = (int(hh), int(mm)) if hh else (None, None)
    try:
        return datetime.datetime(y, mo, d, 12 if hh is None else hh, mm or 0, tzinfo=datetime.timezone.utc).timestamp()
    except (ValueError, TypeError):
        return None


def recent(sale_at):
    """A past sale that is still worth showing."""
    return bool(sale_at) and time.time() - sale_at <= RESULT_DAYS * 86400


def wants_results(car):
    """Past results rarely change. The server asks for the whole last year once a day, else only the newest sale."""
    return car.get("results", True)


def make_lot(source, id, url, title, *, state, price=None, price_type="", sale_at=None, estimate="", **kw):
    """One auction lot. Leave price as None when the site does not state one."""
    return make_listing(source, id, url, title, price, auction=True, sale_state=state, sale_at=sale_at,
                        price_type=price_type, estimate=estimate, **kw)


def result(name, rows, *, recognised, complete=False, total=None, unavailable=()):
    """Return the rows, or say the layout changed when the page held neither cards nor an 'empty' message.

    recognised: number of cards (of any make) the parser understood, or True if the site said it has none.
    """
    if not rows and not recognised:
        raise LayoutError(f"{name}: no listings recognised on the page")
    unique = {}
    for r in rows:  # some pages hold every card twice, once for phones and with less detail
        if r["id"] not in unique or (r["price"] and not unique[r["id"]]["price"]):
            unique[r["id"]] = r
    return SearchResult(list(unique.values()), total, complete, unavailable)


def is_lotus(car):
    return (car.get("make") or "").strip().lower() == "lotus"


__all__ = ["BlockedError", "FetchError", "LayoutError", "SearchResult", "digits", "fetch", "is_lotus", "ld_json",
           "make_listing", "make_lot", "matches_text", "money", "next_data", "recent", "result", "soup", "text",
           "wants_results", "when", "year_of"]
