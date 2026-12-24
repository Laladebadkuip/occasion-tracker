"""Normalize advertised exterior colors and estimate some missing colors from photos."""
import colorsys
import html
import http.client
import io
import ipaddress
import queue
import re
import socket
import threading
import time
import unicodedata
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from urllib.parse import urljoin, urlsplit

# Stored with each color so a weaker signal cannot undo a seller correction.
# Zero is reserved for photo estimates and legacy observations.
TITLE, URL, DESCRIPTION, FEED, DETAIL, SELLER = range(1, 7)

COLORS = {
    "Black": "black zwart zwarte schwarz schwarze schwarzer schwarzes schwarzem schwarzen noir noire noirs noires nero nera neri nere negra negro",
    "White": "white wit witte weiss weisse weisser weisses weissem weissen blanc blanche blancs blanches bianco bianca bianchi bianche blanca blanco",
    "Silver": "silver zilver zilveren zilvergrijs zilvergrijze silber silbern silbergrau silberfarben argent argente argentee argento argentato plata plateado plateada",
    "Gray": "gray grey grijs grijze donkergrijs donkergrijze lichtgrijs lichtgrijze grau graue grauer graues grauem grauen dunkelgrau hellgrau gris grise grises grigio grigia grigi grigie grafiet graphit graphite anthracite antraciet anthrazit gunmetal",
    "Blue": "blue blauw blauwe lichtblauw lichtblauwe donkerblauw donkerblauwe sprintblauw blau blaue blauer blaues blauem blauen hellblau dunkelblau sprintblau bleu bleue bleus bleues blu azzurro azzurra azul turquoise turkoois turkis turchese turquesa",
    "Red": "red rood rode donkerrood donkerrode rot rote roter rotes rotem roten dunkelrot rouge rouges rosso rossa rossi rosse roja rojo bordeaux burgundy maroon",
    "Green": "green groen groene donkergroen donkergroene lichtgroen lichtgroene grun grune gruner grunes grunem grunen dunkelgrun hellgrun englischgrun vert verte verts vertes verde verdi",
    "Yellow": "yellow geel gele gelb gelbe gelber gelbes gelbem gelben jaune jaunes giallo gialla amarillo amarilla",
    "Orange": "orange oranje naranja arancio arancione",
    "Brown": "brown bruin bruine braun braune braunes brauner braunen braunem marron brun brune marrone castano castana",
    "Beige": "beige cream creme ivory ivoire ivoor elfenbein avorio champagne",
    "Purple": "purple violet violette lila paars paarse aubergine viola morado",
    "Pink": "pink roze rose rosa",
    "Gold": "gold goud goldfarben dorado dore doree oro",
}
_NAMES = {name: color for color, names in COLORS.items() for name in names.split()}
# Color fields of the other EU portals (pl pt ro da sv hu sk cs sl et lt bg). Several of these are ordinary words
# elsewhere ("must", "sort", "hall"), so they only count when they are the whole value of a paint field.
_LOCAL_COLORS = {name: color for color, names in {
    "Black": "czarny preto negru sort svart fekete cierna cerna crna must juoda черен черна",
    "White": "bialy branco alb hvid vit feher biela bila bela valge balta бял бяла",
    "Silver": "srebrny prateado argintiu solv ezust strieborna stribrna srebrna hobe hobedane sidabrine сребрист сребърен",
    "Gray": "szary grafitowy cinzento cinza gri gra szurke siva seda hall pilka сив тъмносив светлосив",
    "Blue": "niebieski granatowy azul albastru bla kek modra modry sinine melyna син тъмносин светлосин",
    "Red": "czerwony bordowy vermelho rosu rod piros cervena rdeca punane raudona червен бордо",
    "Green": "zielony gron zold zelena roheline zalia зелен тъмнозелен",
    "Yellow": "zolty amarelo galben gul sarga zlta zluta rumena kollane geltona жълт",
    "Orange": "pomaranczowy laranja portocaliu narancs narancssarga oranzova oranzna oranz oranzine оранжев",
    "Brown": "brazowy castanho maro brun barna hneda rjava pruun ruda кафяв",
    "Beige": "bezowy bege bej bezs bezova bez smelio бежов",
    "Purple": "fioletowy roxo mov lilla lila fialova vijolicna violetine лилав",
    "Gold": "zloty dourado auriu guld arany zlata kuldne auksine златист",
}.items() for name in names.split()}
_LOCAL_FINISH = re.compile(
    r"\b(?:metalli[ck]|metalik|metaliz\w*|metallfarve|metal|metalic|perlowy|perleffekt|matt?|lys|mork|ljus|jasny|ciemny|"
    r"escuro|claro|inchis|deschis|sotet|vilagos|svetl[aeo]|tmav[ae]|temno|hele|tume|sviesi|tamsi|металик|металлик)\b")
_LOTUS_PAINTS = {
    "azure blue": "Blue", "cobalt blue": "Blue", "ice blue": "Blue", "ice blau": "Blue",
    "laser blue": "Blue", "magnetic blue": "Blue", "nautilus blue": "Blue", "nightfall blue": "Blue",
    "ardent red": "Red", "calypso red": "Red", "magma red": "Red",
    "burnt orange": "Orange", "chrome orange": "Orange", "orange chrome": "Orange",
    "british racing green": "Green", "racing green": "Green", "krypton green": "Green",
    "scandal green": "Green", "isotope green": "Green", "motorsport green": "Green",
    "norfolk mustard": "Yellow", "solar yellow": "Yellow", "saffron yellow": "Yellow",
    "storm titanium": "Gray", "stormgrey": "Gray", "carbon grey": "Gray", "granite grey": "Gray",
    "starlight black": "Black", "motorsport black": "Black",
    "new aluminium": "Silver", "new aluminum": "Silver",
    "old english white": "White", "aspen white": "White", "monaco white": "White",
    "titanium silver": "Silver", "arctic silver": "Silver",
}
_NAMES.update(_LOTUS_PAINTS)
_NAMES.update({
    "brg": "Green", "silver grey": "Silver",
    "silver gray": "Silver", "gris argent": "Silver", "gris argente": "Silver",
    "grijs zilver": "Silver", "silber grau": "Silver", "gris anthracite": "Gray",
    "bleu nuit": "Blue", "rouge bordeaux": "Red", "titangrau": "Gray",
    "two tone": "", "two toned": "", "multi color": "", "multi colour": "",
    "multicolor": "", "multicolour": "", "bicolore": "", "zweifarbig": "",
    "mehrfarbig": "", "tweekleurig": "", "meerkleurig": "",
})


def _name_pattern(name):
    return r"[ \t-]+".join(map(re.escape, name.split()))


_METALLIC = r"metallic(?:lack)?|metallis[ea]e?|metallizzat[oa]|metalizad[oa]|metaal"
_COLOR_WORD = re.compile(
    r"\b(" + "|".join(map(_name_pattern, sorted(_NAMES, key=len, reverse=True)))
    + r")(?:" + _METALLIC + r")?\b"
)
_ALTERNATIVE = re.compile(_COLOR_WORD.pattern + r" (?:or|of|oder|ou|oppure|o) " + _COLOR_WORD.pattern)
_COLOR_JOIN = r"\s*(?:[/&]|\b(?:and|en|und|et|e|y)\b)\s*"
_FIELDS = ("bodyColorOriginal", "manufacturerColor", "manufacturerColour", "paintName",
           "exterior_brand_colour", "exterior_brand_color", "fabriekskleur", "oorspronkelijkeKleur",
           "exterior_color", "exterior_colour", "exteriorColor", "exteriorColour", "bodyColor", "bodyColour",
           "body_color", "body_colour", "paintColor", "paintColour",
           "carrosseriekleur", "lakkleur", "aussenfarbe", "außenfarbe", "carColor", "color", "colour", "kleur", "basiskleur",
           "farbe", "couleur", "colore")
_PAINT_KEYS = ("label", "value", "@value", "formatted", "text", "name", "displayName", "localizedName", "displayValue",
               "colorName", "colourName", "color", "colour")
_MANUFACTURER_PAINT_KEYS = ("manufacturerColor", "manufacturerColour", "paintName", "bodyColorOriginal")
_LABEL = (r"(?:(?:exterior|body(?:work)?|paint) (?:colou?r|paint)|exterior|exterieur|aussenfarbe|"
          r"lackfarbe|carrosseriekleur|lakkleur|couleur(?: (?:exterieure|(?:de (?:la )?)?carrosserie))?|"
          r"colore(?: (?:esterno|(?:della )?carrozzeria))?|color(?: exterior| de la carroceria)|kleur|farbe|colou?r|peinture)")
_TRIM = (r"interiors?|interieurs?|intern[oi]?|innenraum|innenausstattung|innenfarbe|innere|trim|leather|leder|cuir|pelle|"
         r"alcantara|upholstery|bekleding|sellerie|tapiceria|polster|(?:soft[ -]?)?top|hard[ -]?top|roof|dak|dach|"
         r"verdeck|capote|capota|cappotta|toit|techo|"
         r"wheels?|velgen?|felgen?|jantes?|cerchi|llantas?|seats?|stoelen?|sitz(?:e|en)?|sieges?|sedili|"
         r"calipers?|remklauwen|bremssattel|etriers?|pinze|brake pads?|pack(?:age)?|edition|line|bull|"
         r"badges?|logos?|stripes?|strips?|strepen|streifen|banda|bande|bandes|striscia|strisce|"
         r"stitching|surpiqures?|naht|nahten?|stiksels?|cuciture|costuras?|"
         r"decals?|stickers?|livery|accents?|details?|mirrors?|spiegels?|retroviseurs?|steering wheel|"
         r"door cards?|door panels?|portierpanelen?|panneaux? de portes?|armaturenbrett|cruscotto|"
         r"dashboard|roll bar|exhaust|splitter|diffuser|spoiler|wing|grilles?|covers?|couvre[ -]capote")
_TRIM_LABEL = (r"(?:" + _TRIM + r")(?: (?:" + _LABEL + r"))?|(?:" + _LABEL + r") "
               r"(?:(?:de|du|der|des|del|dei) (?:la |les )?)?(?:" + _TRIM + r")")
_FIELD_LABEL = re.compile(
    r"\b(?:(?P<trim>" + _TRIM_LABEL + r")|" + _LABEL + r")(?:\s*[:=]|\s+[-\u2013\u2014])\s*"
)
_PAINT_PHRASE = re.compile(
    r"\b(?:(?:finished|painted|repainted|resprayed|presented|offered) in|"
    r"(?:exterior|bodywork|body|paint(?:work)?) (?:in|is)|"
    r"(?:uitgevoerd|gespoten|carrosserie|afgewerkt|overgespoten) in|(?:lak)?kleur is|in de kleur|"
    r"(?:lackiert|karosserie|lackierung) in|aussenfarbe (?:ist|in)|in der farbe|"
    r"(?:re)?peint(?:e?s?) en|(?:livre[e]?|fini[e]?|carrosserie|exterieur|peinture) en|de couleur|"
    r"couleur(?: d['’]origine| exterieure)? est|dans (?:sa|cette) teinte|"
    r"presentee? dans une (?:elegante )?configuration|"
    r"(?:verniciat[oa]|riverniciat[oa]|carrozzeria) in|(?:di )?colore(?: esterno)?|"
    r"(?:pintad[oa]|carroceria|pintura) en|de color)\s+"
    r"|\b(?:peinture|finition) (?=" + _COLOR_WORD.pattern + r")"
)
_PAINT_NOUN = re.compile(
    _COLOR_WORD.pattern + r"(?:" + _COLOR_JOIN + _COLOR_WORD.pattern + r"){0,2}"
    r"(?:[ -](?:" + _METALLIC + r"))? (?:exterior|bodywork|paintwork|carrosserie|karosserie|"
    r"carrozzeria|(?:neu )?lackiert)\b"
)
_NAMED_PAINT = re.compile(r"\b(?:" + "|".join(map(_name_pattern, _LOTUS_PAINTS)) + r")\b")
_BODY_AND_TRIM = re.compile(
    r"(?:^|[.;|\n])\s*(" + _COLOR_WORD.pattern + r")\s+(?:with|met|mit|avec|con)\s+"
    r"(?:\w+\s+){0,3}(?:interior|interieur|interni|innenraum|leder|leather|cuir|pelle|bekleding)\b"
)
_PAINT_INTRO = re.compile(
    r"\b(?:teinte|farbe|kleur|colou?r|couleur|colore|in|en)\s*[:=]?\s*(?:lotus )?[\"'«“]?$"
)
_TRIM_MODIFIERS = (r"painted|forged|alloy|staggered|canvas|cloth|fabric|mohair|vinyl|stoff|sport|sports|textile|tissu|"
                   r"convertible|contrast|contrasting|carbon|pearlescent|nacree?|"
                   + _METALLIC + r"|alliage|alu|aluminium|corsa|sportiva|sportive")
_TRIM_AFTER = re.compile(r"^(?:" + _COLOR_JOIN + _COLOR_WORD.pattern + r"){0,2}[\s-]*(?:(?:"
                         + _TRIM_MODIFIERS + r")[ -]+){0,2}(?:" + _TRIM + r")\b")
_TRIM_BEFORE = re.compile(r"\b(?:" + _TRIM + r")\b(?:\s+(?:" + _TRIM_MODIFIERS
                          + r"|in|en|is|ist|are|sind|has|have|been|made|of|di|de|"
                          r"colou?r|kleur|farbe|couleur|colore|freshly|recently|newly|professionally|"
                          r"matching|fabriekskleur|factory|lotus|finished|presented|repainted|resprayed|"
                          r"lackiert|peint(?:e?s?)|verniciat[oa]|pintad[oa]|gespoten|uitgevoerd)){0,5}"
                          r"[\s:=,\u2013\u2014-]+[\"'«“]?"
                          + r"(?:" + _COLOR_WORD.pattern + _COLOR_JOIN + r"){0,2}$")
_NON_PAINT_NAMES = re.compile(r"\b(?:gold[ -]+leaf|allon[ -]+white|red[ -]+bull|black[ -]+label)\b")
_HISTORIC_PAINT = re.compile(
    r"\b(?:not|no|niet|nicht|pas|originally|previously|formerly|initially|voorheen|oorspronkelijk|"
    r"ursprunglich|vormals|anciennement|auparavant|initialement|originariamente|anteriormente)"
    r"(?: (?:finished|painted|repainted|lackiert|gespoten|uitgevoerd|peint(?:e?s?)|verniciat[oa]|"
    r"pintad[oa]))?(?: (?:in|en|lotus)){0,2}\s*[\"'«“]?$"
)
_OTHER_CAR = re.compile(
    r"\b(?:another|previous|older|ander[enr]?|vorige[nr]?|autre|altr[oa]|otr[oa]) "
    r"(?:car|one|model|lotus|elise|exige|auto|wagen|voiture|exemplaire|versione|coche)\b[^.;|\n]*$"
)
_VALUE_END = re.compile(r"[.;|\n]")
_HTML_BREAK = re.compile(r"<(?:br\b[^>]*|/(?:div|p|li|tr|dt|dd)\s*)>", re.I)
_HTML_TAG = re.compile(r"<[^>]*>")
_STROKES = str.maketrans("łøđ", "lod")  # letters that Unicode does not split into a base letter and an accent


def _fold(text):
    text = html.unescape(text)
    text = _HTML_TAG.sub(" ", _HTML_BREAK.sub("\n", text))
    text = text.replace("_", " ").replace("\u2011", "-").replace("\u2010", "-")
    folded = "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                     if not unicodedata.combining(c))
    return re.sub(r"[^\S\n]+", " ", folded)


def _other_paint_context(before):
    return _TRIM_BEFORE.search(before) or _HISTORIC_PAINT.search(before) or _OTHER_CAR.search(before)


def _text_colors(text):
    text = _NON_PAINT_NAMES.sub(" ", text)
    result = set()
    for match in _COLOR_WORD.finditer(text):
        before = text[max(0, match.start() - 100):match.start()]
        after = text[match.end():match.end() + 100]
        if _other_paint_context(before) or _TRIM_AFTER.search(after):
            continue
        result.add(_NAMES[re.sub(r"[ \t-]+", " ", match[1])])
    return result


def _explicit_colors(value, depth=0):
    if isinstance(value, str):
        value = _fold(value[:150])
        local = re.findall(r"\w+", _LOCAL_FINISH.sub(" ", value.translate(_STROKES)))
        if local and all(word in _LOCAL_COLORS for word in local):
            return {_LOCAL_COLORS[word] for word in local}, False
        return _text_colors(value), bool(_ALTERNATIVE.search(value))
    if isinstance(value, dict) and depth < 3:
        for keys in (_MANUFACTURER_PAINT_KEYS, _PAINT_KEYS):
            options = [_explicit_colors(value[key], depth + 1) for key in keys if key in value]
            colors = set().union(*(colors for colors, _ in options))
            if colors:
                return colors, any(alternatives for _, alternatives in options)
    return set(), False


def _single_color(colors):
    return next(iter(colors)) if len(colors) == 1 else ""


def explicit_paint(value):
    """Normalize a structured exterior paint value to a single color."""
    colors, _ = _explicit_colors(value)
    return _single_color(colors)


def mixed_paint(value):
    """A stated two-tone finish cannot be reduced to a single swatch."""
    colors, alternatives = _explicit_colors(value)
    return not alternatives and (len(colors) > 1 or "" in colors)


def paint_field(*records):
    """Select only explicit body paint keys, preserving multi-colour and grouped values."""
    for record in records:
        if not isinstance(record, dict):
            continue
        for key in _FIELDS:
            value = record.get(key)
            if value and _explicit_colors(value)[0]:
                return value
    return None


def _named_colors(value):
    """Include precise factory names in seller paint phrases, never a roof or trim option."""
    colors = set()
    for match in _NAMED_PAINT.finditer(value):
        before = value[max(0, match.start()-100):match.start()]
        intro = _PAINT_INTRO.search(before)
        if not (intro or before.strip(" \t\n\"'") in ("", "lotus")
                or re.search(r"\b(?:elise|exige)(?: [a-z0-9.-]{1,8}){0,3}[\s,/-]+$", before)
                or re.match(r"\s+(?:acquistat[oa]|immatricolat[oa])\b", value[match.end():])
                or re.match(r"\s+metallic\b", value[match.end():])):
            continue
        context = before[:intro.start()] if intro else before
        if _other_paint_context(before) or (intro and _other_paint_context(context)):
            continue
        candidate = _VALUE_END.split(value[match.start():match.end()+85], maxsplit=1)[0]
        candidate_colors = _text_colors(candidate)
        name = re.sub(r"[ \t-]+", " ", match[0])
        if _LOTUS_PAINTS[name] in candidate_colors:
            colors.update(candidate_colors)
    return colors


def named_paint(text):
    return _single_color(_named_colors(_fold(text[:10000]))) if isinstance(text, str) else ""


def color_from_text(listing):
    """Return a single quoted or written color in English, or an empty string."""
    needs_stated_paint = False
    for field in _FIELDS:
        colors, alternatives = _explicit_colors(listing.get(field))
        if colors:
            if len(colors) == 1 or not alternatives:
                return _single_color(colors)
            needs_stated_paint = True
            break

    texts = [_fold(value[:10000])
             for field in ("title", "version", "description", "listing_text")
             if isinstance((value := listing.get(field)), str)]
    stated = set()
    painted = set()
    for value in texts:
        labels = list(_FIELD_LABEL.finditer(value))
        for i, match in enumerate(labels):
            if match["trim"] is None:
                end = labels[i + 1].start() if i + 1 < len(labels) else len(value)
                candidate = _VALUE_END.split(value[match.end():min(end, match.end() + 100)], maxsplit=1)[0]
                stated.update(_text_colors(candidate))
        for match in _PAINT_PHRASE.finditer(value):
            before = value[max(0, match.start() - 70):match.start()]
            if _other_paint_context(before):
                continue
            candidate = _VALUE_END.split(value[match.end():match.end() + 100], maxsplit=1)[0]
            painted.update(_text_colors(candidate))
        for match in _PAINT_NOUN.finditer(value):
            before = value[max(0, match.start() - 70):match.start()]
            if not _other_paint_context(before):
                painted.update(_text_colors(match[0]))
        for match in _BODY_AND_TRIM.finditer(value):
            painted.update(_text_colors(match[1]))
        painted.update(_named_colors(value))
    for colors in (stated, painted):
        if colors:
            return _single_color(colors)
    if needs_stated_paint:
        return ""

    # A bare color in a headline can describe the car. Free-form prose can
    # mention another car, a wheel or an interior, so requires a paint phrase.
    colors = set()
    for field in ("title", "version"):
        value = listing.get(field)
        if isinstance(value, str):
            headline = _fold(value[:300])
            colors.update(_text_colors(headline))
    return _single_color(colors)


PHOTO_LIMIT = 96
PHOTO_SECONDS = 38
PHOTO_WORKERS = 8
_HOST_CONCURRENCY = 2
_HOST_SPACING = .2
PHOTO_BYTES = 750_000
PHOTO_RETRY = 14 * 86400
_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP", "AVIF")
_HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*\Z", re.I)


def _photo_parts(url):
    if not isinstance(url, str) or len(url) > 3000 or re.search(r"[\s\\\x00-\x1f]", url):
        raise ValueError("Invalid photo URL")
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443) or not _HOSTNAME.fullmatch(host)):
        raise ValueError("Photo URL must have a public HTTPS hostname")
    return parts


def _public_photo_target(url, resolve=None):
    parts = _photo_parts(url)
    host = parts.hostname
    records = (resolve or socket.getaddrinfo)(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    addresses = {record[4][0] for record in records}
    if not addresses or any(not ipaddress.IPv4Address(address).is_global
                            or ipaddress.IPv4Address(address).is_multicast for address in addresses):
        raise ValueError("Non-public photo host")
    path = parts.path or "/"
    return host, sorted(addresses)[0], path + ("?" + parts.query if parts.query else "")


class _PhotoDeferred(Exception):
    """The time budget or host policy prevented the photo request."""


class _PhotoHosts:
    def __init__(self):
        self.changed = threading.Condition()
        self.active = Counter()
        self.last = defaultdict(float)
        self.paused = set()

    @contextmanager
    def request(self, host, deadline):
        with self.changed:
            while True:
                now = time.monotonic()
                if now >= deadline or host in self.paused:
                    raise _PhotoDeferred
                if self.active[host] < _HOST_CONCURRENCY:
                    wait = self.last[host] + _HOST_SPACING - now
                    if wait <= 0:
                        break
                else:
                    wait = deadline - now
                self.changed.wait(min(wait, deadline - now))
            self.active[host] += 1
            self.last[host] = now
        try:
            yield
        finally:
            with self.changed:
                self.active[host] -= 1
                self.changed.notify_all()

    def pause(self, host):
        with self.changed:
            self.paused.add(host)
            self.changed.notify_all()


def _download_photo(url, deadline, hosts=None):
    hosts = hosts or _PhotoHosts()
    for _ in range(3):
        host = _photo_parts(url).hostname
        with hosts.request(host, deadline):
            _, address, path = _public_photo_target(url)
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
                if response.status in (429, 503):
                    hosts.pause(host)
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


def _paint_components(labels):
    """Group touching pixels with the same saturated hue."""
    height, width = len(labels), len(labels[0])
    seen = set()
    for y, row in enumerate(labels):
        for x, color in enumerate(row):
            if not color or (x, y) in seen:
                continue
            seen.add((x, y))
            component = [(x, y)]
            for a, b in component:
                for neighbor in ((a - 1, b), (a + 1, b), (a, b - 1), (a, b + 1)):
                    i, j = neighbor
                    if (0 <= i < width and 0 <= j < height and labels[j][i] == color
                            and neighbor not in seen):
                        seen.add(neighbor)
                        component.append(neighbor)
            yield color, component


def _strong_paint(image):
    """Find a broad chromatic panel framed by a windshield and dark lower trim."""
    small = image.resize((96, 64))
    width, height = small.size
    pixels = small.load()
    dark = []
    labels = []
    palette = {"Red", "Blue", "Yellow", "Orange", "Green", "Purple", "Pink"}
    for y in range(height):
        dark_row = []
        row = []
        for x in range(width):
            rgb = pixels[x, y]
            high, low = max(rgb), min(rgb)
            saturation = (high - low) / high if high else 0
            dark_row.append(high < 88 or (high < 110 and saturation < .18))
            color = _pixel_color(rgb) if high >= 60 and saturation >= .43 else ""
            if color == "Blue" and high > 190 and saturation < .60:
                color = ""
            row.append(color if color in palette else "")
        dark.append(dark_row)
        labels.append(row)

    hue_totals = Counter(color for row in labels for color in row)
    borders = (labels[:12], labels[-8:], [row[:8] + row[-8:] for row in labels])
    background = [Counter(color for row in band for color in row) for band in borders]

    def dark_fraction(left, right, top, bottom):
        return sum(sum(row[left:right]) for row in dark[top:bottom]) / ((right - left) * (bottom - top))

    matches = []
    for color, component in _paint_components(labels):
        if len(component) < 320 or len(component) < .62 * hue_totals[color]:
            continue
        if any(band[color] > .065 * sum(band.values()) for band in background):
            continue
        xs, ys = zip(*component)
        left, right, top, base = min(xs), max(xs) + 1, min(ys), max(ys) + 1
        span = right - left
        if (not 31 <= span <= 85 or not 9 <= base - top <= 31 or not 21 <= top <= 42
                or not 38 <= base <= 58 or not 68 <= left + right <= 124
                or len(component) < .42 * span * (base - top)):
            continue
        if sum(ys) / len(ys) < 30:
            continue
        inner_left, inner_right = left + span // 5, right - span // 5
        window = dark_fraction(inner_left, inner_right, top - 9, top + 1)
        below = dark_fraction(inner_left, inner_right, base - 3, min(base + 5, height))
        if window >= (.46 if color == "Green" else .32) and below >= .22:
            matches.append(color)
    return matches[0] if len(matches) == 1 else ""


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
    return (_panel_color(image, wheels) if wheels else "") or _strong_paint(image)


def _panel_color(image, wheels):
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


def _estimate_photo(url, deadline, hosts):
    try:
        data = _download_photo(url, deadline, hosts)
        return _color_in_photo(data) if data else ""
    except _PhotoDeferred:
        return None
    except (OSError, ValueError, http.client.HTTPException, ImportError, SyntaxError):
        return ""


def _ordered_photos(urls):
    groups = defaultdict(deque)
    for url in urls:
        try:
            host = _photo_parts(url).hostname
        except ValueError:
            host = ""
        groups[host].append(url)
    lanes = deque(groups.values())
    while lanes:
        photos = lanes.popleft()
        yield photos.popleft()
        if photos:
            lanes.append(photos)


def _photo_results(urls, deadline):
    jobs = queue.Queue()
    results = queue.Queue()
    for number, url in enumerate(_ordered_photos(urls)):
        if number >= PHOTO_LIMIT:
            break
        jobs.put(url)
    count = jobs.qsize()
    hosts = _PhotoHosts()

    def worker():
        while time.monotonic() < deadline:
            try:
                url = jobs.get_nowait()
            except queue.Empty:
                return
            color = _estimate_photo(url, min(deadline, time.monotonic() + 4), hosts)
            results.put((url, color))

    # Workers hold no DB connection. A slow resolver or response cannot
    # keep the collector past its deadline.
    for _ in range(min(PHOTO_WORKERS, count)):
        threading.Thread(target=worker, daemon=True).start()
    for _ in range(count):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        try:
            yield results.get(timeout=remaining)
        except queue.Empty:
            return


def refresh_photos(con, cid, deadline=None):
    """Try uncached listing photos within a fixed request, time and size budget."""
    now = time.time()
    end = time.monotonic() + PHOTO_SECONDS
    deadline = end if deadline is None else min(end, deadline)
    rows = con.execute("""SELECT id, image, color_checked FROM listings
        WHERE car_id = ? AND (active = 1 OR auction = 1) AND color_rank = 0 AND COALESCE(color, '') = ''
        AND image LIKE 'https://%'
        AND (color_checked IS NULL OR color_checked < ?)
        ORDER BY color_checked IS NOT NULL, first_seen DESC, id LIMIT ?""",
                       (cid, now - PHOTO_RETRY, 8 * PHOTO_LIMIT)).fetchall()
    photos = defaultdict(list)
    for listing_id, image, previous_check in rows:
        photos[image].append((listing_id, previous_check))
    checked = [(color or None, int(bool(color)), now, cid, listing_id, image, previous_check)
               for image, color in _photo_results(photos, deadline) if color is not None
               for listing_id, previous_check in photos[image]]
    con.executemany("""UPDATE listings SET color = ?, color_estimated = ?, color_checked = ?
        WHERE car_id = ? AND id = ? AND image = ? AND (active = 1 OR auction = 1) AND color_checked IS ?
        AND color_rank = 0 AND COALESCE(color, '') = ''""", checked)
    con.commit()
