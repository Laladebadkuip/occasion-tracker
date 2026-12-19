"""Read series evidence from the advertised car, never photos or related listings."""
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

import classify
import exterior
import vehicle_specs
import sources
from sources.base import UA


def _ad_fields(soup, source):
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
                           '#viewad-description-text, .Description-description, .Description-module-description, '
                           '.section-description, [data-testid="description"], '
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


def _specs(soup, source):
    """Read paired labels on the detail page, not years or power in dealer boilerplate."""
    data = {}
    for label in soup.select("dt, .entity-vehicle-detail tr > td:first-child"):
        value = label.find_next_sibling("dd" if label.name == "dt" else "td")
        if value:
            data.setdefault(label.get_text(" ", strip=True).lower(), value.get_text(" ", strip=True))
    for key in ("code fabrikant", "série de fabrication", "baureihe", "manufacturer code", "model code"):
        if data.get(key, "").upper() in classify.GROUPS:
            yield data[key].upper()

    heading = soup.find("h1")
    title = heading.get_text(" ", strip=True).lower() if heading else ""
    if "elise" not in title:
        return
    power = data.get("power") or data.get("vermogen kw (pk)") or data.get("vermogen", "")
    date = data.get("first registration") or data.get("bouwjaar", "")
    if source in ("marktplaats", "twodehands"):
        desc = soup.select_one(".Description-module-description")
        if desc:
            text = desc.get_text(" ", strip=True).lower()
            built = re.search(r"\bbouwjaar:\s*([a-z]{3,4})\.?\s+(199[6-9])\b", text)
            rated = re.search(r"\bvermogen:\s*(\d{2,3}\s*kw)\b", text)
            if built and rated:
                date, power = built[0], rated[1]
    # A full pre-changeover registration date plus a matching engine rating.
    # Do not use the search-result year or a 120/160 badge by itself.
    early = re.search(r"(?:\b(?:0?[1-9]|1[012])[./-]\s*|[a-z]\.?\s+)199[6-9]$", date)
    rated = re.match(r"^(?:88|89|106|107)\s*kw\b", power, re.I)
    # For modified cars or 2000 registrations require more corroboration.
    weight = re.fullmatch(r"(\d{3})\s*kg", data.get("empty weight", ""), re.I)
    light = (weight and 680 <= int(weight[1]) <= 760
             and re.fullmatch(r"1[,. ]?796 cc", data.get("engine size", "")))
    if (early and (rated or light)) or (light and rated and re.fullmatch(r"0[1-8]/2000", date)):
        yield "S1"
    if (re.search(r"\bmillenn?ium edition\b", title)
            and re.search(r"\b0[1-6][./-]\s*2000$", date)):
        yield "S1 Millennium"
    # PistonHeads' category is useful only with corroborating seller specs.
    if source == "pistonheads" and soup.select_one('a[href$="/buy/lotus/elise-s1"]'):
        bhp = classify.horsepower(data.get("horsepower"))
        if data.get("engine") == "1.8L" and re.search(r"\b199[6-9]\b", title) and bhp in (118, 143):
            yield "S1"
        elif bhp == 160 and "2000" in title and any(
                "elise sport 160" in text.lower() for text, _ in _ad_fields(soup, source)):
            yield "S1 Sport 160"


def page_hint(page, source, evidence=None):
    """Keep only model markers, not seller descriptions or contact details."""
    soup = BeautifulSoup(page, "html.parser")
    signals = set(_specs(soup, source))
    fields = list(_ad_fields(soup, source))
    if evidence is not None:
        data = {}
        for label in soup.select("dt, .entity-vehicle-detail tr > td:first-child"):
            value = label.find_next_sibling("dd" if label.name == "dt" else "td")
            if value:
                data.setdefault(label.get_text(" ", strip=True).casefold(), value.get_text(" ", strip=True))
        description = " ".join(t for t, _ in fields)
        explicit = " ".join(data.get(k, "") for k in ("power", "horsepower", "vermogen kw (pk)",
                              "vermogen", "leistung", "puissance", "potenza"))
        evidence.update(vehicle_specs.advertised(description))
        evidence.update(vehicle_specs.advertised(explicit))
        paint = next((data[k] for k in ("exterior colour", "exterior color", "colour", "color",
                      "kleur", "carrosseriekleur", "aussenfarbe", "farbe", "couleur", "colore") if data.get(k)), "")
        color = exterior.color_from_text(dict(color=paint, description=description,
                          title=" ".join(t for t, headline in fields if headline)))
        if color:
            evidence["color"] = color
    for text, headline in fields:
        text = " ".join(text.lower().split())
        if not headline and "<" in text:
            text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
        tags = classify.series_tags(text) if headline else classify.description_tags(text)
        signals.update(tags)
        if headline and re.search(r"\belise (?:s1 )?sport 135\b", text):
            signals.add("Sport 135")
        if "S1" in tags and re.search(r"\bs1 sport 160\b", text):
            signals.add("Sport 160")
        if re.search(r"\bvvc[- ]motor\b", text):
            signals.add("VVC")
        if headline and re.search(r"\b111\s?s mk\s?1\b", text):
            signals.add("MK1")
        for match in re.finditer(r"\b(?:111[ -]?[rs]|135[ -]?r|elise (?:sc|r)|[12]zz(?:-?ge|-?fe)?)\b", text):
            if match[0].endswith("s") and not headline and not re.search(
                    r"\belise (?:s1 |s2 )?111[ -]?s\b", text):
                continue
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


# Only follow known automotive detail URL formats, never arbitrary outbound links.
_SELLERS = {
    "www.classic-trader.com": r"/[a-z]{2}/[^?#]*/lotus/elise/",
    "www.nederlandmobiel.nl": r"/tweedehands-auto/lotus/elise",
    "autokopen.nl": r"/auto/detail/lotus-elise",
    "www.marktplaats.nl": r"/v/auto-s/lotus/",
    "www.autoscout24.ch": r"/(?:de|en|fr|it)/d/lotus-elise-",
    "carmarket.ch": r"/[a-z]{2}/fahrzeug/lotus-elise-",
    "suchen.mobile.de": r"/fahrzeuge/details\.html$",
    **{f"www.autoscout24.{country}": r"/(?:aanbod|offres|angebote|offerte|offers)/"
       for country in ("nl", "de", "fr", "it", "com", "be", "at")},
}
_FETCH_ERRORS = (OSError, ValueError, RecursionError, http.client.HTTPException)


def _seller_url(url):
    parsed = urlsplit(url)
    pattern = _SELLERS.get(parsed.netloc)
    return bool(parsed.scheme == "https" and pattern and re.match(pattern, parsed.path))


def _original_ad(page, url):
    # AutoUncle embeds several other cars. Bind displayableAdvert to this exact ID.
    ad = re.search(r"/d/(\d+)\b", urlsplit(url).path)
    if not ad:
        return None
    data = page.replace(r'\"', '"')
    match = re.search(r'"car":\{"id":"' + ad[1] + r'"[^{}]{0,800}"displayableAdvert":'
                      r'\{[^{}]{0,500}?"url":"([^"]+)"', data)
    if match and _seller_url(match[1]):
        return match[1]
    return None


def _read(url, redirects=2):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    try:
        response = urllib.request.build_opener(_NoRedirect).open(req, timeout=6)
    except urllib.error.HTTPError as error:
        with error:
            target = urljoin(url, error.headers.get("Location", ""))
            if error.code in (301, 302, 303, 307, 308) and redirects and target != url and _seller_url(target):
                return _read(target, redirects - 1)
            raise
    with response:
        if response.headers.get_content_type() != "text/html":
            raise ValueError("Not a listing page")
        return response.read(3_000_000).decode("utf-8", "replace")


def fetch_hint(url, source, evidence=None):
    page = _read(url)
    hint = page_hint(page, source, evidence)
    if source == "autouncle":
        try:
            original = _original_ad(page, url)
            if original:
                seller = _read(original)
                hint = " ".join(filter(None, (hint, page_hint(seller, "seller", evidence))))
        except _FETCH_ERRORS:
            if not hint:
                raise
    return hint


def refresh_hints(con, cid):
    """Bound detail checks per scan and recheck old results even if the price is unchanged."""
    now = time.time()
    rows = con.execute("""SELECT * FROM listings WHERE car_id=? AND active=1
                          AND (year IS NULL OR year<=2001 OR (COALESCE(power,'')='' AND detail_bhp IS NULL))
                          AND (series_checked IS NULL OR series_checked<?)
                          ORDER BY series_checked, COALESCE(power,'')='' DESC, first_seen DESC""", (cid, now - 86400)).fetchall()
    deadline = time.monotonic() + 90
    blocked = set()
    updates = []
    for row in rows:
        url, source = row["url"], row["source"]
        if source == "mobilede" and row["id"].startswith("autouncle:"):
            source = "autouncle"
        if not url or not _allowed(source, url):
            continue
        host = urlsplit(url).netloc
        if time.monotonic() >= deadline:
            break
        if host in blocked:
            continue
        if row["power"] and classify.series_tags(f"{row['title']} {row['version']}") & {"S2", "S3"}:
            continue
        if updates:
            time.sleep(1)
        evidence = {}
        try:
            hint = fetch_hint(url, source, evidence)
        except _FETCH_ERRORS as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (403, 429, 503) and urlsplit(exc.url).netloc == host:
                blocked.add(host)
            hint = ""
        # A blocked or empty page is not evidence that the listing changed.
        if not classify.series_tags(hint) and row["series_hint"]:
            previous = row["series_hint"]
            hint = previous if hint in previous else f"{previous} {hint}"
        # Keep stronger structured values, and replace photo guesses with advertised paint.
        paint = evidence.get("color") if not row["color"] or row["color_estimated"] else None
        if row["year"] and row["year"] > 2001:
            hint = row["series_hint"]  # Only the original early-car checks affect series labels.
        updates.append((hint, now, evidence.get("detail_bhp"), evidence.get("drive"),
                        evidence.get("skip_estimate", 0), paint, paint, cid, row["id"]))
        if len(updates) >= 30:
            break
    con.executemany("""UPDATE listings SET series_hint=?, series_checked=?,
                    detail_bhp=COALESCE(?,detail_bhp), drive=COALESCE(?,drive),
                    skip_estimate=MAX(skip_estimate,?), color=COALESCE(?,color),
                    color_estimated=CASE WHEN ? IS NOT NULL THEN 0 ELSE color_estimated END
                    WHERE car_id=? AND id=?""", updates)
    con.commit()
