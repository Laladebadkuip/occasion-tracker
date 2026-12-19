"""Normalize advertised exterior colors and estimate some missing colors from photos."""
import colorsys
import http.client
import io
import ipaddress
import queue
import re
import socket
import threading
import time
import unicodedata
from collections import Counter
from urllib.parse import urljoin, urlsplit

COLORS = {
    "Black": "black zwart schwarz schwarze schwarzer schwarzes schwarzem schwarzen noir noire nero negra negro",
    "White": "white wit weiss weisse weisser weisses weissem weissen blanc blanche bianco blanca blanco",
    "Silver": "silver zilver zilvergrijs zilvergrijze silber silbergrau argent argente argentee argento plata",
    "Gray": "gray grey grijs grijze grau graue grauer graues grauem grauen gris grise grigio graphit graphite anthracite antraciet anthrazit",
    "Blue": "blue blauw blauwe lichtblauw donkerblauw blau blaue blauer blaues blauem blauen hellblau dunkelblau bleu bleue blu azzurro azul",
    "Red": "red rood rode donkerrood rot rote roter rotes rotem roten dunkelrot rouge rosso roja rojo bordeaux burgundy maroon",
    "Green": "green groen groene donkergroen lichtgroen grun grune gruner grunes grunem grunen dunkelgrun hellgrun vert verte verde",
    "Yellow": "yellow geel gele gelb gelbe gelber gelbes gelbem gelben jaune giallo amarillo",
    "Orange": "orange oranje naranja arancione",
    "Brown": "brown bruin bruine braun braune braunes brauner marron brun brune marrone",
    "Beige": "beige cream creme ivory ivoire ivoor elfenbein avorio champagne",
    "Purple": "purple violet violette lila paars paarse aubergine viola morado",
    "Pink": "pink roze rose rosa",
    "Gold": "gold goud goldfarben dorado dore doree oro",
}
_NAMES = {name: color for color, names in COLORS.items() for name in names.split()}
_NAMES.update({
    "british racing green": "Green", "racing green": "Green", "brg": "Green",
    "storm titanium": "Gray", "norfolk mustard": "Yellow", "silver grey": "Silver",
    "silver gray": "Silver", "gris argent": "Silver", "grijs zilver": "Silver",
    "silber grau": "Silver", "gris anthracite": "Gray", "bleu nuit": "Blue",
    "rouge bordeaux": "Red",
})
_COLOR_WORD = re.compile(
    r"\b(" + "|".join(sorted(_NAMES, key=len, reverse=True)) + r")(?:metallic|metaal)?\b"
)
_FIELDS = ("exterior_color", "exterior_colour", "exteriorColor", "exteriorColour", "color", "colour",
           "kleur", "carrosseriekleur", "aussenfarbe", "außenfarbe", "couleur")
_LABEL = (r"(?:(?:exterior|body|paint) (?:colou?r|paint)|exterior|exterieur|aussenfarbe|"
          r"carrosseriekleur|lakkleur|couleur(?: (?:exterieure|carrosserie))?|kleur|farbe|colou?r)")
_INTERIOR_LABEL = r"(?:interior|interieur|innenraum|innenausstattung|trim|bekleding|sellerie)"
_FIELD_LABEL = re.compile(
    r"\b(?:(?P<interior>" + _INTERIOR_LABEL + r")(?: " + _LABEL + r")?|" + _LABEL + r")\s*[:=]\s*"
)
_PAINT_PHRASE = re.compile(
    r"\b(?:finished in|painted in|exterior (?:in|is)|bodywork (?:in|is)|"
    r"uitgevoerd in|gespoten in|carrosserie in|afgewerkt in|lackiert in|aussenfarbe (?:ist|in)|"
    r"karosserie in|peinte? en|carrosserie en|exterieur en|teinte)\s+", re.I
)
_TRIM = (r"interior|interieur|innenraum|innenausstattung|innere|trim|leather|leder|cuir|"
         r"alfantara|alcantara|upholstery|bekleding|sellerie|(?:soft[ -]?)?top|hard[ -]?top|"
         r"roof|dak|dach|verdeck|capote|toit|wheels?|velgen?|felgen?|jantes?|"
         r"seats?|stoelen?|sitz(?:e|en)?|sieges?|calipers?|pack|edition|label|line|bull")
_TRIM_AFTER = re.compile(r"^[\s-]*(?:(?:\w+[ -]){0,1})(?:" + _TRIM + r")\b")
_TRIM_BEFORE = re.compile(r"\b(?:" + _TRIM + r")[\s:=]+(?:(?:in|en|is|ist)\s+)?$")
_VALUE_END = re.compile(r"[.;|\n]|\b(?:with|met|mit|avec)\s+(?=\w)")
_WORDS_BEFORE_PAINT = 4
_HTML_TAG = re.compile(r"<[^>]*>")


def _fold(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )


def _text_colors(text):
    result = set()
    for match in _COLOR_WORD.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        if _TRIM_BEFORE.search(before) or _TRIM_AFTER.search(after):
            continue
        result.add(_NAMES[match[1]])
    return result


def _explicit_colors(text):
    if not isinstance(text, str):
        return set()
    # Preserve multiple paint colors as ambiguous, except for known paint names.
    return {_NAMES[match[1]] for match in _COLOR_WORD.finditer(_fold(text[:150]))}


def color_from_text(listing):
    """Return a single quoted or written color in English, or an empty string."""
    for field in _FIELDS:
        colors = _explicit_colors(listing.get(field))
        if colors:
            return next(iter(colors)) if len(colors) == 1 else ""

    texts = [_fold(_HTML_TAG.sub(" ", value[:10000]))
             for field in ("title", "version", "description", "listing_text")
             if isinstance((value := listing.get(field)), str)]
    stated = set()
    painted = set()
    for value in texts:
        labels = list(_FIELD_LABEL.finditer(value))
        for i, match in enumerate(labels):
            if match["interior"] is None:
                end = labels[i + 1].start() if i + 1 < len(labels) else len(value)
                candidate = _VALUE_END.split(value[match.end():min(end, match.end() + 70)], maxsplit=1)[0]
                stated.update(_text_colors(candidate))
        for match in _PAINT_PHRASE.finditer(value):
            candidate = _VALUE_END.split(value[match.end():match.end() + 70], maxsplit=1)[0]
            painted.update(_text_colors(" ".join(candidate.split()[:_WORDS_BEFORE_PAINT + 1])))
    for colors in (stated, painted):
        if colors:
            return next(iter(colors)) if len(colors) == 1 else ""

    # A bare color in a headline can describe the car. Free-form prose can
    # mention another car, a wheel or an interior, so requires a paint phrase.
    colors = set()
    for field in ("title", "version"):
        value = listing.get(field)
        if isinstance(value, str):
            headline = _fold(value[:300])
            headline = re.split(r"\b(?:with|met|mit|avec|interior|interieur|innenausstattung)\b", headline,
                                maxsplit=1)[0]
            headline = re.sub(r"\ballon white\b", "", headline)
            colors.update(_text_colors(headline))
    return next(iter(colors)) if len(colors) == 1 else ""


PHOTO_LIMIT = 16
PHOTO_SECONDS = 12
PHOTO_BYTES = 750_000
PHOTO_RETRY = 14 * 86400
_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP", "AVIF")
_HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*\Z", re.I)


def _public_photo_target(url, resolve=None):
    if not isinstance(url, str) or len(url) > 3000 or re.search(r"[\s\\\x00-\x1f]", url):
        raise ValueError("Invalid photo URL")
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443) or not _HOSTNAME.fullmatch(host)):
        raise ValueError("Photo URL must have a public HTTPS hostname")
    records = (resolve or socket.getaddrinfo)(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    addresses = {record[4][0] for record in records}
    if not addresses or any(not ipaddress.IPv4Address(address).is_global
                            or ipaddress.IPv4Address(address).is_multicast for address in addresses):
        raise ValueError("Non-public photo host")
    path = parts.path or "/"
    return host, sorted(addresses)[0], path + ("?" + parts.query if parts.query else "")


def _download_photo(url, deadline):
    for _ in range(3):
        host, address, path = _public_photo_target(url)
        timeout = min(2.5, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError("Photo request expired")
        with _PhotoConnection(host, address, timeout) as connection:
            connection.request("GET", path, headers={
                "Accept": "image/jpeg,image/png,image/webp,image/avif",
                "User-Agent": "Mozilla/5.0",
            })
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                url = urljoin(url, response.getheader("Location"))
                continue
            if (response.status != 200 or not response.getheader("Content-Type", "").lower().startswith("image/")
                    or response.length is not None and response.length > PHOTO_BYTES):
                return b""
            data = bytearray()
            while len(data) <= PHOTO_BYTES and time.monotonic() < deadline:
                chunk = response.read1(min(64_000, PHOTO_BYTES + 1 - len(data)))
                if not chunk:
                    return bytes(data)
                data.extend(chunk)
            return b""
    return b""


class _PhotoConnection(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout):
        super().__init__(host, timeout=timeout)
        self._address = address

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def connect(self):
        # Pin the TCP connection to the validated address, while TLS and the
        # Host header still use the original hostname.
        self._create_connection = lambda _address, timeout, source: socket.create_connection(
            (self._address, 443), timeout, source
        )
        super().connect()


_RING = ((1, 0), (.71, .71), (0, 1), (-.71, .71),
         (-1, 0), (-.71, -.71), (0, -1), (.71, -.71))


def _find_wheels(image):
    """Find a pair of contrasting rims surrounded by dark tires."""
    width, height = image.size
    gray = image.convert("L").load()
    wheels = []
    for radius in range(max(5, round(.055 * height)), round(.15 * height) + 1, 2):
        for y in range(round(.49 * height), min(height - radius - 1, round(.92 * height)), 3):
            for x in range(max(radius + 1, round(.1 * width)), min(width - radius - 1, round(.9 * width)), 3):
                edge = [gray[x + round(dx * radius), y + round(dy * radius)] for dx, dy in _RING]
                dark = sum(value < 80 for value in edge)
                if dark < 6:
                    continue
                rim = [gray[x + round(dx * radius * .53), y + round(dy * radius * .53)] for dx, dy in _RING]
                contrast = sum(bright - dark >= 24 for bright, dark in zip(rim, edge))
                if contrast >= 5:
                    wheels.append((dark + contrast, x, y, radius))
    ranked = sorted(wheels, reverse=True)[:100]
    pairs = []
    for i, (score, x, y, radius) in enumerate(ranked):
        for other, x2, y2, radius2 in ranked[i + 1:]:
            apart = abs(x - x2)
            if (.29 * width <= apart <= .78 * width and abs(y - y2) <= .16 * height
                    and .58 <= radius / radius2 <= 1.72 and apart >= 4 * min(radius, radius2)):
                pairs.append((score + other, (x, y, radius), (x2, y2, radius2)))
    if pairs:
        return tuple(sorted(max(pairs)[1:]))
    return ()


def _pixel_color(rgb):
    hue, saturation, value = colorsys.rgb_to_hsv(*(channel / 255 for channel in rgb))
    if value < .11 or (value < .23 and saturation < .26):
        return "Black"
    if saturation < .15:
        return "White" if value > .77 else "Gray"
    angle = hue * 360
    if angle < 14 or angle >= 346:
        return "Red" if saturation >= .36 else "Pink"
    if angle < 43:
        return "Orange" if value >= .58 else "Brown"
    if angle < 69:
        return "Yellow" if saturation >= .34 else "Beige"
    if angle < 169:
        return "Green"
    if angle < 259:
        return "Blue"
    if angle < 311:
        return "Purple"
    return "Pink"


def _color_in_photo(data):
    from PIL import Image, ImageOps

    try:
        original = Image.open(io.BytesIO(data), formats=_IMAGE_FORMATS)
    except Image.DecompressionBombError:
        return ""
    with original:
        width, height = original.size
        if width * height > 6_000_000 or not 1.15 <= width / height <= 2.55 or width < 140:
            return ""
        if original.format == "JPEG":
            original.draft("RGB", (384, 256))
        image = ImageOps.exif_transpose(original)
        image.thumbnail((192, 128))
        if image.width < image.height:
            return ""
        image = image.convert("RGB")

    wheels = _find_wheels(image)
    if not wheels:
        return ""
    (x1, y1, r1), (x2, y2, r2) = wheels
    pixels = image.load()
    # Sample the panels between and above the two wheel centers. Require the
    # same color across the panels and a different color around the image.
    patches = []
    for part in range(4):
        patch = []
        for column in range(6):
            relative = .14 + .72 * (part * 6 + column) / 23
            x = round(x1 + (x2 - x1) * relative)
            y = y1 + (y2 - y1) * relative
            radius = r1 + (r2 - r1) * relative
            for height in (1.05, 1.25, 1.45, 1.65):
                patch.append(_pixel_color(pixels[x, max(0, round(y - radius * height))]))
        patches.append(Counter(patch))
    color, count = sum(patches, Counter()).most_common(1)[0]
    neutral = color in ("White", "Gray", "Black")
    if count < (77 if neutral else 64) or sum(patch[color] >= 13 for patch in patches) < 3:
        return ""
    border = [_pixel_color(pixels[x, y])
              for x in range(3, image.width - 2, 5) for y in range(3, image.height - 2, 5)
              if y < .18 * image.height or x < .07 * image.width or x > .93 * image.width]
    return color if border and border.count(color) / len(border) < (.20 if neutral else .28) else ""


def _estimate_photo(url, deadline):
    result = queue.Queue(maxsize=1)

    def estimate():
        try:
            data = _download_photo(url, deadline)
            result.put(_color_in_photo(data) if data else "")
        except (OSError, ValueError, http.client.HTTPException, ImportError):
            result.put("")

    # Bound the refresh even when DNS or a slow response blocks inside the OS.
    threading.Thread(target=estimate, daemon=True).start()
    try:
        return result.get(timeout=max(0, deadline - time.monotonic()))
    except queue.Empty:
        return ""


def refresh_photos(con, cid):
    """Try uncached listing photos within a fixed request, time and size budget."""
    now = time.time()
    deadline = time.monotonic() + PHOTO_SECONDS
    rows = con.execute("""SELECT id, image, color_checked FROM listings
        WHERE car_id = ? AND active = 1 AND COALESCE(color, '') = '' AND image LIKE 'https://%'
        AND (color_checked IS NULL OR color_checked < ?)
        ORDER BY color_checked IS NOT NULL, first_seen DESC, id LIMIT ?""",
                       (cid, now - PHOTO_RETRY, PHOTO_LIMIT)).fetchall()
    checked = []
    for listing_id, image, previous_check in rows:
        if time.monotonic() >= deadline:
            break
        color = _estimate_photo(image, min(deadline, time.monotonic() + 3))
        checked.append((color or None, int(bool(color)), now, cid, listing_id, image, previous_check))
    con.executemany("""UPDATE listings SET color = ?, color_estimated = ?, color_checked = ?
        WHERE car_id = ? AND id = ? AND image = ? AND active = 1 AND color_checked IS ?
        AND COALESCE(color, '') = ''""", checked)
    con.commit()
