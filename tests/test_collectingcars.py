"""Offline parser test for Collecting Cars.

Hit field names follow the Algolia records Collecting Cars embeds in /buy (listingStage,
currentBid, currencyCode, dtStageEndsUTC, countryCode, mainImageUrl, features{...}) as
seen in scraper output. Lot values mirror real live lots seen on /buy?query=lotus (Dec 2026).
"""
import datetime as dt
import json
import unittest

from sources import collectingcars as src

UK_LOT = {
    "objectID": "91001", "auctionId": 91001, "title": "1977 Lotus Esprit S1 - Ex Colin Chapman",
    "slug": "1977-lotus-esprit-s1-2", "listingStage": "live", "saleFormat": "auction", "lotType": "car",
    "currentBid": 3433, "currencyCode": "gbp", "dtStageEndsUTC": "2026-12-20T19:00:00+00:00",
    "location": "Manchester", "countryCode": "GB", "regionCode": "UK", "vendorType": "private",
    "mainImageUrl": "https://images.collectingcars.com/091001/IMG_0001.jpg", "makeName": "Lotus",
    "modelName": "Esprit", "variantName": "S1", "noReserve": False,
    "features": {"driveSide": "RHD", "fuelType": "Petrol", "mileage": "48,000 Miles (Indicated)",
                 "modelYear": "1977", "transmission": "Manual"},
}
BAHRAIN_LOT = dict(UK_LOT, objectID="91002", auctionId=91002, title="2009 Lotus Exige S 240",
                   slug="2009-lotus-exige-s-240", currentBid=20000, currencyCode="usd", location="Bahrain",
                   countryCode="BH")
SOLD_LOT = dict(UK_LOT, objectID="91003", auctionId=91003, slug="2004-lotus-elise-111r", listingStage="sold")

NEXT_HTML = ('<html><script id="__NEXT_DATA__" type="application/json">'
             + json.dumps({"props": {"pageProps": {"serverState": {"initialResults": {"production_cars": {
                 "results": [{"hits": [UK_LOT, BAHRAIN_LOT, SOLD_LOT], "nbHits": 3, "nbPages": 1}]}}}}}})
             + "</script></html>")

CARD_HTML = """<a href="/for-sale/1977-lotus-esprit-s1-2"><img src="https://images.collectingcars.com/091001/IMG_0001.jpg">
<h3>1977 Lotus Esprit S1 - Ex Colin Chapman</h3><span>Current bid</span><span>&pound;3,433</span>
<span>4 days</span><span>Manchester, United Kingdom</span><span>10 bids</span></a>
<a href="/for-sale/2009-lotus-exige-s-240"><h3>2009 Lotus Exige S 240</h3><span>US$20,000</span>
<span>39:33:15</span><span>Bahrain</span></a>"""


class T(unittest.TestCase):
    def test_hits(self):
        items, nb = src.parse_page(NEXT_HTML)
        self.assertEqual(nb, 1)
        self.assertEqual(len(items), 2)  # sold lot dropped
        l = items[0]
        self.assertEqual(l["id"], "collectingcars:91001")
        self.assertEqual(l["url"], "https://collectingcars.com/for-sale/1977-lotus-esprit-s1-2")
        self.assertEqual((l["price"], l["currency"], l["year"]), (3433, "GBP", 1977))
        self.assertEqual(l["version"], "Auction, ends 20 Dec · S1 · RHD")
        self.assertEqual(l["mileage"], round(48000 * 1.609344))
        self.assertEqual((l["country"], l["city"], l["seller"]), ("GB", "Manchester", "Private seller"))
        self.assertEqual(items[1]["currency"], "USD")

    def test_cards(self):
        now = dt.datetime(2026, 12, 16, 12, 0, tzinfo=dt.timezone.utc)
        items = src.parse_cards(CARD_HTML, now=now)
        self.assertEqual(len(items), 2)
        a, b = items
        self.assertEqual((a["title"], a["price"], a["currency"]), ("1977 Lotus Esprit S1 - Ex Colin Chapman", 3433, "GBP"))
        self.assertEqual((a["country"], a["city"]), ("GB", "Manchester"))
        self.assertEqual(a["version"], "Auction, ends 20 Dec")
        self.assertEqual((b["price"], b["currency"], b["country"]), (20000, "USD", ""))

    def test_url(self):
        url = src.build_url({"make": "Lotus", "model": "Elise"}, 2)
        self.assertIn("query=Lotus+Elise", url)
        self.assertIn("refinementList%5BlistingStage%5D%5B0%5D=live", url)
        self.assertIn("page=2", url)



class InstantSearchTests(unittest.TestCase):
    def test_query_results_beat_featured_blobs(self):
        from tests._fixtures_dumps import COLLECTINGCARS_IS
        items, nb = src.parse_page(COLLECTINGCARS_IS)
        self.assertEqual([i["title"] for i in items], ["2009 Lotus Exige S 240", "1977 Lotus Esprit S1 - Ex Colin Chapman"])
        self.assertEqual((items[1]["country"], items[1]["currency"], items[0]["mileage"]), ("GB", "GBP", 26460))
        self.assertEqual(nb, 1)
        # real result for "Lotus Elise": live Lotus lots exist, but none is an Elise
        self.assertFalse([i for i in items if "elise" in i["title"].lower()])

if __name__ == "__main__":
    unittest.main()
