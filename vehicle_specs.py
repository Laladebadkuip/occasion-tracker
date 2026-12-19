"""Extract advertised specifications locally, keeping factory estimates separate."""
import re

from classify import series_tags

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


def _modified(text):
    return re.search(r"\b(?:honda|k20\w*|k24\w*|swap\w*|audi|turbo\w*|tuned|tuning|"
                 r"komo[ -]?tec|remap\w*|stage [123]|modified|duratec|exige)\b", text)


def advertised(description):
    """Keep only evidence, never descriptions or seller contact details."""
    if not isinstance(description, str) or not description:
        return {}
    text = " ".join(re.sub(r"<[^>]*>", " ", description[:12000]).lower().split())
    out = {}
    power = _power(text)
    if power:
        out["detail_bhp"] = power
    if power is None or _modified(text):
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
def _elise_power(listing, name, description):
    make = (listing.get("make") or "").lower()
    model = (listing.get("model") or "").lower()
    if make not in ("", "lotus") or (model and model != "elise"):
        return None
    if not model and not re.search(r"\belise\b", name):
        return None
    if _modified(name + " " + description):
        return None
    tags = series_tags(name)
    if listing.get("series"):
        tags.add(listing["series"].upper())
    if len(tags) > 1:
        return None
    series = next(iter(tags), "")
    year = str(listing.get("year") or "")
    year = int(year) if re.fullmatch(r"\d{4}", year) else 0

    if series == "S1" and (year > 2001 or re.search(r"\b(?:111[ -]?r|sc|toyota|1zz|2zz|1zr|1[.,]6)\b", name)):
        return None
    if re.search(r"\b(?:sport[ -]?240|240[ -]?sport)\b", name):
        return 240
    if re.search(r"\b(?:cup[ -]?250|250[ -]?cup)\b", name):
        return 245 if "final edition" in name else 243
    if re.search(r"\b(?:cup[ -]?260|260[ -]?cup)\b", name):
        return 250
    if re.search(r"\b(?:(?:sport|sprint|cup)[ -]?220|220[ -]?(?:sport|sprint|cup)|sc)\b", name):
        return 217
    if re.search(r"\b(?:supercharg\w*|kompressor)\b", name + " " + description):
        return None
    if re.search(r"\b(?:111[ -]?r|elise r|s2 r|2zz(?:-?ge)?)\b", name):
        return 189
    if re.search(r"\b(?:111[ -]?s|vvc)\b", name):
        if year and year < 1999:
            return None
        if series == "S1" or (not series and 1999 <= year <= 2000):
            return 143
        if (series == "S2" and (not year or year >= 2002)) or (not series and 2002 <= year <= 2006):
            return 156
        return None
    if re.search(r"\b(?:1[.,]6l?|1zz(?:-?fe)?|1zr(?:-?fae)?)\b", name):
        return 134
    if re.search(r"\b(?:elise|s[23]) s\b(?![ -]?[123]\b(?![.,]))", name):
        if series == "S2" or 2006 <= year <= 2009:
            return 134
        if series == "S3" or 2012 <= year <= 2016:
            return 217
    if re.search(r"\b(?:sport\w*|cup\w*|135r?|160|190|111|type|sprint)\b", name):
        return None
    if series == "S1" or (1996 <= year <= 1997 and not series):
        return 118
    if series == "S2" and (year == 2001 or re.search(r"\b(?:rover|k[ -]?series)\b", name)):
        return 120


def specs(listing: dict) -> dict:
    """Read seller values first. Neither price nor location implies steering side."""
    def field(key):
        return " ".join(str(listing.get(key) or "").lower().split())

    title, version, hint, description = map(field, ("title", "version", "series_hint", "description"))
    name = " ".join(filter(None, (title, version, hint)))
    drive = _drive(" ".join((field("drive"), field("steering"), name, description)))
    for text in (field("power"), version, title, description):
        bhp = _power(text)
        if bhp != 0:
            return {"bhp": bhp, "bhp_estimated": False, "drive": drive}
    bhp = _elise_power(listing, name, description)
    return {"bhp": bhp, "bhp_estimated": bhp is not None, "drive": drive}
