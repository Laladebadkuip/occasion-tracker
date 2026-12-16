"""Offline parser test. Fixture is hand-built from AutoScout24's documented __NEXT_DATA__ shape."""
import json
import unittest

from sources import autoscout24 as src

LISTING = {
    "id": "abc-123", "url": "/offers/lotus-elise-sport-220-abc-123",
    "images": ["https://prod.pictures.autoscout24.net/listing-images/abc.jpg/250x188.webp"],
    "price": {"priceFormatted": "€ 42,950"},
    "vehicle": {"make": "Lotus", "model": "Elise", "modelVersionInput": "Sport 220", "fuel": "Gasoline",
                "transmission": "Manual", "mileageInKm": "18,000 km"},
    "tracking": {"price": "42950", "mileage": "18000", "firstRegistration": "04-2019"},
    "location": {"countryCode": "NL", "city": "Utrecht"},
    "seller": {"type": "Dealer", "companyName": "Sportscars NL"},
}
HTML = ('<html><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps({"props": {"pageProps": {"listings": [LISTING], "numberOfResults": 1, "numberOfPages": 1}}})
        + "</script></html>")


class T(unittest.TestCase):
    def test_parse(self):
        items, total, pages = src.parse_page(HTML)
        self.assertEqual(total, 1)
        l = items[0]
        self.assertEqual(l["id"], "autoscout24:abc-123")
        self.assertEqual(l["price"], 42950)
        self.assertEqual(l["year"], 2019)
        self.assertEqual(l["mileage"], 18000)
        self.assertTrue(l["url"].startswith("https://www.autoscout24.com/offers/"))
        self.assertTrue(l["image"].endswith("/720x540.webp"))

    def test_url(self):
        url = src.build_search_url({"make": "Lotus", "model": "Elise", "filters": {"price_to": 50000, "gear": ["M"]}},
                                   ["NL", "DE"])
        self.assertIn("/lst/lotus/elise?", url)
        self.assertIn("cy=NL,D", url)
        self.assertIn("priceto=50000", url)


if __name__ == "__main__":
    unittest.main()
