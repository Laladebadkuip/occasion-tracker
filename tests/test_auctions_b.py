"""Offline tests for Iconic Auctioneers, H&H, Route 66, lesAnciennes. Fixtures are trimmed copies of the markup seen
live on 19 Dec 2026 (private names removed); the H&H estimate card follows the same card layout."""
import datetime as dt
import json
import unittest
from unittest.mock import patch

from sources import handh, iconicauctioneers as ic, lesanciennes, route66auctions as r66
from sources._site import BlockedError, FetchError, LayoutError

NOW = dt.datetime(2026, 12, 19, 12, tzinfo=dt.timezone.utc).timestamp()
ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}


def ts(y, m, d, h=12):
    return dt.datetime(y, m, d, h, tzinfo=dt.timezone.utc).timestamp()


def served(pages):
    """A fetch() that serves a dict of url -> text and fails on anything else."""
    def fetch(url, name, **kw):
        if url not in pages:
            raise AssertionError(f"unexpected request {url}")
        return pages[url]
    return fetch


def frozen(test):
    return patch("sources._site.time.time", return_value=NOW)(patch("sources.base.time.sleep")(test))


# ---------------------------------------------------------------- Iconic Auctioneers
def lot_card(lot_id, slug, alt, number, title, desc="A very early, lightweight Series 1 Lotus Elise."):
    return f"""<div id="lot-card-{lot_id}" class="lotListing card sml"> <div class="image">
<a data-lot-id="{lot_id}" href="https://www.iconicauctioneers.com/{slug}?pn=1&amp;el={lot_id}&amp;pp=100" title="{alt}">
<img id="lotImage-{lot_id}" src="https://am-s3-bucket-assets.s3.eu-west-2.amazonaws.com/silverstone/prod/lot_images/medium/REC17748-1/REC17748-1_1.jpg.webp" alt="{alt}"></a></div>
<div class="info"> <p class="small">Lot Number: {number}</p> <h4>{title}</h4> <p class="small"></p><p>{desc}</p><p></p>
<p class="text-grey-4">+ buyer's premium of 12.5% plus VAT (15% incl VAT)</p> </div></div>"""


SOLD_PAGE = f"""<html><body>
{lot_card(37711, "1992-opel-omega-3-0-rec17475-5-nec-1126", "1992 Opel Omega 3.0 24V Evolution 500-Sold", 113,
          "1992 Opel Omega 3.0 24V Evolution 500 ♢", "A survivor.")}
{lot_card(38284, "1998-lotus-elise-s1-rs160-rec17748-1-nec-1126", "1998 Lotus Elise S1 RS160-Sold", 249,
          "1998 Lotus Elise Series 1 RS160")}
{lot_card(38290, "1999-lotus-elise-s1-rec1-1-nec-1126", "1999 Lotus Elise S1-Sold", 250, "1999 Lotus Elise S1")}
{lot_card(38291, "2000-lotus-elise-s1-rec2-1-nec-1126", "2000 Lotus Elise S1-For Sale", 251, "2000 Lotus Elise S1")}
{lot_card(38292, "2001-lotus-exige-rec3-1-nec-1126", "2001 Lotus Exige S1-Sold", 252, "2001 Lotus Exige S1")}
{lot_card(38293, "2002-lotus-elise-s2-rec4-1-nec-1126", "2002 Lotus Elise S2-Withdrawn", 253, "2002 Lotus Elise S2")}
</body></html>"""
SOLD_URL = "https://www.iconicauctioneers.com/the-iconic-sale-at-the-nec-classic-motor-show-2026/2026-11-14/ipp-100"
OLD_URL = "https://www.iconicauctioneers.com/the-classic-sale-at-supercar-fest-2025/2025-05-17/ipp-100"
FUTURE_URL = "https://www.iconicauctioneers.com/the-collectors-car-sale-at-race-retro-2027/2027-02-20/ipp-100"
UPCOMING_PAGE = f'<html><div class="card auction">AUCTION DATE Saturday 20th February <a href="{FUTURE_URL}">View Lots</a></div></html>'
ARCHIVE_PAGE = f'<html><a href="{SOLD_URL}">VIEW RESULT</a><a href="{OLD_URL}">VIEW RESULT</a></html>'
API = json.dumps({"status": True, "auctions": [
    {"auction_category": "CAR", "auction_date": "2026-11-14", "auction_url": SOLD_URL.split(".com/")[1]},
    {"auction_category": "ONLINE", "auction_date": "2026-12-16", "auction_url": "online-auction-16th-december/2026-12-16/ipp-100"},
    {"auction_category": "CAR", "auction_date": "2025-05-17", "auction_url": OLD_URL.split(".com/")[1]}]})


def lot_page(body):
    return f'<html><head><meta property="og:image" content="https://am-s3-bucket-assets.s3.eu-west-2.amazonaws.com/x/xlarge/a.jpg.webp"></head><body><h1>Lot</h1>{body}</body></html>'


RS160 = lot_page("""<p>Lot Number: 249</p><p>Sold for: £28,125</p><p>LIVE AUCTION: This lot was auctioned on Saturday 14th November, 2026</p>
<div>BODY COLOUR</div><div>Chrome Orange</div><div>DRIVE</div><div>RHD</div><div>REG NUMBER</div><div>R798 YLA</div>
<div>ODOMETER READING</div><div>59951 Miles</div><div>LOT DETAILS</div>""")
GT3 = lot_page("""<p>ESTIMATE: £150,000 - £170,000 + buyer's premium of 12.5% plus VAT (15% incl VAT)</p>
<p>LIVE AUCTION: This lot will be auctioned on Saturday 20th February, 2027</p><div>BODY COLOUR</div><div>Lava Orange</div>""")


class IconicTest(unittest.TestCase):
    def pages(self, **extra):
        base = {ic.UPCOMING: UPCOMING_PAGE, SOLD_URL: SOLD_PAGE, FUTURE_URL: "<html></html>", ic.ARCHIVE_API: API,
                BASE_LOT + "1998-lotus-elise-s1-rs160-rec17748-1-nec-1126": RS160,
                BASE_LOT + "1999-lotus-elise-s1-rec1-1-nec-1126": lot_page("<p>Lot Number: 250</p>"),
                BASE_LOT + "2000-lotus-elise-s1-rec2-1-nec-1126": lot_page("<p>Lot Number: 251</p>")}
        return dict(base, **extra)

    @frozen
    def test_sold_available_and_dropped_lots(self, *_):
        with patch("sources.iconicauctioneers.fetch", served(self.pages())):
            res = ic.search(ELISE, ["GB"], 3)
        by = {r["id"]: r for r in res.listings}
        self.assertEqual(sorted(by), ["iconicauctioneers:38284", "iconicauctioneers:38291" if False else "iconicauctioneers:38290",
                                      "iconicauctioneers:38291"][:3])
        r = by["iconicauctioneers:38284"]
        self.assertEqual((r["title"], r["version"], r["year"]), ("1998 Lotus Elise", "Series 1 RS160", 1998))
        self.assertEqual((r["price"], r["currency"], r["price_type"], r["sale_state"]), (28125, "GBP", "sold", "sold"))
        self.assertEqual(r["sale_at"], ts(2026, 11, 14))
        self.assertEqual((r["mileage"], r["color"], r["country"], r["seller"]),
                         (round(59951 * 1.609344), "Orange", "GB", "Iconic Auctioneers"))
        self.assertEqual(r["url"], BASE_LOT + "1998-lotus-elise-s1-rec17748-1-nec-1126".replace("s1-rec", "s1-rs160-rec"))
        self.assertTrue(r["image"].endswith("/x/xlarge/a.jpg.webp"))
        self.assertTrue(r["auction"])
        self.assertIsNone(by["iconicauctioneers:38290"]["price"])       # sold, no price stated
        self.assertEqual(by["iconicauctioneers:38291"]["sale_state"], "available")
        self.assertNotIn("iconicauctioneers:38292", by)                 # Exige
        self.assertNotIn("iconicauctioneers:38293", by)                 # withdrawn
        self.assertTrue(res.complete)

    @frozen
    def test_upcoming_lot_uses_low_estimate_and_old_sale_is_not_read(self, *_):
        card = lot_card(38519, "2015-porsche-911-gt3-rs-rec17867-1-stoneleigh-0227",
                        "2015 Porsche 911 (991) GT3 RS - 3,965 Miles from new -For Sale", 0,
                        "2015 Porsche 911 (991) GT3 RS - 4,051 Miles from new ", "A C16 UK-supplied example.")
        pages = self.pages(**{FUTURE_URL: f"<html>{card}</html>",
                              BASE_LOT + "2015-porsche-911-gt3-rs-rec17867-1-stoneleigh-0227": GT3,
                              SOLD_URL: "<html></html>"})
        with patch("sources.iconicauctioneers.fetch", served(pages)):   # OLD_URL is not in pages: it must not be asked
            res = ic.search({"make": "Porsche", "model": "911", "filters": {}}, ["GB"], 3)
        r = res.listings[0]
        self.assertEqual((r["sale_state"], r["price"], r["price_type"], r["estimate"]),
                         ("upcoming", 150000, "estimate", "£150,000 - £170,000"))
        self.assertEqual((r["sale_at"], r["title"]), (ts(2027, 2, 20), "2015 Porsche 911"))

    @frozen
    def test_old_sale_dropped_even_if_listed(self, *_):
        old = {"auction_category": "CAR", "auction_date": "2025-05-17", "auction_url": OLD_URL.split(".com/")[1]}
        opel = lot_card(1, "opel", "1992 Opel Omega-For Sale", 1, "1992 Opel Omega")
        pages = self.pages(**{FUTURE_URL: f"<html>{opel}</html>"})
        with patch("sources.iconicauctioneers.json.loads", return_value={"auctions": [old]}), \
                patch("sources.iconicauctioneers.fetch", served(pages)):
            res = ic.search(ELISE, ["GB"], 3)
        self.assertEqual(res.listings, [])

    @frozen
    def test_quick_mode_reads_only_the_newest_past_sale(self, *_):
        pages = self.pages(**{ic.LINK: ARCHIVE_PAGE})
        del pages[ic.ARCHIVE_API]
        with patch("sources.iconicauctioneers.fetch", served(pages)):
            res = ic.search(dict(ELISE, results=False), ["GB"], 3)
        self.assertIn("iconicauctioneers:38284", [r["id"] for r in res.listings])
        self.assertFalse(res.complete)  # unsold lots in older sales were not read, so they must not be retired

    @frozen
    def test_unreadable_lot_page_does_not_blank_a_stored_result(self, *_):
        pages = served(self.pages())

        def fetch(url, name, **kw):
            if "rs160" in url:
                raise FetchError("Could not reach Iconic Auctioneers (TimeoutError)")
            return pages(url, name, **kw)
        with patch("sources.iconicauctioneers.fetch", fetch):
            res = ic.search(ELISE, ["GB"], 3)
        self.assertNotIn("iconicauctioneers:38284", [r["id"] for r in res.listings])
        self.assertFalse(res.complete)

    @frozen
    def test_next_page_is_read_when_a_page_is_full(self, *_):
        page2 = f"<html>{lot_card(38295, 'x-lotus-elise', '2003 Lotus Elise-Sold', 300, '2003 Lotus Elise')}</html>"
        pages = self.pages(**{SOLD_URL.replace("/ipp-100", "/page-2/ipp-100"): page2,
                              BASE_LOT + "x-lotus-elise": lot_page("")})
        with patch("sources.iconicauctioneers.PER_PAGE", 6), patch("sources.iconicauctioneers.fetch", served(pages)):
            res = ic.search(ELISE, ["GB"], 3)
        self.assertIn("iconicauctioneers:38295", [r["id"] for r in res.listings])

    @frozen
    def test_unrecognised_page_other_country_and_block(self, *_):
        with patch("sources.iconicauctioneers.fetch", return_value="<html>Oops</html>"):
            with self.assertRaises(LayoutError):
                ic.search(ELISE, ["GB"], 1)
        with patch("sources.iconicauctioneers.fetch") as request:
            self.assertEqual(ic.search(ELISE, ["NL"], 1).listings, [])
            request.assert_not_called()
        with patch("sources.iconicauctioneers.fetch", side_effect=BlockedError("bot check")):
            with self.assertRaises(BlockedError):
                ic.search(ELISE, ["GB"], 1)


BASE_LOT = "https://www.iconicauctioneers.com/"

# ---------------------------------------------------------------- H&H Classics
def hh_card(ident, slug, title, status, price, lot, sub=""):
    sub = f'<span>{sub}</span>' if sub else ""
    return f"""<div class="vehicle_card"><a class="vehicle_card-image d-block" href="https://handh.co.uk/vehicles/{slug}/">
<img class="vehicle_card-single" src="https://media.handh.co.uk/uploads/2026/11/{ident}-768x512.jpg" alt="{title}"></a>
<div class="w-100 relative"><a class="vehicle_card-info" href="https://handh.co.uk/vehicles/{slug}/"><div class="w-100">
<div class="vehicle_card-content"><h3> {title} {sub}</h3></div></div>
<div class="vehicle_card-price vertical" attr-status="{status}"><h4 style="margin:0">{price}</h4><ul><li><b>Lot No:</b> {lot}</li></ul></div></a>
<div class="vehicle_card-actions"><a class="btn-enquire" href="https://handh.co.uk/request-further-details/?vehicle={ident}" target="_blank">Enquire Now</a></div></div></div>"""


def hh_lot(date, flag, title):
    return f"""<div class="listing_head"><div class="listing_head-col"><a>Return to Auction List</a><p class="p20"> {date} </p>
<p class="listing_head-title">Sandown Park | Esher, Surrey</p></div></div>
<div><div><h1>{title}</h1></div><div>{flag}</div></div>"""


HH_LIST = "<html>" + "".join([
    hh_card(385622, "1968-lotus-elan-2-9", "1968 Lotus Elan +2", "Sold", "<span>Sold for</span> £9,500", 49),
    hh_card(286349, "1971-lotus-elan-2-s-130-2", "1971 Lotus Elan +2 S 130", "Sold", "Sold", 155),
    hh_card(111111, "1974-lotus-elan-sprint", "1974 Lotus Elan Sprint", "Sold", "Sold", 12),
    hh_card(222222, "1969-lotus-elan-s4-old", "1969 Lotus Elan S4", "Sold", "Sold for £15,000", 13),
    hh_card(249834, "1973-lotus-europa-twin-cam", "1973 Lotus Europa Twin Cam", "Back to vendor", "Lot No: 51", 51),
    hh_card(333333, "1966-lotus-elan-coupe", "1966 Lotus Elan Coupe", "", "Estimate £16,000 - £20,000", 60,
            "Restored by a marque specialist"),
    hh_card(359693, "1997-lotus-esprit-gt3-2", "1997 Lotus Esprit GT3", "Sold", "Sold for £16,875", 376)]) + "</html>"
HH = {"https://handh.co.uk/makes-and-models/lotus/": HH_LIST,
      "https://handh.co.uk/vehicles/1968-lotus-elan-2-9/": hh_lot("10th Dec, 2026 10:00", '<p class="gold-text only-text">Sold for £9,500</p>', "1968 Lotus Elan +2"),
      "https://handh.co.uk/vehicles/1971-lotus-elan-2-s-130-2/": hh_lot("29th Jul, 2026 12:00", '<p class="gold-text only-text"> Sold </p>', "1971 Lotus Elan +2 S 130"),
      "https://handh.co.uk/vehicles/1974-lotus-elan-sprint/": hh_lot("29th Jul, 2026 12:00", '<p class="listing_info-subtitle p24">Unsold</p>', "1974 Lotus Elan Sprint"),
      "https://handh.co.uk/vehicles/1969-lotus-elan-s4-old/": hh_lot("12th Mar, 2026 12:00", '<p class="gold-text only-text">Sold for £15,000</p>', "x")}
ELAN = {"make": "Lotus", "model": "Elan", "filters": {}}


class HandHTest(unittest.TestCase):
    @frozen
    def test_results_estimates_and_dropped_lots(self, *_):
        pages = dict(HH, **{"https://handh.co.uk/vehicles/1969-lotus-elan-s4-old/": hh_lot(
            "12th Mar, 2025 12:00", '<p class="gold-text only-text">Sold for £15,000</p>', "x")})
        with patch("sources.handh.fetch", served(pages)):
            res = handh.search(ELAN, ["GB"], 1)
        by = {r["id"]: r for r in res.listings}
        self.assertEqual(sorted(by), ["handh:286349", "handh:333333", "handh:385622"])
        r = by["handh:385622"]
        self.assertEqual((r["title"], r["version"], r["year"], r["price"], r["currency"]),
                         ("1968 Lotus Elan", "+2", 1968, 9500, "GBP"))
        self.assertEqual((r["sale_state"], r["price_type"], r["sale_at"]), ("sold", "sold", ts(2026, 12, 10, 10)))
        self.assertEqual((r["country"], r["seller"], r["url"]),
                         ("GB", "H&H Classics", "https://handh.co.uk/vehicles/1968-lotus-elan-2-9/"))
        self.assertTrue(r["image"].endswith("385622-768x512.jpg"))
        self.assertIsNone(by["handh:286349"]["price"])                  # plain "Sold": no price stated
        up = by["handh:333333"]
        self.assertEqual((up["sale_state"], up["price"], up["price_type"], up["estimate"], up["sale_at"]),
                         ("upcoming", 16000, "estimate", "£16,000 - £20,000", None))
        self.assertTrue(res.complete)

    @frozen
    def test_quick_mode_keeps_only_the_newest_sale(self, *_):
        with patch("sources.handh.fetch", served(HH)):
            res = handh.search(dict(ELAN, results=False), ["GB"], 1)
        self.assertEqual(sorted(r["id"] for r in res.listings), ["handh:333333", "handh:385622"])

    @frozen
    def test_layout_country_and_block(self, *_):
        with patch("sources.handh.fetch", return_value="<html>Nothing</html>"):
            with self.assertRaises(LayoutError):
                handh.search(ELAN, ["GB"], 1)
        with patch("sources.handh.fetch") as request:
            self.assertEqual(handh.search(ELAN, ["DE"], 1).listings, [])
            request.assert_not_called()
        with patch("sources.handh.fetch", side_effect=BlockedError("Blocked by H&H Classics (bot check)")):
            with self.assertRaises(BlockedError):
                handh.search(ELAN, ["GB"], 1)


# ---------------------------------------------------------------- Route 66 Auctions
def r66_card(post, slug, title):
    return f"""<div class="post-{post} product type-product status-publish has-post-thumbnail product_brand-lotus instock product-type-auction" id="post-{post}">
<a href="https://www.route66auctions.com/nl/artikel/{slug}/"><h2>{title}</h2></a>
<div class="entry-summary"><p>Hoogtepunten: – 1.8-liter viercilinder […]</p></div></div>"""


R66_LIST = ("<html><div id='primary'>" + r66_card(146158, "Lotus-Elise-1999-L37000X", "Lotus Elise | 1999")
            + r66_card(133881, "Lotus-Exige-LF1-2017-L10181X", "Lotus Exige LF1 | 2017")
            + r66_card(45171, "lotus-elise-s2-2002", "Lotus Elise S2 | 2002")
            + r66_card(146850, "Lotus-Elises-2008-L31169X", "Lotus Elise S | 2008") + "</div></html>")


def r66_page(count, current, end="2026-12-30 19:48:00", extra=""):
    return f"""<html><body><h1>Lotus Elise | 1999</h1><img src="https://route66auctions.b-cdn.net/wp-content/uploads/2026/03/r66-logo-2026.png">
<div class="countdown-check clock_jquery" data-time="{end}" data-auction-id="146158" data-zone="Europe/Amsterdam"></div>
<small class="auction-ends-date"> 30 december 2026, 19:48 (Europa/Amsterdam) </small>
<span class="auction-reserve-price-text">Reserveprijs niet gehaald</span>
<h5><small><span class="auction-bid-count_">{count}</span> Bod </small></h5>
<div class="notranslate json_current_bid" data-userid="146158" data-starting="1000"><span class="woocommerce-Price-amount amount"><bdi><span class="woocommerce-Price-currencySymbol">€</span>{current}</bdi></span></div>
<img src="https://route66auctions.b-cdn.net/wp-content/uploads/2026/12/Lotus-Elise-1999-l37000x-001.jpg">
<div id="tab-description" class="tab-content woocommerce-Tabs-panel"><h2>Beschrijving</h2>
<p>Hoogtepunten: – 1.8-liter viercilinder benzinemotor, handgeschakelde versnellingsbak – Zilverkleurige lak – Kilometerstand: 64000 km</p>
<p>De motor bevindt zich achter de stoelen en drijft de achterwielen aan.</p>
<p>Dit voertuig komt uit een privécollectie en bevindt zich momenteel in de provincie Luik, België.{extra}</p></div></body></html>"""


R66 = {"https://www.route66auctions.com/nl/?s=lotus+elise&post_type=product": R66_LIST,
       "https://www.route66auctions.com/nl/artikel/Lotus-Elise-1999-L37000X/": r66_page(1, "1.000"),
       "https://www.route66auctions.com/nl/artikel/lotus-elise-s2-2002/":
           "<html><body>Lotus Elise S2 | 2002 REF: l2126x DE VEILING IS AFGELOPEN. BEKIJK LIVE VEILINGEN</body></html>",
       "https://www.route66auctions.com/nl/artikel/Lotus-Elises-2008-L31169X/": r66_page(0, "1.000")}


class Route66Test(unittest.TestCase):
    @frozen
    def test_live_lots_ended_and_other_models(self, *_):
        with patch("sources.route66auctions.fetch", served(R66)):
            res = r66.search(ELISE, ["BE", "NL"], 1)
        by = {r["id"]: r for r in res.listings}
        self.assertEqual(sorted(by), ["route66auctions:146158", "route66auctions:146850"])   # ended 2002 + Exige dropped
        r = by["route66auctions:146158"]
        self.assertEqual((r["title"], r["version"], r["year"]), ("Lotus Elise", "", 1999))
        self.assertEqual((r["sale_state"], r["price"], r["price_type"], r["currency"]), ("live", 1000, "bid", "EUR"))
        self.assertEqual(r["sale_at"], ts(2026, 12, 30, 18) + 48 * 60)
        self.assertEqual((r["country"], r["city"], r["mileage"], r["gear"], r["fuel"]),
                         ("BE", "Luik", 64000, "Handgeschakeld", "Benzine"))
        self.assertTrue(r["image"].endswith("Lotus-Elise-1999-l37000x-001.jpg"))
        self.assertEqual(r["url"], "https://www.route66auctions.com/nl/artikel/Lotus-Elise-1999-L37000X/")
        self.assertEqual(by["route66auctions:146850"]["version"], "S")
        self.assertIsNone(by["route66auctions:146850"]["price"])       # no bids yet
        self.assertTrue(res.complete)

    @frozen
    def test_closed_lot_and_lot_in_other_country_dropped(self, *_):
        pages = dict(R66, **{"https://www.route66auctions.com/nl/artikel/Lotus-Elise-1999-L37000X/":
                             r66_page(1, "1.000", end="2026-12-18 19:48:00")})
        with patch("sources.route66auctions.fetch", served(pages)):
            res = r66.search(ELISE, ["NL"], 1)                           # 2008 lot is in Luxemburg? no: België
        self.assertEqual(res.listings, [])

    @frozen
    def test_layout_country_and_block(self, *_):
        with patch("sources.route66auctions.fetch", return_value="<html>Nope</html>"):
            with self.assertRaises(LayoutError):
                r66.search(ELISE, ["BE"], 1)
        with patch("sources.route66auctions.fetch") as request:
            self.assertEqual(r66.search(ELISE, ["US"], 1).listings, [])
            request.assert_not_called()
        with patch("sources.route66auctions.fetch", side_effect=BlockedError("bot check")):
            with self.assertRaises(BlockedError):
                r66.search(ELISE, ["BE"], 1)


# ---------------------------------------------------------------- lesAnciennes
def la_card(ident, slug, title, flag, city, price, specs, desc, date="13/12/2026"):
    items = " - ".join(f'<span class="c-specs-item">{s}</span>' for s in specs)
    return f"""<div class="c-content-product-2 listing"><div class="listing-image"><div class="c-content-overlay">
<a href="https://www.lesanciennes.com/annonce/{slug}-a{ident}"><span class="tag-localisation">
<span data-flag-icon="{flag}" class="flag-icon tooltips"></span> <span> {city}</span></span>
<img class="c-bg-img-center" src="https://cdn.lesanciennes.com/5/8/{ident}.jpg" alt="{title} LesAnciennes.com"></a></div></div>
<div class="desktop-only listing-content" id="c_a{ident}"><a class="c-info-list" href="https://www.lesanciennes.com/annonce/{slug}-a{ident}">
<div class="c-info-title"><h3 class="c-title c-font-bold">{title}</h3><div class="c-desc c-font-14">{items}</div>
<div class="description c-desc">{desc}</div></div><div class="c-price c-font-22">{price}</div></a></div>
<div class="mobile-only listing-content" id="c_a{ident}"><a href="https://www.lesanciennes.com/annonce/{slug}-a{ident}"><div class="c-info-list">
<h3 class="c-title">{title}</h3><div class="c-desc"><i class="fa fa-car"></i>&nbsp;10 / Publiée le {date} (Il y a 6 jours) </div>
<div class="c-price">{price}</div></div></a></div></div>"""


LA_PAGE = "<html><body><h1>113 annonces</h1>" + "".join([
    la_card(940167, "1997-lotus-elise-111s-s1", "1997 Lotus Elise 111S S1", "fr", "Mesnil-Sellières", "24 000 €",
            ["1796cc", "Essence", "100 500 km", "Manuelle", "5 vitesses"], "Vend lotus élise s1 gris."),
    la_card(940399, "1993-lotus-elan-se-m100", "1993 Lotus Elan SE M100", "fr", "Seppois-Le-Bas", "22 000 €",
            ["1588cc", "Essence", "40 000 km"], "Elan."),
    la_card(937561, "1998-lotus-elise-111s-s1", "1998 Lotus Elise 111S S1", "be", "Namur", "19 590 €",
            ["Essence", "88 000 km"], "Belge."),
    la_card(836987, "jeu-de-optiques-de-phares-pour-lotus-elise", "Jeu de optiques de phares pour LOTUS Elise", "fr",
            "Saint-Sylvain", "250 €", [], "Kit de 2 optiques."),
    la_card(936639, "2002-lotus-elise-type-49-s2", "2002 Lotus Elise Type 49 S2", "fr", "Paris", "-", ["Essence"], "Sans prix."),
    la_card(900001, "lotus-elise-s1-1999", "LOTUS Elise S1 - 1999", "fr", "Lyon", "15 000 £", [], "Annonce sans fiche."),
]) + '<a href="/annonces/lotus/elise/?page=2">2</a><a href="/annonces/lotus/elise/?page=3">3</a></body></html>'
LA_URL = "https://www.lesanciennes.com/annonces/lotus/"


class LesAnciennesTest(unittest.TestCase):
    @frozen
    def test_cards_parts_and_missing_price(self, *_):
        with patch("sources.lesanciennes.fetch", served({LA_URL: LA_PAGE})):
            res = lesanciennes.search(ELISE, ["FR", "BE"], 1)
        by = {r["id"]: r for r in res.listings}
        self.assertEqual(sorted(by), ["lesanciennes:900001", "lesanciennes:937561", "lesanciennes:940167"])
        r = by["lesanciennes:940167"]
        self.assertEqual((r["title"], r["version"], r["year"], r["price"], r["currency"]),
                         ("1997 Lotus Elise", "111S S1", 1997, 24000, "EUR"))
        self.assertEqual((r["mileage"], r["fuel"], r["gear"], r["country"], r["city"]),
                         (100500, "Essence", "Manuelle", "FR", "Mesnil-Sellières"))
        self.assertEqual((r["listed_at"], r["url"]), (ts(2026, 12, 13),
                         "https://www.lesanciennes.com/annonce/1997-lotus-elise-111s-s1-a940167"))
        self.assertTrue(r["image"].endswith("940167.jpg"))
        self.assertEqual((by["lesanciennes:900001"]["currency"], by["lesanciennes:900001"]["version"],
                          by["lesanciennes:900001"]["year"]), ("GBP", "S1", 1999))
        self.assertFalse(res.complete)                                    # only page 1 of 3 was asked

    @frozen
    def test_all_pages_and_country_filter(self, *_):
        page3 = "<html>" + la_card(1, "1999-lotus-elise", "1999 Lotus Elise", "fr", "Nice", "20 000 €", ["Essence"], "") + "</html>"
        pages = {LA_URL: LA_PAGE, LA_URL + "?page=2": "<html>" + la_card(
            2, "2000-lotus-elise", "2000 Lotus Elise", "fr", "Lille", "21 000 €", ["Essence"], "") + "</html>",
            LA_URL + "?page=3": page3}
        with patch("sources.lesanciennes.fetch", served(pages)):
            res = lesanciennes.search(ELISE, ["FR"], 5)
        ids = sorted(r["id"] for r in res.listings)
        self.assertEqual(ids, ["lesanciennes:1", "lesanciennes:2", "lesanciennes:900001", "lesanciennes:940167"])  # Belgian ad out
        self.assertTrue(res.complete)

    @frozen
    def test_layout_country_and_block(self, *_):
        with patch("sources.lesanciennes.fetch", return_value="<html>Autre page</html>"):
            with self.assertRaises(LayoutError):
                lesanciennes.search(ELISE, ["FR"], 1)
        with patch("sources.lesanciennes.fetch") as request:
            self.assertEqual(lesanciennes.search(ELISE, ["US"], 1).listings, [])
            request.assert_not_called()
        with patch("sources.lesanciennes.fetch", side_effect=BlockedError("bot check")):
            with self.assertRaises(BlockedError):
                lesanciennes.search(ELISE, ["FR"], 1)


if __name__ == "__main__":
    unittest.main()
