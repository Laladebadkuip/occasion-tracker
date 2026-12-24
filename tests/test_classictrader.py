"""Offline parser test. Values come from the live NL result page for Lotus Elise (Dec 2026); the markup
is a simplified stand-in because the real card markup could not be retrieved verbatim."""
import unittest
from unittest import mock

from sources import classictrader as src

CDN = "https://cdn.classic-trader.com/I/images/300_225_inset/vehicle_ad_standard_image_"


def card(path, img, flag, lines):
    body = "".join(f"<span>{l}</span>" for l in lines[1:])
    return (f'<article class="card"><a href="{path}"><img src="{CDN}{img}.jpg" alt=""></a>'
            f'<a href="{path}"><h3><span>{lines[0]}</span></h3></a>{body}'
            f'<img src="/_astro/images/flags/{flag}.svg" alt="{flag}"></article>')


HTML = ("<html><body><h1>Lotus Elise (11 aanbiedingen)</h1><p>11 aanbiedingen gevonden voor je zoekopdracht</p>"
        + card("/nl/oldtimer/advertentie/lotus/elise/elise/2002/471228", "fe73c480", "de",
               ["2002 | Lotus Elise", "Elise Serie 2", "€ 43.900", "Kilometerstand", "51.087 km",
                "Vermogen (kW/pk)", "90 / 122 kW/pk", "Verkoper"])
        + card("/nl/oldtimer/advertentie/lotus/elise/elise-111/1999/473981", "855b8be8", "nl",
               ["1999 | Lotus Elise 111", "Lotus Elise | 1999 | Route 66 Auctions - For sale by auction. Estimate 13800 EUR",
                "Kilometerstand", "Niet voorzien", "Veilinghuis"])
        + card("/nl/oldtimer/advertentie/lotus/elise/elise-111/1998/466432", "c69e540c", "gb",
               ["1998 | Lotus Elise 111", "€ 41.818", "Kilometerstand", "8.300 mi", "Verkoper"])
        + card("/nl/oldtimer/advertentie/lotus/elise/elise-111/1998/442856", "1eb0ef4e", "it",
               ["1998 | Lotus Elise 111", "Trophy car", "Prijs op aanvraag", "Kilometerstand", "2.200 km", "Verkoper"])
        + "</body></html>")


class T(unittest.TestCase):
    def test_parse(self):
        items, total = src.parse_page(HTML)
        self.assertEqual(total, 11)
        self.assertEqual(len(items), 4)
        a = items[0]
        self.assertEqual(a["id"], "classictrader:471228")
        self.assertEqual(a["url"], "https://www.classic-trader.com/nl/oldtimer/advertentie/lotus/elise/elise/2002/471228")
        self.assertEqual((a["title"], a["version"]), ("Lotus Elise", "Elise Serie 2"))
        self.assertEqual((a["price"], a["currency"], a["year"], a["mileage"]), (43900, "EUR", 2002, 51087))
        self.assertEqual((a["country"], a["power"], a["seller"]), ("DE", "122 hp", "Dealer"))
        self.assertIn("/640_480_inset/", a["image"])
        auction = items[1]
        self.assertEqual(auction["price"], 13800)
        self.assertTrue(auction["version"].startswith("Auction"))
        self.assertEqual(auction["seller"], "Auction house")
        self.assertEqual(items[2]["mileage"], 13358)   # 8,300 mi
        self.assertIsNone(items[3]["price"])           # price on request

    def test_search_filters_country_and_por(self):
        with mock.patch.object(src, "http_get", return_value=HTML), mock.patch.object(src, "polite_sleep"):
            res = src.search({"make": "Lotus", "model": "Elise"}, ["NL", "DE"], max_pages=2)
        self.assertEqual([l["country"] for l in res.listings], ["DE", "NL"])
        self.assertTrue(res.complete)

    def test_price_formats(self):
        for text, price in (("€ 55,000", 55000), ("€ 55k", 55000), ("55 K €", 55000), ("€ 55,5k", 55500),
                            ("€ 55.000,00", 55000), ("€ 55.000,-", 55000), ("€ 43 900.", 43900),
                            ("55,000 €", 55000), ("€ 55,00", 55), ("55,00 €", 55), ("€ 900\nkm", 900),
                            ("Estimate 55.000,00 EUR", 55000)):
            with self.subTest(text):
                self.assertEqual(src._price(text)[0], price)

    def test_page_links_are_no_auction(self):
        for text in ("Verkoper € 1.000 Veilingen", "Pastazzurro, never auctioneered € 1.000", "Bekijk alle auctions"):
            self.assertFalse(src._price(text)[1], text)
        for text in ("Veilinghuis", "For sale by auction", "Auction house"):
            self.assertTrue(src._price(text)[1], text)

    def test_false_price_is_unknown(self):
        page = card("/nl/oldtimer/advertentie/lotus/exige/exige/2004/473903", "b01026a6", "fr",
                    ["2004 | Lotus Exige", "LHD", "€ 55", "Verkoper"]) + "<footer>Veilingen</footer>"
        (row,), _ = src.parse_page(page)
        self.assertIsNone(row["price"])
        self.assertNotIn("auction", row)

    def test_url(self):
        self.assertEqual(src.build_search_url({"make": "Lotus", "model": "Elise"}, 2),
                         "https://www.classic-trader.com/nl/oldtimer/zoeken/lotus/elise?page=2")


if __name__ == "__main__":
    unittest.main()
