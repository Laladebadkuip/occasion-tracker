"""Recognise which generation / engine / version a listing is, before it reaches the page.

A Lotus Elise without other evidence and built 1996-1999 is estimated as S1: S2 did not exist yet.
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
GROUP_LABEL = {k: v for groups in GROUPS.values() for k, v in groups}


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
    elif _has(t, "sport 220", "sport220", "sport 240", "cup 250", "cup250", "cup 260", "sprint", " 1.6", "final edition"):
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


def _preset(make, model):
    key = f"{make}|{model}".lower()
    for k, v in PRESETS.items():
        if k.lower() == key:
            return v
    return None


def is_elise(make, model):
    return (make or "").lower() == "lotus" and (model or "").lower() == "elise"


def classify(make, model, listing):
    """Return {series, series_estimated, engine, group, group_label} for a listing row (dict)."""
    title, version, year = listing.get("title"), listing.get("version"), listing.get("year")
    if is_elise(make, model):
        # PistonHeads builds the title from its category, not the seller's headline.
        if listing.get("source") == "pistonheads" and series_tags(title or "") == {"S1"}:
            title = "Lotus Elise"
        return classify_elise(title, version, year, listing.get("power"), listing.get("series_hint"))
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
    if (make or "").lower() == "lotus" and (model or "").lower() == "elise":
        return [{"key": s, "label": {"S1": "Series 1", "S2": "Series 2", "S3": "Series 3"}[s],
                 "groups": [{"key": k, "label": v} for k, v in GROUPS[s]]} for s in ("S1", "S2", "S3")]
    p = _preset(make, model)
    if not p:
        return []
    return [{"key": g["key"], "label": g["label"], "groups": []} for g in p.get("generations", [])]
