"""Offline parser test for PistonHeads.

Advert field names follow PistonHeads' GraphQL "Advert" type as exposed in scraper output
(headline, price, currencyCode, year, fullSizeImageUrls, seller{location,name,sellerType},
specificationData{mileage,fuelType,transmissionType,enginePower}). Values are taken from
real adverts seen on /buy/lotus/elise-s2 (Dec 2026).
"""
import json
import unittest

from sources import pistonheads as src

ADVERT = {
    "__typename": "Advert", "id": "21380948", "headline": "Lotus Elise 1.8 111S 2dr", "price": 19995,
    "currencyCode": "GBP", "year": 2003, "isPriceOnApplication": False, "isPriceOnAuction": False,
    "makeAnalyticsName": "Lotus", "modelAnalyticsName": "Elise S2", "auctionDetails": None,
    "fullSizeImageUrls": ["https://img.pistonheads.com/Fullsize/lotus/elise/1-8-111s/1.jpg"],
    "seller": {"__typename": "Seller", "id": "1", "location": "North Lincolnshire, United Kingdom",
               "name": "Example Sports Cars", "sellerType": "Trade"},
    "specificationData": {"__typename": "SpecificationData", "mileage": 69879, "fuelType": "Petrol",
                          "transmissionType": "Manual", "enginePower": 160, "engineSize": 1796},
}
SPONSORED_OTHER_MODEL = dict(ADVERT, id="20899248", headline="Lotus Eletre 112kWh SUV 5dr Electric Auto 4WD",
                             price=54800, modelAnalyticsName="Eletre")

flight = '0:["$","div",null,{}]\n5:' + json.dumps({"adverts": [ADVERT, SPONSORED_OTHER_MODEL]}) + "\n"
FLIGHT_HTML = ("<html><body><h1>We have 27 used Lotus Elise S2 cars</h1>"
               "<script>self.__next_f.push(" + json.dumps([1, flight]) + ")</script></body></html>")

CARDS_HTML = """<html><body><p>28 Lotus Elise S2 cars found</p>
<a href="https://www.pistonheads.com/buy/listing/20946498"><img src="https://img.pistonheads.com/processed-advert-images/20946498/1.jpg">
<span>Sponsored</span><span>&pound;19,990</span><span>Lotus Elise 1.8 2dr</span><span>2002</span><span>Convertible</span>
<span>75,000 miles</span><span>1.8L 122BHP</span><span>Manual</span><span>Petrol</span><span>Norwich</span><span>Trade seller</span></a>
<a href="/buy/listing/20937163"><span>&pound;22,995</span><span>2009 LOTUS ELISE S</span><span>2009</span>
<span>47,000 miles</span><span>Trowbridge</span><span>Private seller</span></a>
<a href="/buy/search?make-id=10&model-id=169">Search 28 cars</a></body></html>"""

LANDING = """<a href="https://www.pistonheads.com/buy/search?make-id=10">Search 283 cars</a>
<a href="https://www.pistonheads.com/buy/lotus/eletre">Eletre</a><a href="https://www.pistonheads.com/buy/lotus/elise-s1">Elise S1</a>
<a href="https://www.pistonheads.com/buy/lotus/elise-s2">Elise S2</a><a href="https://www.pistonheads.com/buy/lotus/year/1998">1998</a>"""


class T(unittest.TestCase):
    def test_flight_data(self):
        items, total = src.parse_page(FLIGHT_HTML)
        self.assertEqual(total, 27)
        self.assertEqual(len(items), 2)
        l = items[0]
        self.assertEqual(l["id"], "pistonheads:21380948")
        self.assertEqual(l["url"], "https://www.pistonheads.com/buy/listing/21380948")
        self.assertEqual((l["price"], l["currency"], l["year"]), (19995, "GBP", 2003))
        self.assertEqual(l["mileage"], round(69879 * 1.609344))
        self.assertEqual((l["title"], l["version"]), ("Lotus Elise S2", "Lotus Elise 1.8 111S 2dr"))
        self.assertEqual((l["city"], l["country"], l["gear"], l["power"]), ("North Lincolnshire", "GB", "Manual", "160 bhp"))
        self.assertTrue(l["image"].startswith("https://img.pistonheads.com/"))
        car = {"make": "Lotus", "model": "Elise"}
        self.assertTrue(src._keep_on_model_page(car, items[0]))
        self.assertFalse(src._keep_on_model_page(car, items[1]))

    def test_cards_fallback(self):
        items, total = src.parse_page(CARDS_HTML, title_hint="Lotus Elise S2")
        self.assertEqual(total, 28)
        self.assertEqual(len(items), 2)
        a, b = items
        self.assertEqual((a["price"], a["year"], a["mileage"]), (19990, 2002, round(75000 * 1.609344)))
        self.assertEqual((a["fuel"], a["gear"], a["seller"]), ("Petrol", "Manual", "Trade seller"))
        self.assertEqual(a["version"], "Lotus Elise 1.8 2dr")
        self.assertIn("img.pistonheads.com", a["image"])
        self.assertEqual((b["price"], b["year"], b["seller"]), (22995, 2009, "Private seller"))
        self.assertEqual(b["version"], "2009 LOTUS ELISE S")

    def test_landing(self):
        self.assertEqual(src.make_id(LANDING), "10")
        self.assertEqual(src.model_pages(LANDING, "lotus", "Elise"), ["elise-s1", "elise-s2"])
        url = src.search_url("10", {"make": "Lotus", "model": "Elise", "filters": {"price_to": 30000}})
        self.assertIn("make-id=10", url)
        self.assertIn("keywords=Elise", url)
        self.assertIn("price=0&price=30000", url)


if __name__ == "__main__":
    unittest.main()
