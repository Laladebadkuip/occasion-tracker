"""Read series evidence from the advertised Elise or Exige, never photos or related listings."""
import http.client
from concurrent.futures import ThreadPoolExecutor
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
from sources import carandclassic
from sources.base import UA


def _ad_fields(soup, source, structured=None):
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
                           '[itemprop="description"]:not(meta), #vehicle-description, .vehicle-description, '
                           '.car-description, [data-testid="vehicle-description"], .advert-description, '
                           '.listing-description, [data-testid="seller-description"], #vehicleDescription')
    if desc:
        for br in desc.find_all("br"):
            br.replace_with("\n")
        yield desc.get_text(" ").strip(), False
    elif source == "seller":
        heading = soup.find(string=re.compile(r"^\s*Mot du vendeur\s*/\s*Description\s*$", re.I))
        if heading:
            for block in heading.parent.find_next_siblings(limit=10):
                if block.name not in ("p", "div") or block.find(["h2", "h3", "article", "nav"]):
                    break
                yield block.get_text(" ", strip=True), False
    products = []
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
            if item.get("@type") in ("WebPage", "ItemPage") and isinstance(item.get("mainEntity"), dict):
                item = item["mainEntity"]
            types = item.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if isinstance(types, list) and any(t in types for t in ("Car", "Vehicle", "Product")):
                products.append((int("Car" in types or "Vehicle" in types), item))
    if products:
        # A generic Product (e.g. dealer merchandise) can precede the actual vehicle.
        item = max(products, key=lambda entry: entry[0])[1]
        if structured is not None:
            structured.update(item)
        for key in ("name", "model", "vehicleConfiguration", "description"):
            value = item.get(key)
            if isinstance(value, str):
                yield value, key != "description"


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


_MANUFACTURER = ("manufacturer colour", "manufacturer color", "manufacturer's colour", "fabriekskleur",
                 "exterior brand colour", "exterior brand color", "paint name", "kleur fabrikant",
                 "farbe laut hersteller", "herstellerfarbbezeichnung", "teinte constructeur",
                 "kleurbeschrijving van fabrikant", "oorspronkelijke kleur", "farbe (hersteller)",
                 "herstellerfarbe", "couleur constructeur", "colore originale")
_PAINT = _MANUFACTURER + (
    "exterior colour", "exterior color", "body colour", "body color", "paint colour", "paint color",
    "carrosseriekleur", "kleur exterieur", "buitenkleur", "lakkleur", "aussenfarbe", "lackfarbe",
    "couleur extérieure", "couleur exterieure", "couleur carrosserie", "couleur de carrosserie",
    "carrosserie kleur", "exterieurkleur", "exterieur kleur", "lak", "lackierung", "karosseriefarbe",
    "couleur de la carrosserie", "coloris extérieur", "teinte extérieure", "colore carrozzeria",
    "colore della carrozzeria", "color de la carrocería", "colore esterno", "color exterior",
    "exterior", "colour", "color", "kleur", "farbe", "couleur", "colore",
    "kolor", "cor", "cor exterior", "culoare", "farve", "färg", "szín", "színe", "farba", "barva", "värv", "värvus",
    "spalva", "цвят")
_POWER = ("power", "engine power", "horsepower", "vermogen kw (pk)", "vermogen", "leistung",
          "motorleistung", "puissance réelle", "puissance", "potenza")


def _detail_values(soup):
    """Read paired fields in definition lists, tables and single-row spec lists."""
    values = {}
    for node in soup.find_all(string=True):
        if len(node) > 110 or node.parent.name not in ("dt", "td", "th", "div", "span", "b", "strong", "li", "label", "p"):
            continue
        line = " ".join(node.split())
        name, _, inline = line.partition(":")
        key = name.rstrip().casefold()
        if node.parent.name == "li" and key not in _PAINT:
            # Some comparison portals use a single text node for both fields.
            for field in _PAINT:
                if key.startswith(field + " ") and not re.match(
                        r"(?:int[eé]rieur|intern[io]|interior|innen|bekleding)", key[len(field)+1:]):
                    key, inline = field, key[len(field)+1:]
                    break
        if key not in _PAINT + _POWER or key in values:
            continue
        label = node.parent
        if label.find_parent(["aside", "nav", "footer"]):
            continue
        # A generic Colour label in a separate interior table is not body paint.
        if key in ("colour", "color", "kleur", "farbe", "couleur", "colore"):
            section = label.find_parent(["section", "fieldset", "table"])
            heading = section.find(["legend", "caption", "h2", "h3", "h4"]) if section else None
            if heading and re.fullmatch(r"(interior|interieur|intérieur|innenraum|interni|upholstery|bekleding)",
                                        heading.get_text(" ", strip=True), re.I):
                continue
        if inline.strip():
            value = inline.strip()
        elif label.name == "li":
            value = " ".join(label.stripped_strings)[len(node.strip()):].strip(" :")
        else:
            value = ""
            # Labels are frequently wrapped in a span inside a dt, th or td.
            if label.parent.name in ("dt", "th", "td") and label.parent.get_text(strip=True) == label.get_text(strip=True):
                label = label.parent
            elif label.parent.name in ("div", "span", "p") and label.parent.get_text(strip=True) == label.get_text(strip=True):
                # Cards often wrap the label separately from the value.
                if label.parent.find_next_sibling() and not label.find_next_sibling():
                    label = label.parent
            for sibling in label.next_siblings:
                if getattr(sibling, "name", None) in ("dt", "th", "tr", "li"):
                    break
                value = (sibling.get_text(" ", strip=True) if sibling.name else str(sibling)).strip(" :\n\t")
                if value:
                    break
        if 0 < len(value) <= 70 and (key in _POWER or exterior.explicit_paint(value) or exterior.mixed_paint(value)):
            values[key] = value
    return values


def _paint_evidence(soup, data, structured, fields, source):
    """Read only the advertised vehicle, from most specific to least specific."""
    vehicle = {}
    if source in ("autoscout24", "seller"):
        script = soup.select_one("script#__NEXT_DATA__")
        if script:
            try:
                details = json.loads(script.string or "")["props"]["pageProps"]["listingDetails"]
                if isinstance(details["vehicle"], dict):
                    vehicle = details["vehicle"]
            except (ValueError, TypeError, KeyError, RecursionError):
                pass
    direct = exterior.SELLER if source == "seller" else exterior.DETAIL
    # Schema.org PropertyValue lists carry localized names. Only inspect
    # properties of the primary vehicle and require a complete matching label.
    properties = structured.get("additionalProperty") or []
    if isinstance(properties, dict):
        properties = [properties]
    if isinstance(properties, list):
        for prop in properties:
            if isinstance(prop, dict) and isinstance(prop.get("name"), str):
                key = prop["name"].casefold().strip(" :")
                if key in _PAINT and prop.get("value"):
                    data.setdefault(key, prop["value"])
    values = [data.get(k) for k in _MANUFACTURER]
    values += [vehicle.get("bodyColorOriginal"), structured.get("manufacturerColor")]
    values += [data.get(k) for k in _PAINT[len(_MANUFACTURER):]]
    values += [vehicle.get("bodyColor"), vehicle.get("bodyColorRaw")]
    values += [structured.get(k) for k in ("exteriorColor", "exteriorColour", "bodyColor", "bodyColour",
                                          "exterior_color", "exterior_colour", "color", "colour")]
    for tag in soup.select('[itemprop="color"], [itemprop="exteriorColor"], [itemprop="bodyColor"]'):
        scope = tag.find_parent(attrs={"itemscope": True})
        if scope and not re.search(r"/(?:Vehicle|Car|Product)$", scope.get("itemtype", "")):
            continue
        if not tag.find_parent(["article", "li"]) or scope:
            values.append(tag.get("content") or tag.get_text(" ", strip=True))
    # A seller can give a precise paint name while portals disagree on the
    # generic category (e.g. New Aluminium listed as both Gris and Red).
    named = {exterior.named_paint(t) for t, headline in fields if not headline}
    named.discard("")
    for value in values:
        if paint := exterior.explicit_paint(value):
            if len(named) == 1 and not exterior.named_paint(value):
                return named.pop(), direct
            return paint, direct
        if exterior.mixed_paint(value):
            return "", direct
    # Examine each field separately. Joining meta text and the seller's notes
    # lets an unrelated headline change the meaning of the last paint phrase.
    paints = {exterior.color_from_text({"description": text}) for text, headline in fields if not headline}
    paints.discard("")
    if len(paints) == 1:
        return paints.pop(), exterior.SELLER if source == "seller" else exterior.DESCRIPTION
    if paints or any(values) or source == "carandclassic":
        return "", 0
    title = " ".join(t for t, headline in fields if headline)
    color = exterior.color_from_text({"title": title})
    return color, exterior.TITLE if color else 0


def _engine_power(item):
    engine = item.get("vehicleEngine")
    if isinstance(engine, list):
        engine = engine[0] if engine else None
    power = engine.get("enginePower") if isinstance(engine, dict) else None
    if isinstance(power, dict):
        unit = power.get("unitText") or power.get("unitCode") or ""
        unit = "kW" if unit == "KWT" else unit
        return f"{power.get('value')} {unit}"
    return power if isinstance(power, str) else ""


def page_hint(page, source, evidence=None):
    """Keep only model markers and normalized specifications."""
    soup = BeautifulSoup(page, "html.parser")
    for extra in soup.select('aside, nav, footer, [data-testid="similar-listings"], '
                             '.related-listings, .related-vehicles, .recommended-cars, '
                             '.similar-cars, .related-products, [itemtype$="/ItemList"]'):
        extra.decompose()
    signals = set(_specs(soup, source))
    structured = {}
    fields = list(_ad_fields(soup, source, structured))
    name = " ".join(t for t, headline in fields if headline)
    if evidence is not None:
        data = _detail_values(soup)
        description = " ".join(t for t, _ in fields)
        explicit = " ".join(data.get(k, "") for k in _POWER)
        evidence.update(vehicle_specs.advertised(description, name))
        evidence.update(vehicle_specs.advertised(_engine_power(structured)))
        evidence.update(vehicle_specs.advertised(explicit))
        # Car & Classic often places its colour below the description and
        # above a gallery of other adverts. Keep those boundaries intact.
        local = carandclassic.parse_detail_paint(page) if source == "carandclassic" else None
        if source == "carandclassic":
            data = {key: value for key, value in data.items() if key in _POWER}
        color, rank = _paint_evidence(soup, data, structured, fields, source)
        if local and local[1] >= rank:
            color, rank = local
        if rank and rank >= evidence.get("color_rank", 0):
            evidence.update(color=color, color_rank=rank)
    if re.search(r"\bexige\b", name, re.I) and not re.search(r"\belise\b", name, re.I):
        # Descriptions compare the car with other versions. Only the headline names this one.
        return ", ".join(sorted(signals.union(*(classify.exige_names(t) for t, headline in fields if headline))))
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
    if not mod or not getattr(mod, "DETAILS", True):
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
    "www.auto-selection.com": r"/voiture-occasion/lotus/(?:elise|exige)/[a-z0-9-]+-\d+/?$",
    "www.autolina.ch": r"/auto/lotus-(?:elise|exige)/\d+/?$",
    "www.classic-trader.com": r"/[a-z]{2}/[^?#]*/lotus/(?:elise|exige)/",
    "www.nederlandmobiel.nl": r"/tweedehands-auto/lotus/(?:elise|exige)",
    "autokopen.nl": r"/auto/detail/lotus-(?:elise|exige)",
    "www.marktplaats.nl": r"/v/auto-s/lotus/",
    "www.autoscout24.ch": r"/(?:de|en|fr|it)/d/lotus-(?:elise|exige)-",
    "carmarket.ch": r"/[a-z]{2}/fahrzeug/lotus-(?:elise|exige)-",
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
    """Revisit advertised paint even for cars with full search-result data."""
    now = time.time()
    car = con.execute("SELECT make, model FROM cars WHERE id=?", (cid,)).fetchone()
    exige = bool(car) and classify.is_exige(car["make"], car["model"])
    # Read the page of a past auction result once. It no longer changes.
    rows = con.execute("""SELECT * FROM listings WHERE car_id=? AND (active=1 OR auction=1 AND specs_checked IS NULL) AND (
        ((year IS NULL OR year<=2001) AND (series_checked IS NULL OR series_checked<?))
        OR specs_checked IS NULL OR specs_checked<?)
        ORDER BY specs_checked, (color_rank>0 AND COALESCE(color,'')='') DESC,
                 (COALESCE(power,'')='' AND detail_bhp IS NULL) DESC,
                 color_estimated DESC, COALESCE(color,'')='' DESC, color_rank, first_seen DESC""",
                       (cid, now - 86400, now - 7*86400)).fetchall()
    hosts = {}
    for row in rows:
        url, source = row["url"], row["source"]
        if source == "mobilede" and row["id"].startswith("autouncle:"):
            source = "autouncle"
        if not url or not _allowed(source, url):
            continue
        needs_specs = not row["specs_checked"] or row["specs_checked"] < now - 7*86400
        if not needs_specs and classify.series_tags(f"{row['title']} {row['version']}") & {"S2", "S3"}:
            continue
        hosts.setdefault(urlsplit(url).netloc, []).append((dict(row), source))
    if not hosts:
        return
    # Share the budget across hosts. One sequential batch per listing host.
    # Allow a longer first pass after migration. Keep the regular hourly
    # budget small, and give each site at most one request at a time.
    backfill = sum(r["specs_checked"] is None for r in rows) > 120
    deadline = time.monotonic() + (420 if backfill else 90)
    batches = {host: [] for host in hosts}
    budget = 500 if backfill else 90
    for i in range(180 if backfill else 35):
        for host, candidates in hosts.items():
            if budget and i < len(candidates):
                batches[host].append(candidates[i])
                budget -= 1

    def check(batch):
        updates = []
        for row, source in batch:
            if time.monotonic() >= deadline:
                break
            if updates:
                time.sleep(getattr(sources.SOURCES.get(source), "CRAWL_DELAY", 1))
            evidence = {}
            try:
                hint = fetch_hint(row["url"], source, evidence)
            except _FETCH_ERRORS as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403, 429, 503):
                    break
                hint = ""
            if not classify.series_tags(hint) and row["series_hint"]:
                previous = row["series_hint"]
                hint = previous if hint in previous else f"{previous} {hint}"
            if row["year"] and row["year"] > 2001 and not exige:
                hint = row["series_hint"]
            rank = evidence.get("color_rank", 0)
            paint = evidence.get("color") if rank >= row["color_rank"] else None
            updates.append((hint, now, now, evidence.get("detail_bhp"), evidence.get("drive"),
                            evidence.get("skip_estimate", 0), paint, rank if paint is not None else None,
                            int(rank == exterior.TITLE) if paint is not None else None, cid, row["id"], row["url"]))
        return updates

    with ThreadPoolExecutor(max_workers=8) as pool:
        updates = [item for group in pool.map(check, sorted(batches.values(), key=len, reverse=True))
                   for item in group]
    con.executemany("""UPDATE listings SET series_hint=?, series_checked=?, specs_checked=?,
                    detail_bhp=COALESCE(?,detail_bhp), drive=COALESCE(?,drive),
                    skip_estimate=MAX(skip_estimate,?), color=COALESCE(?,color),
                    color_rank=COALESCE(?,color_rank), color_estimated=COALESCE(?,color_estimated)
                    WHERE car_id=? AND id=? AND url=?""", updates)
    con.commit()
    print(f"Checked specifications on {len(updates)} ads, accepted {sum(bool(u[6]) for u in updates)} paint readings")
