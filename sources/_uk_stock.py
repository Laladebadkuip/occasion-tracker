"""Read the advertised stock on a UK dealer's public inventory page."""
import html
import re
from urllib.parse import urljoin, urlsplit

from .base import BlockedError, LayoutError, SearchResult, digits, http_get, make_listing, matches_text, year_of


def plain(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", markup)).split())


def stock(car, countries, key, name, url, prefix):
    if "GB" not in countries:
        return SearchResult()
    page = http_get(url, source=name)
    if re.search(r"verify you are human|just a moment\.\.\.|captcha challenge", page, re.I):
        raise BlockedError(f"Blocked by {name}")
    rows = {}
    seen = priced = 0
    previous = 0
    for a in re.finditer(r"""<a\b[^>]*?\shref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a\s*>""", page, re.I | re.S):
        link = urljoin(url, html.unescape(a[1])).split("?")[0].split("#")[0]
        parts = urlsplit(link)
        if (parts.scheme != "https" or parts.netloc != urlsplit(url).netloc
                or not parts.path.startswith(prefix)):
            continue
        # Hofmann's places the price and title before its View details link.
        body = a[2]
        if key == "hofmanns":
            if "view details" not in plain(body).lower():
                continue
            body = page[previous:a.end()]
            previous = a.end()
        info = plain(body)
        if not info:
            continue
        seen += 1
        prices = list(re.finditer(r"£\s*([0-9][0-9,]+)", info))
        if not prices:
            continue
        priced += 1
        price = prices[-1]
        if key == "hofmanns":
            info = info[price.end():].strip()
        title = re.split(r"\s+(?:registered\b|hilton & moss\b|£|\d{4}\s*\||view details\b)", info, maxsplit=1, flags=re.I)[0]
        if not matches_text(car, title[:90]) or re.search(r"\b(?:sold|reserved|deposit taken)\b", info, re.I):
            continue
        miles = re.search(r"\b([\d,]+)\s*miles\b", info, re.I)
        year = re.search(r"^(?:19|20)\d{2}\b|registered in \d{4}|\b\d{4}\s*\|", info, re.I)
        image = re.search(r"""<img\b[^>]*?\s(?:data-)?src=["']([^"']+)""", body, re.I)
        photo = urljoin(url, html.unescape(image[1])) if image else ""
        rows[link] = make_listing(key, parts.path.rstrip("/").split("/")[-1], link,
            title[:120], digits(price[1]), description=info, year=year_of(year[0]) if year else None,
            mileage=round(digits(miles[1]) * 1.609344) if miles else None,
            image=photo if photo.startswith("https://") else None, country="GB", seller=name, currency="GBP")
    if not seen or not priced:
        if not re.search(r"no (?:cars|vehicles) (?:found|available|in stock)", plain(page), re.I):
            raise LayoutError(f"{name}: no priced stock cards recognised")
    return SearchResult(list(rows.values()), complete=False)
