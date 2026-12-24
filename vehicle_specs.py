"""Extract advertised specifications locally, keeping factory estimates separate."""
import re

from classify import exige_text, is_exige, series_tags

_POWER = re.compile(r"\b(\d{1,4}(?:[.,]\d+)?)\s*(bhp|hp|ps|pk|cv|ch|pferde|kw)\b", re.I)


def _power(text):
    # A dual rating often rounds the kW figure. Prefer the stated horsepower.
    ratings = {}
    for match in _POWER.finditer(text):
        value = float(match[1].replace(",", "."))
        unit = match[2].lower()
        if unit == "kw":
            value *= 1.34102209
        elif unit not in ("hp", "bhp"):
            value *= 0.98632007
        # Exclude fiscal horsepower (e.g. French "9 CV") and zero placeholders.
        if value >= 20:
            ratings.setdefault(unit, set()).add(round(value))
    values = set().union(*ratings.values())
    # Many European feeds label metric PS as "hp" alongside an explicit kW figure.
    if "kw" in ratings and "hp" in ratings and len(ratings["kw"]) == len(ratings["hp"]) == 1:
        kw_bhp, hp = next(iter(ratings["kw"])), next(iter(ratings["hp"]))
        if abs(kw_bhp - hp * 0.98632007) <= 2:
            return kw_bhp
    if values and max(values) - min(values) > 2:
        return None
    for unit in ("bhp", "ps", "pk", "cv", "ch", "pferde", "kw", "hp"):
        if unit in ratings:
            return next(iter(ratings[unit])) if len(ratings[unit]) == 1 else None
    return 0  # No usable rating. None means conflicting ratings.


def _drive(text):
    found = set()
    for code, pattern in (
        ("LHD", r"l[. -]?h[. -]?d|left[ -]*(?:hand[ -]*)?drive|linkslenker|links[ -]?gestuurd|"
                r"links[ -]?stuur|stuur(?:wiel)?:? (?:aan de )?(?:links|linkerkant)|"
                r"(?:volant|conduite) (?:à |a )?gauche|guida (?:a )?(?:sinistra|sx)|volante a la izquierda"),
        ("RHD", r"r[. -]?h[. -]?d|right[ -]*(?:hand[ -]*)?drive|rechtslenker|rechts[ -]?gestuurd|"
                r"rechts[ -]?stuur|stuur(?:wiel)?:? (?:aan de )?(?:rechts|rechterkant)|"
                r"(?:volant|conduite) (?:à |a )?droite|guida (?:a )?(?:destra|dx)|volante a la derecha"),
    ):
        for match in re.finditer(r"\b(?:" + pattern + r")\b", text):
            if not re.search(r"\b(?:not|no|geen|niet|kein|pas de|non) (?:a )?$", text[:match.start()]):
                found.add(code)
    return found.pop() if len(found) == 1 else ""


def _modified(text, exige=False):
    """An Exige part on an Elise is a modification. An Exige's own name is not."""
    return re.search(r"\b(?:honda|k20\w*|k24\w*|swap\w*|audi|turbo\w*|tuned|tuning|"
                 r"komo[ -]?tec|remap\w*|stage [123]|modified|duratec" + ("" if exige else "|exige") + r")\b", text)


def advertised(description, title=""):
    """Keep only evidence, never descriptions or seller contact details."""
    if not isinstance(description, str) or not description:
        return {}
    text = " ".join(re.sub(r"<[^>]*>", " ", description[:12000]).lower().split())
    out = {}
    power = _power(text)
    if power:
        out["detail_bhp"] = power
    if power is None or _modified(text, re.search(r"\bexige\b", title, re.I) and not re.search(r"\belise\b", title, re.I)):
        out["skip_estimate"] = True
    drive = _drive(text)
    if drive:
        out["drive"] = drive
    return out


# Lotus model history and Final Edition specifications:
# https://www.lotuscars.com/en-BE/lotus-story/road-cars/elise
# https://www.lotusdriversguide.com/Press/Lotus-Elise-and-Exige-Final-Editions-Technical-Specifications.pdf
# https://www.ultimatecarpage.com/spec/284/Lotus-Elise-S1-111s.html
# https://www.pistonheads.com/news/ph-buying-guides/lotus-elise-s3--ph-used-buying-guide/44760
# https://www.lotusdriversguide.com/Genealogy/Elise.php
# https://elise.ch/ressources/LotusEliseS1-ServiceManual.pdf (Introduction, Sport 135)
# https://www.evo.co.uk/lotus/elise/15927/lotus-elise-s2-buying-guide
# https://www.111racers.com/lotus-elise-s2-type-23/
# https://www.111racers.com/lotus-elise-s2-type-49/
# https://elises.co.uk/models/s2/72/index.html
# https://lotusproactive.wordpress.com/2013/07/15/elise-s-club-racer/
def _elise_power(listing, name, description):
    make = (listing.get("make") or "").lower()
    model = (listing.get("model") or "").lower()
    if make not in ("", "lotus") or (model and model != "elise"):
        return None
    if re.search(r"\b(?:opel|speedster|vx220|vauxhall|europa|evora)\b", name):
        return None
    if not model and not re.search(r"\belise\b", name):
        return None
    if _modified(name + " " + description):
        return None
    tags = series_tags(name)
    series = str(listing.get("series") or "").upper()
    # An S1 known only from its year can still be a 111S or Sport, so it narrows nothing here.
    if series and not (series == "S1" and listing.get("series_estimated")):
        tags.add(series)
    if len(tags) > 1:
        return None
    series = next(iter(tags), "")
    year = str(listing.get("year") or "")
    year = int(year) if re.fullmatch(r"\d{4}", year) else 0

    if re.search(r"\b(?:elise)?sport[ -]?135\b", name):
        if series in ("", "S1") and (1998 <= year <= 2000 or (series and not year)):
            return 135
        if series == "S2" and (not year or year >= 2002):
            return 133
        return None
    if series == "S1" and (year > 2001 or re.search(r"\b(?:111[ -]?r|sc|toyota|1zz|2zz|1zr|1[.,]6[il]?)\b", name)):
        return None
    if re.search(r"\b(?:sport[ -]?240|240[ -]?sport)\b", name):
        return 240
    if re.search(r"\b(?:cup[ -]?250|250[ -]?cup)\b", name):
        return 245 if "final edition" in name else 243
    if re.search(r"\b(?:cup[ -]?260|260[ -]?cup)\b", name):
        return 250
    if re.search(r"\b(?:(?:sport|sprint|cup)[ -]?220|220[ -]?(?:sport|sprint|cup)|sc)\b", name):
        return 217
    if series == "S3" and re.search(r"\b(?:s3|elise|1[.,]8i?) 220\b(?!\s*(?:km|mi|mph|nm))", name):
        return 217
    if re.search(r"\b(?:supercharg\w*|kompressor)\b", name + " " + description):
        return None
    if re.search(r"\b(?:111[ -]?r|elise r|s2 r|1[.,]8i?(?:[ -]16v)? r|2zz(?:-?ge)?)\b", name):
        return 189
    if re.search(r"\b(?:111[ -]?s|vvc)\b", name):
        if year and year < 1999:
            return None
        if series == "S1" or (not series and 1999 <= year <= 2000):
            return 143
        if (series == "S2" and (not year or year >= 2002)) or (not series and 2002 <= year <= 2006):
            return 156
        return None
    if re.search(r"\b(?:1[.,]6[il]?|1zz(?:-?fe)?|1zr(?:-?fae)?)\b", name):
        return 134
    if re.search(r"\b(?:elise|s[23]) s\b(?![ -]?[123]\b(?![.,]))", name):
        if series == "S2" or 2006 <= year <= 2009:
            return 134
        if series == "S3" or 2012 <= year <= 2016:
            return 217
    if series == "S3" and 2011 <= year <= 2012 and re.search(r"\b(?:club racer|cr)\b", name):
        return 134
    if re.search(r"\b(?:sport\w*|cup\w*|135r?|160|190|sprint)\b", name):
        return None
    if series == "S2" and (not year or 2002 <= year <= 2005) and re.search(r"\btype ?(?:23|49|72)\b", name):
        return 120
    # "111" also denotes the chassis. It cannot establish the S2 VVC trim.
    if series == "S1" or (not series and 1996 <= year <= 2000):
        name = re.sub(r"\btyp(?:e)? 111\b", "111", name)
        if re.search(r"\btyp(?:e)? ?\d+\b", name):
            return None
        if series or re.search(r"\b(?:111|1[.,]8i?[ -]16v 120)\b", name):
            return 118
    if series == "S2" and year == 2001:
        return 120
    if re.search(r"\b(?:111|type)\b", name):
        return None
    if 1996 <= year <= 1997 and not series:
        return 118
    if series == "S2" and re.search(r"\b(?:rover|k[ -]?series)\b", name):
        return 120


# Lotus Exige factory ratings in bhp:
# https://www.lotusdriversguide.com/Genealogy/Exige.php
# https://en.wikipedia.org/wiki/Lotus_Exige
# https://www.evo.co.uk/lotus/exige/6226/lotus-exige-s2-buying-guide
# https://wiki.seloc.org/a/Models_-_Exige_V6
_EXIGE_POWER = {"ex1-std": 177, "ex1-190": 190, "ex2-na": 189, "ex2-s": 218, "ex2-240": 240, "ex3-s": 345, "ex3-350": 345,
                "ex3-380": 375, "ex3-410": 410}
_EXIGE_NAMES = (
    (r"\b(?:scura|stealth|rgb|matte black|(?:cup|sport|s) 260|260 cup)\b", 257), (r"\b(?:cup 255|255 cup)\b", 252),
    (r"\b(?:240 ?r|cup 240|240 cup)\b", 243), (r"\b(?:british gt|sprint)\b", 218), (r"\b(?:cup 360|360 cup)\b", 355),
    (r"\b(?:cup 380|380 cup)\b", 375), (r"\b(?:cup 430|430 cup)\b.*\bfinal edition\b", 430),
    (r"\b(?:cup 430|430 cup)\b", 424), (r"\bcup r\b", 361), (r"\bv6 cup\b", 345), (r"\b390\b", 397), (r"\b420\b", 420),
)


def _exige_power(listing, name, description):
    if _modified(name + " " + description, exige=True):
        return None
    group = listing.get("group") or ""
    if group in _EXIGE_POWER:
        return _EXIGE_POWER[group]
    if group.endswith(("-cup", "-ed", "-final")):
        name = exige_text(name)
        return next((bhp for pattern, bhp in _EXIGE_NAMES if re.search(pattern, name)), None)


def believable(listing, bhp):
    """Drop a figure far below any factory Exige, such as the 141 kW that PistonHeads shows as bhp."""
    if bhp and is_exige(listing.get("make"), listing.get("model")):
        return bhp if bhp >= (300 if listing.get("series") == "S3" else 170) else None
    return bhp


def specs(listing: dict) -> dict:
    """Read seller values first. Neither price nor location implies steering side."""
    def field(key):
        return " ".join(str(listing.get(key) or "").lower().split())

    title, version, hint, description = map(field, ("title", "version", "series_hint", "description"))
    name = " ".join(filter(None, (title, version, hint)))
    drive = _drive(" ".join((field("drive"), field("steering"), name, description)))
    for text in (field("power"), version, title, description):
        bhp = _power(text)
        if bhp and not believable(listing, bhp):
            continue
        if bhp != 0:
            return {"bhp": bhp, "bhp_estimated": False, "drive": drive}
    estimate = _exige_power if is_exige(listing.get("make"), listing.get("model")) else _elise_power
    bhp = estimate(listing, name, description)
    return {"bhp": bhp, "bhp_estimated": bhp is not None, "drive": drive}
