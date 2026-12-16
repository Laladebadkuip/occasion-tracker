"""Read series evidence from the advertised car, never photos or related listings."""
import http.client
import json
import re
import time
import urllib.request
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

import classify
import sources
from sources.base import UA


def _ad_fields(page, source):
    soup = BeautifulSoup(page, "html.parser")
    heading = soup.find("h1")
    if heading:
        yield heading.get_text(" ", strip=True), True
        # AutoUncle puts the original advert headline below its generic title.
        if source == "autouncle":
            sub = heading.find_next_sibling()
            if sub and sub.name in ("p", "h2"):
                yield sub.get_text(" ", strip=True), True
    for tag in soup.select('meta[property="og:title"], meta[name="description"], meta[property="og:description"]'):
        yield tag.get("content", ""), tag.get("property") == "og:title"
    desc = soup.select_one('[class*="SellerNotesSection_content"], [data-cy="sellerNotesSection"], '
                           '#viewad-description-text, .Description-description, [data-testid="description"], '
                           '[itemprop="description"]')
    if desc:
        yield desc.get_text(" ", strip=True), False
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, RecursionError):
            continue
        if isinstance(data, dict):
            data = data.get("@graph", [data])
        if not isinstance(data, list):
            continue
        # Do not descend into ItemList, breadcrumbs, dealers or other offers.
        for item in data:
            if not isinstance(item, dict):
                continue
            types = item.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if isinstance(types, list) and any(t in types for t in ("Car", "Vehicle", "Product")):
                for key in ("name", "model", "vehicleConfiguration", "description"):
                    value = item.get(key)
                    if isinstance(value, str):
                        yield value, key != "description"
                break


def page_hint(page, source):
    """Keep only model markers, not seller descriptions or contact details."""
    signals = set()
    for text, headline in _ad_fields(page, source):
        text = " ".join(text.lower().split())
        if not headline and "<" in text:
            text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
        tags = classify.series_tags(text) if headline else classify.description_tags(text)
        signals.update(tags)
        for match in re.finditer(r"\b(?:111[ -]?[rs]|135[ -]?r|elise (?:sc|r)|[12]zz(?:-?ge|-?fe)?)\b", text):
            signals.add(match.group())
    return " ".join(sorted(signals))


def _allowed(source, url):
    """Only request the source's own HTTPS pages. Ad URLs come from third parties."""
    mod = sources.SOURCES.get(source)
    if not mod:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    hosts = {urlsplit(getattr(mod, key, "")).netloc for key in ("BASE", "ORIGIN", "URL", "LIST_URL")}
    hosts.add(getattr(mod, "HOST", ""))
    if source == "autouncle":
        hosts.update(host for host, _, _ in mod.DOMAINS.values())
    return parsed.scheme == "https" and bool(parsed.netloc) and parsed.netloc in hosts


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch_hint(url, source):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=6) as response:
        if response.headers.get_content_type() != "text/html":
            return ""
        page = response.read(3_000_000).decode("utf-8", "replace")
    return page_hint(page, source)


def refresh_hints(con, cid):
    """Bound detail checks per scan and recheck old results even if the price is unchanged."""
    now = time.time()
    rows = con.execute("""SELECT * FROM listings WHERE car_id=? AND active=1
                          AND (year IS NULL OR year<=2001)
                          AND (series_checked IS NULL OR series_checked<?)
                          ORDER BY series_checked, last_seen DESC""", (cid, now - 86400)).fetchall()
    blocked = set()
    updates = []
    for row in rows:
        url, source = row["url"], row["source"]
        if not url or not _allowed(source, url):
            continue
        host = urlsplit(url).netloc
        if host in blocked or classify.series_tags(f"{row['title']} {row['version']}") & {"S2", "S3"}:
            continue
        if updates:
            time.sleep(1)
        try:
            hint = fetch_hint(url, source)
        except (OSError, ValueError, RecursionError, http.client.HTTPException):
            blocked.add(host)
            # A failed request must not erase a known S2 conflict.
            hint = row["series_hint"] or ""
        updates.append((hint, now, cid, row["id"]))
        if len(updates) >= 30:
            break
    con.executemany("UPDATE listings SET series_hint=?, series_checked=? WHERE car_id=? AND id=?", updates)
    con.commit()
