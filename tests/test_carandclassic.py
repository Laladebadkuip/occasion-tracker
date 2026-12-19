"""Offline parser test. Values come from the live /list/0/lotus%20elise/ page (Dec 2026); the markup is a
simplified stand-in because the real card markup could not be retrieved verbatim."""
import unittest
from unittest import mock

import exterior
from sources import carandclassic as src

A = "https://assets.carandclassic.com/uploads"


def card(href, title, specs, price, flag, img, seller="", city=""):
    return (f'<article><div>{seller}</div><div><img src="https://flags.example/{flag}.png">{city}</div>'
            f'<a href="{href}"><img src="{img}"></a><a href="{href}"><h3>{title}</h3></a>'
            f'<p>{" · ".join(f"<span>{s}</span>" for s in specs)}</p><strong>{price}</strong></article>')


HTML = ("<html><body><p>81 adverts</p>"
        + card("/car/C2249243", "2001 Lotus Elise S2 (2001 - 2011) Roadster",
               ["1796cc", "Petrol", "59,118 miles", "Manual", "5 speed", "RHD"], "£17,495", "GB",
               f"{A}/traders/thumbnails/ccts6515_1737713883.jpg", "Auto Classica Storage Ltd", "Newport Pagnell")
        + card("/car/C1991245", "Lotus Europa S", ["Petrol", "13,650 kilometres", "Manual"], "€49,900", "BE",
               f"{A}/traders/thumbnails/ccts6673_1755507764.jpg")
        + card("/car/C2196768", "Opel Speedster Turbo", ["Petrol", "3,865 kilometres"], "€48,000", "DK",
               f"{A}/traders/thumbnails/ccts6955_1778666071.jpg")
        + card("/car/C2248937", "1997 Lotus Elise 111S S1", ["1796cc", "Petrol", "97,400 km", "Manual", "LHD"],
               "€32,000", "FR", f"{A}/cars/lotus/C2248937/1997-lotus-elise-1.jpg?fit=crop&amp;h=600&amp;w=800")
        + card("/l/C2235174", "2000 Lotus Elise S1", ["1800cc", "Petrol", "56,000 miles", "Manual"], "POA", "GB",
               f"{A}/cars/lotus/C2235174/2000-lotus-elise-6af7c1ee70efc.jpg")
        + card("/auctions/2004-lotus-elise-111s-4aD9x7", "2004 Lotus Elise 111S", ["115,089 miles"], "£1,100", "GB",
               f"{A}/new/38458694/lotus-1.jpg")
        + "</body></html>")


class T(unittest.TestCase):
    def test_parse(self):
        items, total = src.parse_page(HTML)
        self.assertEqual(total, 81)
        self.assertEqual(len(items), 6)
        a = items[0]
        self.assertEqual(a["id"], "carandclassic:C2249243")
        self.assertEqual(a["url"], "https://www.carandclassic.com/car/C2249243")
        self.assertEqual(a["title"], "2001 Lotus Elise S2 (2001 - 2011) Roadster")
        self.assertEqual((a["price"], a["currency"], a["year"], a["country"]), (17495, "GBP", 2001, "GB"))
        self.assertEqual((a["fuel"], a["gear"], a["mileage"]), ("Petrol", "Manual", 95141))
        self.assertIsNone(a["image"])  # trader logo is not a car photo
        fr = items[3]
        self.assertEqual((fr["price"], fr["currency"], fr["mileage"], fr["country"]), (32000, "EUR", 97400, "FR"))
        self.assertTrue(fr["image"].startswith(f"{A}/cars/lotus/C2248937/") and "&h=600" in fr["image"])
        self.assertIsNone(items[4]["price"])  # POA
        self.assertEqual(items[5]["version"], "Auction (current bid)")
        self.assertEqual(items[5]["id"], "carandclassic:2004-lotus-elise-111s-4aD9x7")

    def test_search(self):
        with mock.patch.object(src, "http_get", return_value=HTML), mock.patch.object(src, "polite_sleep"):
            res = src.search({"make": "Lotus", "model": "Elise"}, ["GB", "FR", "BE"], max_pages=3)
        # Europa/Opel dropped by text match, POA dropped, DK not selected
        self.assertEqual([l["id"] for l in res.listings],
                         ["carandclassic:C2249243", "carandclassic:C2248937", "carandclassic:2004-lotus-elise-111s-4aD9x7"])

    def test_search_paint(self):
        page = HTML.replace("</p><strong>€32,000", "</p><dl><dt>Couleur:</dt><dd>Gris</dd></dl><strong>€32,000")
        items, _ = src.parse_page(page)
        self.assertEqual((items[3]["color"], items[3]["color_rank"]), ("Gray", exterior.FEED))
        self.assertNotIn("color", items[0])

    def test_detail_paint_rows(self):
        # Labels and values are from the published C2055279 and C2201914 details.
        for heading, label, value, expected in (
            ("Advert Details", "Colour", "Blue", "Blue"),
            ("Détails de l’annonce", "Couleur", "Bleu", "Blue"),
            ("Anzeigen Details", "Farbe", "Weiß", "White"),
        ):
            with self.subTest(heading=heading):
                page = (f"<h1>Lotus Elise</h1><h2>{heading}</h2>"
                        f"<dl><dt>{label}:</dt><dd>{value}</dd></dl>"
                        "<h2>Gallery</h2><p>Colour: Green</p>")
                self.assertEqual(src.parse_detail_paint(page), (expected, exterior.DETAIL))

    def test_detail_manufacturer_paint(self):
        page = ("<h1>Lotus Elise</h1><h2>Advert Details</h2><dl>"
                "<dt>Colour</dt><dd>Red</dd><dt>Manufacturer colour</dt><dd>New Aluminium</dd></dl>")
        self.assertEqual(src.parse_detail_paint(page), ("Silver", exterior.DETAIL))

    def test_auction_paint_row_can_be_two_tone(self):
        page = ("<h1>2003 Lotus Elise Type 23</h1><h3>Auction Details</h3>"
                "<ul><li>Colour Cream &amp; Green</li><li>Make Lotus</li></ul>")
        self.assertEqual(src.parse_detail_paint(page), ("", exterior.DETAIL))
        page = ("<h1>Lotus Elise</h1><h1>The Condition</h1>"
                "<ul><li>Yellow paintwork in good order</li><li>Black alloy wheels</li></ul>")
        self.assertEqual(src.parse_detail_paint(page), ("Yellow", exterior.DESCRIPTION))

    def test_detail_fact_list_and_description(self):
        page = ("<h1>Lotus Elise</h1><ul><li>1989</li><li>Blue</li><li>Dealer</li></ul>"
                "<h2>Description</h2><p>Fitted with gray leather.</p>")
        self.assertEqual(src.parse_detail_paint(page), ("Blue", exterior.DETAIL))
        page = ("<h1>Lotus Elise</h1><h2>Description</h2><p><strong>Couleur extérieure:</strong> Bleu"
                "<br>Intérieur noir et bleu</p><h2>Similar</h2><p>Colour: Red</p>")
        self.assertEqual(src.parse_detail_paint(page), ("Blue", exterior.DESCRIPTION))
        self.assertIsNone(src.parse_detail_paint("<h1>Lotus Elise</h1><h2>Similar</h2>"
                                                 "<h3>Advert Details</h3><p>Colour: Red</p>"))

    def test_detail_title_fallback(self):
        page = ("<title>1999 Lotus Elise Blue Manual, 5 speed Left Hand Drive in Nanterre, France "
                "- For Sale | Car &amp; Classic</title><h1>1999 LOTUS Elise S1 111S LHD</h1>")
        self.assertEqual(src.parse_detail_paint(page), ("Blue", exterior.TITLE))
        self.assertEqual(src.parse_detail_paint(page + "<h2>Description</h2><p>Painted in Ardent Red</p>"),
                         ("Red", exterior.DESCRIPTION))
        self.assertIsNone(src.parse_detail_paint(page.replace("Blue ", "").replace("Nanterre", "Black Forest")))
        self.assertIsNone(src.parse_detail_paint(page.replace("Car &amp; Classic", "Other site")))

    def test_url(self):
        self.assertEqual(src.build_search_url({"make": "Lotus", "model": "Elise"}, 2),
                         "https://www.carandclassic.com/list/0/lotus%20elise/?page=2")


if __name__ == "__main__":
    unittest.main()
