"""Offline parser test. Fixtures follow the shapes documented by public Gaspedaal scrapers
(Dutch-keyed listing dicts in __NEXT_DATA__, and a JSON-LD ItemList of schema.org Car items)."""
import json
import unittest

from sources import gaspedaal as src

AD = {
    "ad_id": 126973166, "url": "https://www.autotrack.nl/a/lotus-elise-benzine-2008-59900855",
    "price": {"totaal": 42950, "totaal_inclusief_btw": True},
    "photos": [{"foto_klein": "https://cdn.gaspedaal.nl/images/small/abc.jpg",
                "foto_groot": "https://cdn.gaspedaal.nl/images/large/abc.jpg"}],
    "car_data": {"algemeen": {"merknaam": "Lotus", "modelnaam": "Elise", "uitvoering": "1.8 S2 111R",
                              "brandstofsoort": "Benzine", "transmissietype": "Handgeschakeld"},
                 "geschiedenis": {"kilometerstand": 61000, "bouwjaar": 2008},
                 "motor": {"vermogen_pk": 192}},
    "provider": {"soort_slug": "dealer", "aanbiedergegevens": {"naam": "Sportscars NL", "plaatsnaam": "Utrecht"}},
    "portals": [{"portaal_beschrijving": "AutoTrack", "klik_url": "https://api.gaspedaal.nl/redirect/vehicle/1"}],
}
AD2 = dict(AD, ad_id=5, url="", portals=[{"klik_url": "/api/proxy/redirect/vehicle/5"}])
NEXT_HTML = ('<html><script id="__NEXT_DATA__" type="application/json">'
             + json.dumps({"props": {"pageProps": {"searchResult": {"total": 2, "ads": [AD, AD2]}}}})
             + "</script></html>")

LD = {"@context": "https://schema.org", "@type": "ItemList", "numberOfItems": 1, "itemListElement": [
    {"@type": "ListItem", "position": 1, "item": {
        "@type": "Car", "name": "Lotus Elise 1.8 S2", "url": "https://www.gaspedaal.nl/lotus/elise#138767501",
        "image": "https://cdn.gaspedaal.nl/images/large/645c.jpg", "brand": {"@type": "Brand", "name": "Lotus"},
        "model": "Elise", "vehicleModelDate": "2003", "fuelType": "Benzine", "vehicleTransmission": "Handgeschakeld",
        "mileageFromOdometer": {"@type": "QuantitativeValue", "value": 88000, "unitCode": "KMT"},
        "offers": {"@type": "Offer", "price": 31950, "priceCurrency": "EUR",
                   "seller": {"@type": "AutoDealer", "name": "Classic Dealer",
                              "address": {"addressLocality": "Zwolle"}}}}}]}
LD_HTML = '<html><script type="application/ld+json">' + json.dumps(LD) + "</script></html>"


class T(unittest.TestCase):
    def test_next_data(self):
        items, total = src.parse_page(NEXT_HTML, "https://www.gaspedaal.nl/lotus/elise?srt=dt-d")
        self.assertEqual(total, 2)
        l = items[0]
        self.assertEqual(l["id"], "gaspedaal:126973166")
        self.assertEqual(l["url"], AD["url"])  # original portal listing
        self.assertEqual((l["title"], l["version"]), ("Lotus Elise", "1.8 S2 111R"))
        self.assertEqual((l["price"], l["year"], l["mileage"]), (42950, 2008, 61000))
        self.assertEqual(l["image"], "https://cdn.gaspedaal.nl/images/large/abc.jpg")
        self.assertEqual((l["seller"], l["city"], l["country"], l["power"]), ("Sportscars NL", "Utrecht", "NL", "192 pk"))
        self.assertEqual(items[1]["url"], "https://www.gaspedaal.nl/api/proxy/redirect/vehicle/5")

    def test_json_ld(self):
        items, _ = src.parse_page(LD_HTML)
        l = items[0]
        self.assertEqual(l["id"], "gaspedaal:138767501")
        self.assertEqual((l["price"], l["year"], l["mileage"]), (31950, 2003, 88000))
        self.assertEqual((l["seller"], l["city"], l["gear"]), ("Classic Dealer", "Zwolle", "Handgeschakeld"))

    def test_layout_change(self):
        with self.assertRaises(src.FetchError):
            src.parse_page("<html><body>nothing</body></html>")

    def test_url(self):
        url = src.build_search_url({"make": "Lotus", "model": "Elise",
                                    "filters": {"price_to": 50000, "year_from": 2001, "fuel": ["B"]}}, ["NL"], 2)
        self.assertTrue(url.startswith("https://www.gaspedaal.nl/lotus/elise/benzine?"))
        for part in ("pmax=50000", "bmin=2001", "srt=dt-d", "page=2"):
            self.assertIn(part, url)


if __name__ == "__main__":
    unittest.main()
