"""Small helpers shared by the classic-site sources (classictrader, carandclassic, classicdriver).

These sites render their result lists as plain server-side HTML with no embedded JSON, so we cut the
page into one chunk per listing (keyed on the listing link) and read each chunk's visible text.
The module name starts with "_" so the source registry skips it.
"""
import html as _html
import re

_TAG_RE = re.compile(r"<[^>]+>")
_DROP_RE = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>", re.S | re.I)
_CARD_START_RE = re.compile(r"<(article|li)\b", re.I)


def text_of(fragment):
    """HTML fragment -> visible text, one line per text node (tags become newlines)."""
    s = _DROP_RE.sub(" ", fragment)
    s = _TAG_RE.sub("\n", s)
    s = _html.unescape(s).replace("\xa0", " ").replace(" ", " ")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def chunks(page, link_re, key=lambda m: m.group("id")):
    """Yield (match, chunk_html) for every distinct listing link in page order.

    key(match) gives the listing id (default: the regex's named group "id"). A chunk runs from the start of the listing's card (the last
    <article>/<li> opened between the previous listing and this one, if any) to the start of the next card.
    """
    firsts, seen = [], set()
    for m in link_re.finditer(page):
        lid = key(m)
        if lid in seen:
            continue
        seen.add(lid)
        firsts.append(m)
    starts = []
    prev_end = 0
    for m in firsts:
        start = m.start()
        last = None
        for c in _CARD_START_RE.finditer(page, prev_end, m.start()):
            last = c.start()
        if last is not None:
            start = last
        starts.append(start)
        prev_end = m.end()
    for i, m in enumerate(firsts):
        end = starts[i + 1] if i + 1 < len(starts) else min(len(page), m.end() + 6000)
        yield m, page[starts[i]:end]


def attr_urls(fragment, host_re):
    """All image-ish URLs (src, data-src, srcset entries) in a fragment that match host_re."""
    out = []
    for m in re.finditer(r'(?:src|data-src|data-lazy|srcset|data-srcset|content)\s*=\s*"([^"]+)"', fragment):
        for part in m.group(1).split(","):
            u = _html.unescape(part.strip().split(" ")[0])
            if u.startswith("//"):
                u = "https:" + u
            if re.search(host_re, u) and u not in out:
                out.append(u)
    return out


MILES_TO_KM = 1.609344


def mileage_km(text):
    """'51.087 km' / '8,300 mi' / '59,118 miles' / '13,650 kilometres' -> km int, or None."""
    m = re.search(r"(\d{1,3}(?:[.,\s]\d{3})+|\d+)\s*(km|kilomet(?:er|re)s?|mi(?:les?)?|meilen|miglia)\b", text, re.I)
    if not m:
        return None
    n = int(re.sub(r"\D", "", m.group(1)))
    unit = m.group(2).lower()
    if unit.startswith(("km", "kilomet")):
        return n
    return int(round(n * MILES_TO_KM))


def power_hp(text):
    """'90 / 122 kW/hp' or '122 PS' or '122 hp' -> '122 hp' (or '')."""
    m = re.search(r"(\d{2,4})\s*/\s*(\d{2,4})\s*kW\s*/\s*(?:hp|pk|ps|cv|ch)", text, re.I)
    if m:
        return f"{m.group(2)} hp"
    m = re.search(r"\b(\d{2,4})\s*(?:hp|bhp|ps|pk|cv)\b", text, re.I)
    return f"{m.group(1)} hp" if m else ""
