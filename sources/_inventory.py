"""Helpers for public stock pages, with one request per inventory."""
import re
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .base import BlockedError, FetchError, LayoutError, SearchResult, digits, matches_text


def public_text(url, name):
    """Normal GET. Some feeds serve valid RSS only with the default Accept header."""
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            text = response.read(8_000_001)
            if len(text) > 8_000_000:
                raise LayoutError(f"{name} returned an unexpectedly large page")
            text = text.decode("utf-8-sig", "replace")
    except urllib.error.HTTPError as error:
        exc = BlockedError if error.code in (401, 403, 429, 503) else FetchError
        raise exc(f"{name} returned HTTP {error.code}") from error
    except OSError as error:
        raise FetchError(f"Could not reach {name} ({type(error).__name__})") from error
    if re.search(r"verify you are human|<title>\s*(just a moment|access denied)|captcha challenge", text[:8000], re.I):
        raise BlockedError(f"Blocked by {name}")
    return text


def text(card, selector=None):
    if selector:
        card = card.select_one(selector)
    return " ".join(card.stripped_strings).strip() if card else ""


def euro(label):
    match = re.search(r"(?:€\s*([\d. ]+)|([\d. ]+)\s*€)", label.replace("\xa0", " ").replace("\u202f", " "))
    return digits(match[1] or match[2]) if match else None


def link(node, base, prefix):
    if not node or not node.get("href"):
        return ""
    parsed = urlsplit(urljoin(base, node["href"]))
    if parsed.scheme != "https" or parsed.netloc != urlsplit(base).netloc or not parsed.path.startswith(prefix):
        return ""
    return parsed._replace(query="", fragment="").geturl()


def photo(card, base):
    img = card.select_one("img[src]")
    if img and img["src"]:
        src = urljoin(base, img["src"])
        if urlsplit(src).scheme == "https":
            return src
    return None


def lotus_inventory(car, countries, country, name, url, selector, parse, gone=None):
    """Read only the Elise or Exige stock list. Never retire unseen cars on a partial scan.

    `url` has a {model} placeholder and parse(card, model) receives the same slug. With `gone`, an Exige
    page without any card still for sale is an empty result.
    """
    model = (car.get("model") or "").lower()
    if country not in countries or car["make"].lower() != "lotus" or model not in ("elise", "exige"):
        return SearchResult()
    soup = BeautifulSoup(public_text(url.format(model=model), name), "html.parser")
    rows, cards = {}, soup.select(selector)
    for card in cards:
        row = parse(card, model)
        if row and row["price"] and matches_text(car, row["title"]):
            rows[row["id"]] = row
    if (not rows and not re.search(r"\b(?:0 annonces?|aucune annonce|no cars available)\b", text(soup), re.I)
            and not (model == "exige" and gone and all(map(gone, cards)))):
        raise LayoutError(f"{name}: no priced {model.title()} adverts recognised")
    return SearchResult(list(rows.values()), complete=False)
