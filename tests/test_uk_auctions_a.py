"""Offline tests for the Bidpath auction houses (Mathewsons, Historics, Manor Park), Anglia and Brightwells."""
import base64
import datetime
import json
import unittest
from unittest.mock import patch

from sources import _bidpath, angliacarauctions, brightwells, historics, manorpark, mathewsons
from sources.base import FetchError, LayoutError

CAR = {"make": "Lotus", "model": "Elise", "filters": {}}
NOW = datetime.datetime(2026, 12, 19, 12, tzinfo=datetime.timezone.utc).timestamp()


def utc(y, m, d, h=12):
    return datetime.datetime(y, m, d, h, tzinfo=datetime.timezone.utc).timestamp()


def run(site, pages, car=CAR, countries=("GB",), max_pages=20):
    """Run site.search with fetch answered from pages (first matching url fragment wins); returns (result, urls)."""
    urls = []

    def fake(url, name, **kw):
        urls.append(url)
        for part in pages:
            if part in url:
                return pages[part]
        raise AssertionError(f"unexpected request {url}")

    target = site if hasattr(site, "fetch") else _bidpath
    with patch("sources._site.time.time", return_value=NOW), patch("sources.base.time.sleep"), \
            patch.object(target, "fetch", fake):
        return site.search(car, list(countries), max_pages), urls


# ------------------------------------------------------------------ Bidpath (Manor Park markup)

def sale(au, title, label):
    return f"""<div class="auction-calendar-item calendar-third nv"><a href='/auction/search?au={au}&sd=2'>
        <div class="auction-calendar-text"><H3>{title}</H3><div><strong>{label}</strong></div></div></a></div>"""


def lot(lot_id, au, title, status, sub="", img="https://goauctionmpc.goauction.co.uk/stock/7328-2-small.jpg?v=1"):
    sub = f'<span class="sub-title cat-4">{sub}</span>' if sub else ""
    href = f"/auction/lot/lot-x/?lot={lot_id}&amp;so=0&amp;st=lotus elise&amp;sto=0&amp;au={au}&amp;pp=48&amp;pn=1&amp;g=1"
    return f"""<div class="auction-grid-lot"><div class="auction-lot"><div class="auction-lot-image">
        <a href="{href}"><img src="{img}" alt="x"></a></div><div class="auction-lot-text">
        <p class="auction-lot-title"><a href="{href}"><span class="lot-title cat-4">{title}{sub}</span></a></p>
        <p></p><p>{status}</p></div></div></div>"""


UPCOMING = sale(116, "The MPC North February 2027 Car Auction", "Date: 6th Feb, 2027 11:00 <br>Lots: 18") + \
    sale(108, "The MPC North February 2027 Motorcycle Auction", "Date: 5th Feb, 2027 11:00 <br>Lots: 9")
RESULTS = sale(88, "The MPC North December 2026 Car Auction", "Date: 5th Dec, 2026 11:00") + \
    sale(70, "The MPC North August 2026 Car Auction", "Date: 22nd Aug, 2026 11:00") + \
    sale(40, "The MPC South December 2025 Auction", "Date: 6th Dec, 2025 12:00")
SEARCH = {
    "au=116": lot(7700, 116, 'Lot 52 - <span class="req-tag"></span>2004 Lotus Elise S2 111S', "<strong>Estimate: £18,000 - £20,000</strong>",
                  "British Racing Green with a full history") + lot(7701, 116, "Lot 53 - 2006 Lotus Exige S", "<strong>Estimate: £20,000 - £22,000</strong>"),
    "au=88": lot(7426, 88, "Lot 281 - 1998 Lotus Elise", "<strong>Sold for £12,075</strong>", "An S1 with a proper history file")
    + lot(7427, 88, "Lot 282 - 1999 Lotus Elise", "<strong>Not sold</strong> <strong>Estimated at £11,000 - £13,000</strong>")
    + lot(7428, 88, "Lot 283 - 1998 Lotus Elise *WITHDRAWN*", "<strong>Estimate £12,000 - £15,000</strong>"),
    "au=70": lot(7100, 70, "Lot 135 - 1999 Lotus Elise", "<strong>Sold</strong>", "Sold for an undisclosed fee")
    + lot(7101, 70, "Lot 151 - 1999 BMW 528I Auto", "<strong>Estimate: £6,000 - £8,000</strong>")
    + lot(7102, 70, "Lot 152 - Lotus Elise sales brochure 1996", "<strong>Estimate: £20 - £30</strong>"),
    "/upcoming-auctions": UPCOMING, "/auction-results": RESULTS,
}


class BidpathTest(unittest.TestCase):
    def test_upcoming_sold_and_undisclosed(self):
        res, urls = run(manorpark, SEARCH)
        rows = {r["id"]: r for r in res.listings}
        self.assertEqual(set(rows), {"manorpark:7700", "manorpark:7426", "manorpark:7100"})
        up = rows["manorpark:7700"]
        self.assertEqual((up["sale_state"], up["price"], up["price_type"], up["estimate"], up["currency"]),
                         ("upcoming", 18000, "estimate", "£18,000 - £20,000", "GBP"))
        self.assertEqual((up["title"], up["year"], up["seller"], up["country"], up["auction"]),
                         ("2004 Lotus Elise S2 111S", 2004, "Manor Park Classics", "GB", 1))
        self.assertEqual(up["url"], "https://www.manorparkclassics.com/auction/lot/lot-x/?lot=7700&au=116")
        self.assertEqual(up["image"], "https://goauctionmpc.goauction.co.uk/stock/7328-2-medium.jpg?v=1")
        self.assertEqual((up["sale_at"], up["color"]), (utc(2027, 2, 6, 11), "Green"))
        sold = rows["manorpark:7426"]
        self.assertEqual((sold["sale_state"], sold["price"], sold["price_type"], sold["sale_at"]),
                         ("sold", 12075, "sold", utc(2026, 12, 5, 11)))
        undisclosed = rows["manorpark:7100"]
        self.assertEqual((undisclosed["sale_state"], undisclosed["price"], undisclosed["price_type"]), ("sold", None, ""))
        self.assertTrue(res.complete)

    def test_old_sale_motorcycles_and_other_makes_are_not_read(self):
        res, urls = run(manorpark, SEARCH)
        self.assertFalse(any("au=40" in u or "au=108" in u for u in urls))
        self.assertTrue(all("st=Lotus+Elise" in u for u in urls if "/auction/search/" in u))

    def test_quick_refresh_reads_only_newest_result(self):
        res, urls = run(manorpark, SEARCH, max_pages=1)
        self.assertEqual([u.split("au=")[1].split("&")[0] for u in urls if "/auction/search/" in u], ["116", "88"])
        wanted = dict(CAR, results=False)
        _, urls = run(manorpark, SEARCH, car=wanted)
        self.assertEqual(len([u for u in urls if "/auction/search/" in u]), 2)

    def test_lot_in_old_sale_is_dropped(self):
        page = SEARCH["au=88"]
        rows, cards = _bidpath.lots(page, "manorpark", "Manor Park Classics", "https://x", "88", utc(2025, 12, 1), CAR, NOW)
        self.assertEqual((rows, cards), ([], 3))

    def test_other_site_modules_share_the_parser(self):
        page = lot(20571, 109, "Lot 134 - 1991 Lotus Excel Celebration", "<strong>Estimate £14,000 - £17,000</strong>") + \
            lot(20868, 109, "Lot 187 - 1998 Lotus Elise", "<strong>Sold £37,502</strong>")
        pages = {"au=109": page, "/upcoming-auctions": "<div></div>" + sale(109, "Brooklands", "Date: 20th Dec, 2026 9:30 Lots: 195"),
                 "/auction-results": sale(88, "Old", "Date: 28th Nov, 2026 9:30")}
        pages["au=88"] = page
        res, _ = run(historics, pages)
        self.assertEqual({r["id"] for r in res.listings}, {"historics:20868"})
        self.assertEqual(historics.search(CAR, ["NL"], 1).listings, [])
        paid = page.replace("Sold £37,502", "Sold for £12,200")
        res, _ = run(mathewsons, {**pages, "au=109": paid, "au=88": paid})
        self.assertEqual(res.listings[0]["price"], 12200)
        self.assertEqual(res.listings[0]["source"], "mathewsons")

    def test_no_request_for_other_countries(self):
        for site in (mathewsons, historics, manorpark):
            with patch("sources._bidpath.fetch", side_effect=AssertionError("request made")):
                self.assertEqual(site.search(CAR, ["NL", "DE"], 3).listings, [])

    def test_unrecognised_pages_raise(self):
        with self.assertRaises(LayoutError):
            run(manorpark, {"/upcoming-auctions": "<html>new design</html>", "/auction-results": "<html></html>"})
        broken = dict(SEARCH, **{"au=116": "<html>new</html>", "au=88": "<html>new</html>", "au=70": "<html>new</html>"})
        with self.assertRaises(LayoutError):
            run(manorpark, broken)

    def test_empty_sales_are_not_a_layout_error(self):
        pages = dict(SEARCH, **{"au=116": "No lots found, please retry", "au=88": "No lots found", "au=70": "No lots found"})
        res, _ = run(manorpark, pages)
        self.assertEqual(res.listings, [])


# ------------------------------------------------------------------ Anglia

def card_done(sale_path, lot_id, slug, title, badge, est, premium):
    return f"""<div class="col-12 col-md-6 col-xl-4 d-flex flex-column"><div class="position-relative">
        <a href="{sale_path}/{lot_id}-{slug}" class="mb-3 d-block" style="background-image: url('/images/lots/2752/{lot_id}/0001_Ot_sm.jpeg');"></a>
        {badge}</div><div class="h3 text-secondary card-title fw-bold">{title}</div>
        <p class="text-secondary">Estimate: &pound;{est}<br /><span class="fw-bold">{premium}</span></p>
        <a href="{sale_path}/{lot_id}-{slug}" class="btn btn-primary w-100 mt-auto">View Details</a></div>"""


SOLD_BADGE = '<span class="badge bg-secondary"><i class="fas fa-gavel"></i> Sold</span>'
PAID = "Result inc Premium: £11,232"
DONE = "/results/Classic/2752-11-Apr-2026"
DONE_PAGE = (card_done(DONE, "13830~1", "2002-lotus-elise", "2002 LOTUS ELISE", SOLD_BADGE, "10000 - &pound;12000", PAID)
             + card_done(DONE, "13831~1", "1999-lotus-elise", "1999 LOTUS ELISE", "", "9000 - &pound;11000", "")
             + card_done(DONE, "13734~1", "1996-lotus-esprit-v8", "1996 LOTUS ESPRIT V8", SOLD_BADGE, "9000 - &pound;11000", PAID))
LIVE = "/auctions/2800-30-Jan-2027"
LIVE_PAGE = f"""<div class="col-xl-4 col-md-6 col-12"><a href="{LIVE}/17500~1-2000-lotus-elise" class="card border-0 h-100"
    title="2000 LOTUS ELISE"><div class="classicImage" style="background-image: url('/images/lots/2800/17500~1/0001_ab_sm.jpeg');"></div>
    <h3 class="text-secondary card-title mt-3 fw-bold"> 2000 LOTUS ELISE </h3>
    <h4 class="text-secondary">Estimate:&nbsp;&nbsp;£8000 - £10000</h4><div class="btn">VIEW DETAILS</div></a></div>
    <div class="col-xl-4 col-md-6 col-12"><a href="{LIVE}/17272~1-2005-bentley-continental-flying-spur" class="card"><h3 class="card-title">
    2005 BENTLEY CONTINENTAL FLYING SPUR </h3><h4>Estimate:&nbsp;&nbsp;<b>No Reserve</b></h4></a></div>"""
ANGLIA = {
    "/auctions/2800": LIVE_PAGE, "/results/Classic/2752": DONE_PAGE,
    "/auctions": '<a href="/auctions/2800-30-Jan-2027">Classic Cars 30 &amp; 31 Jan</a>'
                 '<a href="/auctions/2801-30-Jan-2027">Automobilia 30 Jan</a>',
    "/results/Classic": '<a href="/results/Classic/2752-11-Apr-2026">x</a><a href="/results/Classic/2741-31-Jan-2025">old</a>',
}


class AngliaTest(unittest.TestCase):
    def test_results_and_catalogue(self):
        res, urls = run(angliacarauctions, ANGLIA)
        rows = {r["id"]: r for r in res.listings}
        self.assertEqual(set(rows), {"angliacarauctions:13830~1", "angliacarauctions:17500~1"})
        sold = rows["angliacarauctions:13830~1"]
        self.assertEqual((sold["sale_state"], sold["price"], sold["estimate"], sold["sale_at"], sold["year"]),
                         ("sold", 11232, "£10000 - £12000", utc(2026, 4, 11), 2002))
        self.assertEqual(sold["url"], "https://angliacarauctions.co.uk/results/Classic/2752-11-Apr-2026/13830~1-2002-lotus-elise")
        self.assertEqual(sold["image"], "https://angliacarauctions.co.uk/images/lots/2752/13830~1/0001_Ot_lg.jpeg")
        self.assertEqual((sold["seller"], sold["country"], sold["currency"], sold["price_type"]), ("Anglia Car Auctions", "GB", "GBP", "sold"))
        up = rows["angliacarauctions:17500~1"]
        self.assertEqual((up["sale_state"], up["price"], up["price_type"], up["sale_at"]), ("upcoming", 8000, "estimate", utc(2027, 1, 30)))
        self.assertTrue(res.complete)
        self.assertFalse(any("2741" in u or "2801" in u for u in urls))  # sale over a year ago, automobilia sale

    def test_old_result_dropped(self):
        rows, _ = angliacarauctions.cards(DONE_PAGE, utc(2025, 11, 1), CAR, NOW)
        self.assertEqual(rows, [])

    def test_no_request_for_other_countries(self):
        with patch("sources.angliacarauctions.fetch", side_effect=AssertionError("request made")):
            self.assertEqual(angliacarauctions.search(CAR, ["NL"], 1).listings, [])

    def test_unrecognised_page_raises(self):
        with self.assertRaises(LayoutError):
            run(angliacarauctions, {"/auctions": "<html>x</html>", "/results/Classic": "<html>x</html>"})
        pages = dict(ANGLIA, **{"/auctions/2800": "<html>new</html>", "/results/Classic/2752": "<html>new</html>"})
        with self.assertRaises(LayoutError):
            run(angliacarauctions, pages)


# ------------------------------------------------------------------ Brightwells

def image(width=220):
    recipe = {"bucket": "brightwells", "key": "images/21/a.jpg", "edits": {"resize": {"width": width, "height": width, "fit": "inside"}}}
    return "https://db9n4su8pesko.cloudfront.net/" + base64.b64encode(json.dumps(recipe).encode()).decode()


def bw_lot(sale_id, lot_id, title, body, start="2026-12-05T10:00:00+00:00", end="2026-12-09T11:11:00+00:00", note=""):
    return f"""<li id="lot_{lot_id}" class="js-lot ui-listings__lot" data-lotnumber="12" data-lotid="{lot_id}" data-saleid="{sale_id}"
        data-start="{start}" data-end="{end}"><a href="/classic-motoring/sale/{sale_id}/lot/{lot_id}?returnUrl=%2fx" title="{title}">
        <div class="img-holder" data-url="{image()}"></div><div class="ui-listings__intro"><h2>Lot 12</h2></div>
        <h3>{title}</h3><p class="ui-listings__lot-description"><EM>{note}</EM></p>
        <div class="ui-listings__body">{body}</div></a></li>"""


BW_PAST = """<table><tr><td>Classic Cars and Motorcycles inc. Modern Classics</td><td><a href="/classic-motoring/sale/5887">Wednesday, 9th December 2026</a></td></tr>
    <tr><td>Vintage and Classic Commercials</td><td><a href="/classic-motoring/sale/6087">Tuesday, 17th November 2026</a></td></tr>
    <tr><td>Classic Cars</td><td><a href="/classic-motoring/sale/5781">Wednesday, 10th December 2025</a></td></tr></table>"""
BW_HOME = """<article class="sale-card"><a class="sale-card__link" href="/classic-motoring/sale/6088"></a>
    <span class="sale-card__date-day">13</span><span class="sale-card__date-month">Jan</span>
    <h3 class="sale-card__title">Classic Cars and Motorcycles inc. Modern Classics</h3></article>
    <article class="sale-card"><a class="sale-card__link" href="/cars/sale/6127"></a><span class="sale-card__date-day">22</span>
    <span class="sale-card__date-month">Dec</span><h3 class="sale-card__title">Cars</h3></article>"""
BW = {
    "/sale/5887": bw_lot(5887, 934478, "1986 Lotus Elise S1", '<p class="cl-lot-hammer"><strong>Sale Price: <br></strong>&#xA3;8,702</p>',
                         note="Finished in Calypso Red")
    + bw_lot(5887, 934479, "1991 Lotus Elan SE Turbo", '<p class="cl-lot-hammer"><strong>Sale Price: <br></strong>&#xA3;4,480</p>')
    + bw_lot(5887, 934480, "1998 Lotus Elise", "<div>Est: £9,000-11,000</div>"),
    "/sale/6088": bw_lot(6088, 937020, "2001 Lotus Elise Sport", '<div class="ui-listings__lot-estimate"> Est: £40,000-45,000 </div>',
                         "2027-01-11T10:00:00+00:00", "2027-01-13T11:01:00+00:00")
    + bw_lot(6088, 937021, "2003 Lotus Elise", "<div>Est: £12,000-13,000 Current bid: £9,500 Bids: 2</div>",
             "2026-12-10T10:00:00+00:00", "2027-01-13T11:02:00+00:00"),
}


class BrightwellsTest(unittest.TestCase):
    def test_catalogue_without_the_model_answers_404(self):
        def fake(url, name, **kw):
            if "keyword=" in url:
                raise FetchError("Brightwells returned HTTP 404")
            return BW_HOME if url.endswith("/classic-motoring/") else BW_PAST
        with patch.object(brightwells, "fetch", side_effect=fake), patch.object(brightwells, "polite_sleep"), \
                patch("time.time", return_value=NOW):
            self.assertEqual(brightwells.search(CAR, ["GB"], 20).listings, [])

    def run_bw(self, **kw):
        pages = {"/sale/5887": BW["/sale/5887"], "/sale/6088": BW["/sale/6088"], "past-results": BW_PAST}
        pages.update(kw)
        pages["/classic-motoring/"] = BW_HOME
        return run(brightwells, pages)

    def test_sold_upcoming_and_live(self):
        res, urls = self.run_bw()
        rows = {r["id"]: r for r in res.listings}
        self.assertEqual(set(rows), {"brightwells:934478", "brightwells:937020", "brightwells:937021"})
        sold = rows["brightwells:934478"]
        self.assertEqual((sold["sale_state"], sold["price"], sold["price_type"], sold["sale_at"]),
                         ("sold", 8702, "sold", utc(2026, 12, 9, 11) + 11 * 60))
        self.assertEqual(sold["url"], "https://www.brightwells.com/classic-motoring/sale/5887/lot/934478")
        self.assertEqual((sold["color"], sold["seller"], sold["country"], sold["currency"]), ("Red", "Brightwells", "GB", "GBP"))
        recipe = json.loads(base64.b64decode(sold["image"].rsplit("/", 1)[1]))
        self.assertEqual(recipe["edits"]["resize"]["width"], 800)
        up = rows["brightwells:937020"]
        self.assertEqual((up["sale_state"], up["price"], up["price_type"], up["estimate"]),
                         ("upcoming", 40000, "estimate", "£40,000 - £45,000"))
        live = rows["brightwells:937021"]
        self.assertEqual((live["sale_state"], live["price"], live["price_type"]), ("live", 9500, "bid"))
        self.assertTrue(res.complete)
        self.assertTrue(all("keyword=Elise" in u for u in urls if "/sale/" in u))
        self.assertFalse(any("5781" in u or "6087" in u or "6127" in u for u in urls))

    def test_sold_without_price_old_sale_and_unsold(self):
        page = bw_lot(5887, 1, "1998 Lotus Elise", "<div>Sale Price: £ 1</div>", end="2025-10-01T10:00:00+00:00") + \
            bw_lot(5887, 2, "1998 Lotus Elise", "<div>Withdrawn</div>")
        rows, seen = brightwells.lots(page, "5887", CAR, NOW)
        self.assertEqual((rows, seen), ([], 2))

    def test_no_request_for_other_countries(self):
        with patch("sources.brightwells.fetch", side_effect=AssertionError("request made")):
            self.assertEqual(brightwells.search(CAR, ["FR"], 1).listings, [])

    def test_unrecognised_page_raises(self):
        with self.assertRaises(LayoutError):
            run(brightwells, {"past-results": "<html>x</html>", "/classic-motoring/": "<html>x</html>"})
        with self.assertRaises(LayoutError):
            self.run_bw(**{"/sale/5887": "<html>new</html>", "/sale/6088": "<html>new</html>"})

    def test_empty_search_is_fine(self):
        res, _ = self.run_bw(**{"/sale/5887": "No lots found", "/sale/6088": "No lots found"})
        self.assertEqual(res.listings, [])


if __name__ == "__main__":
    unittest.main()
