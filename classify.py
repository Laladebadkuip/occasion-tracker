"""Recognise which generation / engine / version a listing is, before it reaches the page.

A Lotus Elise without other evidence and built 1996-1999 is estimated as S1: S2 did not exist yet.
The three Lotus Exige generations never overlapped, so there the build year is a good estimate.
Other cars fall back to the generation year ranges in static/presets.json.
Each listing gets: series, engine, group, group_label (all may be None when unknown)
and series_estimated (True when the series comes from the build year alone).
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    with open(os.path.join(HERE, "static", "presets.json"), encoding="utf-8") as f:
        PRESETS = json.load(f)
except Exception:
    PRESETS = {}

HP_RE = re.compile(r"(\d{2,3})\s*(?:hp|ps|pk|ch|cv|bhp|pferde)\b", re.I)
KW_RE = re.compile(r"(\d{2,3})\s*kw\b", re.I)


def horsepower(*texts):
    blob = " ".join(t for t in texts if t)
    m = HP_RE.search(blob)
    if m:
        return int(m.group(1))
    m = KW_RE.search(blob)
    if m:
        return round(int(m.group(1)) * 1.36)
    return None


def _has(text, *words):
    return any(w in text for w in words)


_TAG = re.compile(
    r"(?:\b(?:s(?!i\b)|s[eé]ries?|mk|mark|generation|generatie|génération)[\s._–-]*(iii|ii|i|[123]|one|two|three)"
    r"|\belise[\s._–-]*(iii|ii|i|s[123]|[23](?!\s*(?:dr|doors?|portes?|türer)))"
    r"|\b(first|second|third|eerste|tweede|derde|1st|2nd|3rd|1ère|2ème|3ème|[123][aª°.]?)"
    r"[\s-]+(?:series?|série|generation|generatie|génération|baureihe))\b(?![.,]\d)", re.I)
_NUMBERS = {"i": "1", "one": "1", "first": "1", "eerste": "1",
            "ii": "2", "two": "2", "second": "2", "tweede": "2",
            "iii": "3", "three": "3", "third": "3", "derde": "3"}


def _series_matches(text):
    for m in _TAG.finditer(text.lower()):
        token = m[1] or m[3] or m[2].removeprefix("s")
        yield "S" + _NUMBERS.get(token, token[0]), m


def series_tags(text):
    """Keep all tags so an earlier S1 mention cannot hide S2. Ignore 'S 1.8'."""
    return {tag for tag, _ in _series_matches(text)}


def description_tags(text):
    """Ignore parts upgrades and other stock in the seller's free-form description."""
    tags = set()
    text = text.lower()
    for tag, match in _series_matches(text):
        before, after = text[:match.start()], text[match.end():]
        if re.match(r"[\s-]+(?:bilstein|suspension|dampers?|shocks?|wheels?|parts?|seats?|brakes?)\b", after):
            continue
        if (match[2] or re.search(r"\belise[\s,(.-]*$", before[-40:])
                or re.match(r"\s+(?:lotus\s+)?elise\b", after) or not before.strip()
                or re.search(r"\b(?:this is|it is|this|my|a|an|een|deze|une|una|eine)\s+$", before[-24:])):
            tags.add(tag)
    return tags


def _s2_variant(t, hp):
    # A 111S existed in both generations. Power alone could also mean an S1 Sport 160.
    return bool(re.search(r"\b(?:111|135)[ -]?r\b|\belise\s+(?:sc|r)\b|\b(?:1zz|2zz)(?:-?ge|-?fe)?\b", t) or
                (re.search(r"\b111[ -]?s\b", t) and hp and 155 <= hp <= 162))


# group key -> label, per series (order = display order)
GROUPS = {
    "S1": [("s1-std", "Standard 1.8"), ("s1-111s", "111S / VVC"), ("s1-sport", "Sport 135 / 160"),
           ("s1-ed", "Special editions")],
    "S2": [("s2-rover", "Rover 1.8"), ("s2-rover-111s", "Rover 111S"), ("s2-rover-ed", "Rover specials"),
           ("s2-toy-s", "Toyota S (1ZZ)"), ("s2-toy-r", "Toyota 111R / R"), ("s2-toy-sc", "Toyota SC"),
           ("s2-other", "Other / modified")],
    "S3": [("s3-16", "1.6"), ("s3-s", "S / Sport 220 / Sprint"), ("s3-cup", "Cup 250 / 260"),
           ("s3-club", "Club Racer"), ("s3-final", "Sport 240 / Final Edition"), ("s3-other", "Other")],
}
EXIGE_GROUPS = {
    "S1": [("ex1-std", "Standard 177"), ("ex1-190", "190 upgrade"), ("ex1-other", "Other")],
    "S2": [("ex2-na", "Standard 192"), ("ex2-s", "S (220)"), ("ex2-240", "S 240 / Performance Pack"),
           ("ex2-cup", "Cup / S 260"), ("ex2-ed", "240R / special editions"), ("ex2-other", "Other")],
    "S3": [("ex3-s", "S V6"), ("ex3-350", "Sport 350"), ("ex3-380", "Sport 380"), ("ex3-410", "Sport 410"),
           ("ex3-cup", "Cup / Cup R"), ("ex3-final", "Final Edition 390 / 420"), ("ex3-other", "Other")],
}
GROUP_LABEL = {k: v for table in (GROUPS, EXIGE_GROUPS) for groups in table.values() for k, v in groups}


def classify_elise(title, version, year, power, detail=""):
    t = f" {title or ''} {version or ''} {detail or ''} ".lower()
    hp = horsepower(power, version, title)
    t = re.sub(r"\b(111|135)[ -]([rs])\b", r"\1\2", t)

    tags = series_tags(t)
    variant = _s2_variant(t, hp)
    series = None
    estimated = False
    if "S3" in tags:
        series = "S3"
    elif "S2" in tags:
        series = "S2"
    elif _has(t, "sport 220", "sport220", "sport 240", "cup 250", "cup250", "cup 260", " 1.6", "final edition") \
            or ("sprint" in t and "S1" not in tags):  # A sprint is also a kind of race, long before the S3.
        series = "S3"
    elif ("S1" in tags and variant and year and 1996 <= year <= 2000
          and not _s2_variant(t, None) and re.search(r"\b(?:MK1|Sport 160)\b", detail or "", re.I)):
        # A seller-identified Mk1 111S or S1 Sport 160 outweighs the power heuristic.
        series = "S1"
    elif "S1" in tags and variant:
        # A conflicting variant may be a modification or a bad category.
        series = None
    elif variant or _has(t, "type 25", "type 72"):
        series = "S2" if not year or year < 2012 else "S3"
    elif "S1" in tags and (not year or year <= 2001):
        series = "S1"
    elif year and year >= 2001:
        series, estimated = "S2" if year <= 2010 else "S3", True
    # Also covers an S1 tag that conflicts with a variant: no later series existed yet.
    if series is None and year and 1996 <= year <= 1999:
        series, estimated = "S1", True

    engine = group = None
    if series == "S1":
        engine = "rover"
        if _has(t, "type 49", "millennium", "50th", "anniversary"):
            group = "s1-ed"
        elif "111s" in t and "sport 160" not in t:
            group = "s1-111s"
        elif _has(t, "sport 135", "sport 160") or (hp and hp >= 150) or (hp and 130 <= hp <= 138):
            group = "s1-sport"
        elif _has(t, "111s", "111 s ", "vvc") or (hp and 140 <= hp <= 149):
            group = "s1-111s"
        else:
            group = "s1-std"
    elif series == "S2":
        strong_toy = _has(t, "111r", "111 r ", "toyota", "1zz", "2zz", " sc ", "supercharg", "kompressor") or (hp and hp >= 185 and "sport 190" not in t)
        strong_rov = _has(t, "rover", "k-series", "k series", "vvc", "111s", "111 s ", "135r", "sport 190", "type 25", "type 72")
        if strong_toy and strong_rov:
            engine = "toyota" if (hp and hp >= 185) or _has(t, "111r", "toyota", "2zz", "1zz") else "rover"
        elif strong_toy or strong_rov:
            engine = "toyota" if strong_toy else "rover"
        elif hp and 128 <= hp <= 137 and not (year and year <= 2003):
            engine = "toyota"
        elif hp and (115 <= hp <= 125 or 150 <= hp <= 162):
            engine = "rover"
        elif year and year >= 2007 or _has(t, " elise s ", " elise r "):
            engine = "toyota"
        elif year and year <= 2003:
            engine = "rover"
        if engine == "toyota":
            engine = "toyota"
            if hp and hp > 235:
                group = "s2-other"   # heavily modified / engine swap
            elif _has(t, " sc ", "supercharg", "kompressor") or (hp and hp >= 210):
                group = "s2-toy-sc"
            elif _has(t, "111r", "111 r ", " elise r ", " r ") or (hp and hp >= 185):
                group = "s2-toy-r"
            else:
                group = "s2-toy-s"
        elif engine == "rover":
            if _has(t, "sport 190", "type 25", "type 72", "135r", "135 r ", "sport 135"):
                group = "s2-rover-ed"
            elif _has(t, "111s", "111 s ", "vvc") or (hp and 150 <= hp <= 162):
                group = "s2-rover-111s"
            else:
                group = "s2-rover"
        else:
            group = "s2-other"
    elif series == "S3":
        engine = "toyota"
        if _has(t, "sport 240", "sport240", "final edition"):
            group = "s3-final"
        elif _has(t, "cup 250", "cup250", "250 cup", "cup 260", "cup260") or (hp and hp >= 240):
            group = "s3-cup"
        elif _has(t, "club racer"):
            group = "s3-club"
        elif _has(t, "sport 220", "sport220", "sprint", "220") or (hp and 210 <= hp <= 225) \
                or (" elise s " in t and not (hp and hp < 150)):
            group = "s3-s"
        elif _has(t, " 1.6", "1zr") or (hp and 130 <= hp <= 140):
            group = "s3-16"
        else:
            group = "s3-other"
    return {"series": series, "series_estimated": estimated, "engine": engine, "group": group,
            "group_label": GROUP_LABEL.get(group)}


# Names that belong to one Exige generation.
_EXIGE_SERIES = {
    "S1": re.compile(r"\brover\b|\bk[ -]?series\b|\bvhpd\b"),
    "S2": re.compile(r"\b2zz|\b240 ?r\b|\bcup (?:190|240|255|260)\b|\b(?:190|240|255|260) cup\b"
                     r"|\b(?:s|sport) (?:22[01]|240|260)\b|\bscura\b|\bbritish gt\b|\btype 72\b"),
    "S3": re.compile(r"\bv6\b|\b3[.,]5[il]?\b|\b(?:s|sport|cup|race) (?:3[568]0|390|4[123]0)\b"
                     r"|\b(?:3[568]0|390|4[123]0) (?:sport|cup)\b|\blf1\b"),
}
# Neither the Michelin Cup 2 tyre, a part named after the Cup, nor "S 2 owners" says anything about the version.
_EXIGE_NOISE = re.compile(
    r"\b(?:pilot sport|seats|wheels|sedili|sièges?|jantes?|gomme|pneus?|pneumatici|felgen|stoelen|velgen) cup(?: ?2)?\b"
    r"|\bcup[ -]?(?:2\b|(?:pack|kit|tyre|tire|reifen|banden|seat|sitz|stoel|wheel|felge|velg|aero|wing|spoiler|splitter|"
    r"fahrwerk|auspuff|style|look|spec)\w*)"
    r"|\b[123][ -]?(?:owner|previous|former|eigena|propri|main|hand|halter|besitzer|dr\b|door|deurs|türer|porte|puerta)\w*")
_EXIGE_CUP = re.compile(r"\bcup\b")
_EXIGE_PACK = re.compile(r"\bperformance[ -]?(?:pa[ck]|touring)\w*|\bs performance\b|\bpp\b")
_EXIGE_S = re.compile(r"(?<!['’])\bs\b(?! ?(?:[123]\b(?![.,]\d)|\d{3}\b))")
_EXIGE_EDITION = re.compile(r"\b(?:240 ?r|british gt|sprint|type 72|scura|stealth|rgb|matte black|club racer|final edition)\b")
_ENGINE_SWAP = re.compile(r"\bhonda\b|\bk2[04]\w*|\bswap")
_SUPERCHARGED = re.compile(r"\bsupercharg|\bkompressor|\bcompress|\bvolumetrico")
_TUNED = re.compile(r"\bkomo[ -]?tec|\bkt ?\d{3}\b|\bex ?4\d\d\b|\bjubu\b|\bupgrade|\bstage [123]\b")
_RATING = re.compile(r"(\d{2,3})\s*(bhp|hp|ps|pk|ch|cv|hk|kw)\b", re.I)


def exige_text(*parts):
    """One spelling for 'Cup260', 'S240', '350ch' and 'V6S'."""
    t = " ".join(" ".join(p for p in parts if p).lower().split())
    t = re.sub(r"\bv6s\b", "v6 s", t)
    t = re.sub(r"(\d{3})(?=(?:bhp|hp|ps|pk|ch|cv|hk|kw)\b)", r"\1 ", t)
    t = re.sub(r"\b(sport|cup|race|s)[ -]?(\d{3})\b", r"\1 \2", t)
    t = re.sub(r"\b(\d{3})(sport|cup)\b", r"\1 \2", t)
    return _EXIGE_NOISE.sub(",", t)


def exige_names(headline):
    """The version markers in a seller's headline, to keep instead of the headline itself."""
    t = exige_text(headline)
    names = [m[0] for p in (*_EXIGE_SERIES.values(), _EXIGE_CUP, _EXIGE_PACK, _EXIGE_EDITION, _ENGINE_SWAP, _SUPERCHARGED,
                            _TUNED, re.compile(r"\bcup r\b|\bs 350\b|\b(?:3[568]0|390|4[123]0)\b(?! ?(?:km|nm|kg))"))
             for m in p.finditer(t)]
    if _EXIGE_S.search(t):
        names.append("exige s")
    return set(names) | {tag.lower() for tag in series_tags(t)}


def _exige_ps(*texts):
    """Metric horsepower, the unit of most ads and of the badges."""
    ratings = [(int(m[1]), m[2].lower()) for m in _RATING.finditer(" ".join(t for t in texts if t))]
    value, unit = next((r for r in ratings if r[1] != "kw"), ratings[0] if ratings else (0, ""))
    # Every Exige has at least 177 bhp. PistonHeads shows some kW figures (141) as bhp.
    if unit == "kw" or value < 170:
        return round(value * 1.36)
    return round(value * 1.014) if unit == "bhp" else value


def _badge(t, *numbers):
    return any(re.search(rf"(?<![\d.,]){n}\b(?![.,]\d| ?(?:km|nm|kg|miles?|eur|€|clutch))", t) for n in numbers)


def _exige_s1(t, year, ps):
    if _ENGINE_SWAP.search(t) or ps > 205:
        return "ex1-other"
    if ps >= 186 or _badge(t, 190, 192):
        return "ex1-190"
    return "ex1-std" if ps else "ex1-other"


def _exige_s2(t, year, ps):
    # The 240 and 260 versions arrived with model year 2008. Earlier cars have a kit.
    late = not year or year >= 2007
    if _ENGINE_SWAP.search(t):
        return "ex2-other"
    if _EXIGE_CUP.search(t):
        return "ex2-cup" if late or not _badge(t, 260) else "ex2-other"
    if _EXIGE_EDITION.search(t):
        return "ex2-ed"
    if late and re.search(r"\b(?:s|sport) 260\b", t):
        return "ex2-cup"
    if late and (_EXIGE_PACK.search(t) or re.search(r"\b(?:s|sport) 240\b", t)):
        return "ex2-240"
    supercharged = _SUPERCHARGED.search(t)
    if _EXIGE_S.search(t) or re.search(r"\bs 22[01]\b", t) or (supercharged and year >= 2006):
        return "ex2-240" if late and 236 <= ps <= 250 else "ex2-s"
    if supercharged:
        return "ex2-other"
    if 175 <= ps <= 212 or (not ps and 2004 <= year <= 2005):
        return "ex2-na"
    if 214 <= ps <= 228 and (not year or year >= 2006):
        return "ex2-s"
    if late and 236 <= ps <= 250:
        return "ex2-240"
    if late and 251 <= ps <= 264:
        return "ex2-cup"
    return "ex2-other"


def _exige_s3(t, year, ps):
    since = lambda first: not year or year >= first
    if _EXIGE_CUP.search(t) or re.search(r"\brace 380\b", t):
        return "ex3-cup"
    if since(2020) and _badge(t, 390, 420):
        return "ex3-final"
    if since(2018) and _badge(t, 410):
        return "ex3-410"
    if since(2016) and _badge(t, 380):
        return "ex3-380"
    if "final edition" in t:
        return "ex3-final"
    # Leparking files later cars under its LF1 label too.
    if re.search(r"\blf1\b|\bvictory\b", t) and not (year >= 2016 and re.search(r"\bsport 350\b|\b350 sport\b", t)):
        return "ex3-s"
    if since(2015) and re.search(r"\bsport 350\b|\b350 sport\b", t):
        return "ex3-350"
    if (_EXIGE_S.search(t) or re.search(r"\bs 350\b|\bclub racer\b", t)) and (not year or year <= 2016):
        return "ex3-s"
    if year >= 2016 and _badge(t, 350):
        return "ex3-350"
    # Komo-Tec kits turn an S or Sport 350 into a 430 or 460, so their power names no version.
    if not year or _TUNED.search(t):
        return "ex3-other"
    if 344 <= ps <= 352:
        return "ex3-s" if year <= 2015 else "ex3-350"
    if (2015 <= year <= 2017 and 353 <= ps <= 368) or (year >= 2017 and 428 <= ps <= 432) or (year >= 2021 and 433 <= ps <= 438):
        return "ex3-cup"
    if year >= 2016 and 373 <= ps <= 383:
        return "ex3-380"
    if year >= 2021 and (395 <= ps <= 404 or 418 <= ps <= 427):
        return "ex3-final"
    if year >= 2018 and 405 <= ps <= 417:
        return "ex3-410"
    return "ex3-other"


def classify_exige(title, version, year, power, detail=""):
    t = exige_text(title, version, detail)
    year = year or 0
    named = {series for series, pattern in _EXIGE_SERIES.items() if pattern.search(t)}
    tags = series_tags(t)
    series, estimated = None, False
    # A version name says more than the generation box a seller ticked.
    if len(named) == 1:
        series = named.pop()
    elif len(tags) == 1:
        series = tags.pop()
    elif year >= 2000:
        series, estimated = "S1" if year <= 2003 else "S2" if year <= 2011 else "S3", True
        if series == "S3" and re.search(r"\b1[.,]8", t):
            series = "S2"  # Registered late. Every S3 is a 3.5.
    group = None
    if series:
        find = {"S1": _exige_s1, "S2": _exige_s2, "S3": _exige_s3}[series]
        group = find(t, year, _exige_ps(power, version, title))
    return {"series": series, "series_estimated": estimated, "engine": series and ("rover" if series == "S1" else "toyota"),
            "group": group, "group_label": GROUP_LABEL.get(group)}


def _preset(make, model):
    key = f"{make}|{model}".lower()
    for k, v in PRESETS.items():
        if k.lower() == key:
            return v
    return None


def is_elise(make, model):
    return (make or "").lower() == "lotus" and (model or "").lower() == "elise"


def is_exige(make, model):
    return (make or "").lower() == "lotus" and (model or "").lower() == "exige"


def classify(make, model, listing):
    """Return {series, series_estimated, engine, group, group_label} for a listing row (dict)."""
    title, version, year = listing.get("title"), listing.get("version"), listing.get("year")
    if is_elise(make, model):
        # PistonHeads builds the title from its category, not the seller's headline.
        if listing.get("source") == "pistonheads" and series_tags(title or "") == {"S1"}:
            title = "Lotus Elise"
        return classify_elise(title, version, year, listing.get("power"), listing.get("series_hint"))
    if is_exige(make, model):
        return classify_exige(title, version, year, listing.get("power"), listing.get("series_hint"))
    out = {"series": None, "series_estimated": False, "engine": None, "group": None, "group_label": None}
    p = _preset(make, model)
    if p and year:
        # first matching generation wins, so overlapping years go to the older one only if no newer start fits
        gens = sorted(p.get("generations", []), key=lambda g: g["years"][0], reverse=True)
        for g in gens:
            if g["years"][0] <= year <= g["years"][1]:
                out.update(series=g["key"], series_estimated=True)
                break
    return out


def series_list(make, model):
    """Display order of series with their sub-groups, for the page."""
    table = GROUPS if is_elise(make, model) else EXIGE_GROUPS if is_exige(make, model) else None
    if table:
        return [{"key": s, "label": {"S1": "Series 1", "S2": "Series 2", "S3": "Series 3"}[s],
                 "groups": [{"key": k, "label": v} for k, v in table[s]]} for s in ("S1", "S2", "S3")]
    p = _preset(make, model)
    if not p:
        return []
    return [{"key": g["key"], "label": g["label"], "groups": []} for g in p.get("generations", [])]
