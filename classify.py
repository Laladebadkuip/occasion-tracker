"""Recognise which generation / engine / version a listing is, before it reaches the page.

Lotus Elise has hand-tuned rules (explicit tags, known versions, power, then year).
Other cars fall back to the generation year ranges in static/presets.json.
Each listing gets: series, engine, group, group_label (all may be None when unknown).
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


def _explicit_series(t):
    # Match the first tag, including European spellings. "S 1.8" is a trim + displacement.
    match = re.search(
        r"\b(?:s|s[eé]ries?|mk|mark)[\s._-]*(iii|ii|i|[123])\b(?![.,]\d)"
        r"|\belise[\s_-]+(iii|ii|i)\b", t)
    if not match:
        return None
    tag = match.group(1) or match.group(2)
    return "S" + (str(len(tag)) if tag.startswith("i") else tag)


def _s2_variant(t, hp):
    # A 111S existed in both generations. Power alone could also mean an S1 Sport 160.
    return bool(re.search(r"\b(?:111|135)[ -]?r\b", t) or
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


def classify_elise(title, version, year, power, photo=None):
    t = f" {title or ''} {version or ''} ".lower()
    hp = horsepower(power, version, title)
    t = re.sub(r"\b(111|135)[ -]([rs])\b", r"\1\2", t)

    tag = _explicit_series(t)
    variant = _s2_variant(t, hp)
    series = tag or ("S2" if variant else None)
    if not series:
        if _has(t, "type 49", "sport 135", "sport 160", "millennium", "50th", "anniversary"):
            series = "S1"
        elif _has(t, "111r", "111 r ", "sport 190", "type 25", "type 72", "135r", "135 r "):
            series = "S2"
        elif _has(t, "sport 220", "sport220", "sport 240", "cup 250", "cup250", "cup 260", "sprint", " 1.6", "final edition"):
            series = "S3"
    if not series and year:
        # S1 production ended in 2000; nearly every car first registered in 2001 or later is an S2.
        if year <= 2000:
            series = "S1"
        elif year <= 2010:
            series = "S2"
        else:
            series = "S3"
    # hard limits that override any tag or version hint
    if series == "S1" and year and year >= 2001 and tag != "S1":
        series = "S2"
    if series == "S1" and year and year >= 2002:
        series = "S2"
    if series == "S2" and year and year >= 2012 and not tag:
        series = "S3"
    if series in ("S2", "S3") and year and year <= 1999 and not (tag or variant):
        series = "S1"

    # Only use a photo to resolve uncertain years, never to undo strong model evidence.
    if (photo in ("S1", "S2", "S3") and not (tag or variant)
            and not (photo == "S1" and year and year >= 2002)):
        series = photo

    engine = group = None
    if series == "S1":
        engine = "rover"
        if _has(t, "type 49", "millennium", "50th", "anniversary"):
            group = "s1-ed"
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
    return {"series": series, "engine": engine, "group": group, "group_label": GROUP_LABEL.get(group)}


def _preset(make, model):
    key = f"{make}|{model}".lower()
    for k, v in PRESETS.items():
        if k.lower() == key:
            return v
    return None


def is_elise(make, model):
    return (make or "").lower() == "lotus" and (model or "").lower() == "elise"


def needs_photo_check(listing):
    """True when only the year/power decided S1 vs S2, i.e. the ad text has no series tag."""
    t = f" {listing.get('title') or ''} {listing.get('version') or ''} ".lower()
    if _s2_variant(t, horsepower(listing.get("power"), listing.get("version"), listing.get("title"))):
        return False
    return bool(listing.get("image")) and not _explicit_series(t) and \
        classify_elise(listing.get("title"), listing.get("version"), listing.get("year"), listing.get("power"))["series"] in ("S1", "S2")


def classify(make, model, listing, photo=None):
    """Return {series, engine, group, group_label} for a listing row (dict)."""
    title, version, year = listing.get("title"), listing.get("version"), listing.get("year")
    if (make or "").lower() == "lotus" and (model or "").lower() == "elise":
        return classify_elise(title, version, year, listing.get("power"), photo)
    out = {"series": None, "engine": None, "group": None, "group_label": None}
    p = _preset(make, model)
    if p and year:
        # first matching generation wins, so overlapping years go to the older one only if no newer start fits
        gens = sorted(p.get("generations", []), key=lambda g: g["years"][0], reverse=True)
        for g in gens:
            if g["years"][0] <= year <= g["years"][1]:
                out["series"] = g["key"]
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
