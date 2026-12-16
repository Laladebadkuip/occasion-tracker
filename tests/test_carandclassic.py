"""Offline parser test. Values come from the live /list/0/lotus%20elise/ page (Dec 2026); the markup is a
simplified stand-in because the real card markup could not be retrieved verbatim."""
import unittest
from unittest import mock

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

    def test_url(self):
        self.assertEqual(src.build_search_url({"make": "Lotus", "model": "Elise"}, 2),
                         "https://www.carandclassic.com/list/0/lotus%20elise/?page=2")


if __name__ == "__main__":
    unittest.main()
