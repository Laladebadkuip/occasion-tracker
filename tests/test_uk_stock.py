import unittest
from unittest.mock import patch

from sources import allonwhite, hiltonmoss, hofmanns
from sources.base import LayoutError, BlockedError

CAR = {"make": "Lotus", "model": "Elise"}


class StockTest(unittest.TestCase):
    def scan(self, site, html):
        with patch("sources._uk_stock.http_get", return_value=html):
            return site.search(CAR, ["GB"], 1).listings

    def test_inventory(self):
        rows = self.scan(allonwhite, '<a href="/cars-for-sale/car/lotus-elise-s2/">Lotus Elise S2 Registered in 2001, blue &pound;18,750 View Details</a>')
        self.assertEqual((rows[0]["year"], rows[0]["price"], rows[0]["title"]), (2001, 18750, "Lotus Elise S2"))
        rows = self.scan(hiltonmoss, '<a href="/stock/details/1998-lotus-elise-series-1/591207">1998 Lotus Elise Series 1 Hilton &amp; Moss £34,995 1998 Azure Blue 8,300 Miles</a>')
        self.assertEqual((rows[0]["year"], rows[0]["mileage"]), (1998, 13358))
        other = '<h4>£67,950</h4>Lotus Exige 2019 | 25494 miles<a href="/car/lotus-exige-2/">View details</a>'
        self.assertEqual(self.scan(hofmanns, other), [])
        rows = self.scan(hofmanns, other + '<h4>£25,995</h4>Lotus Elise 2009 | 4000 miles<a href="/car/lotus-elise/">View details</a>')
        self.assertEqual((rows[0]["year"], rows[0]["price"]), (2009, 25995))

    def test_empty_vs_failed(self):
        self.assertEqual(self.scan(allonwhite, "No vehicles available"), [])
        with self.assertRaises(LayoutError):
            self.scan(allonwhite, "<body>Unknown page</body>")
        with self.assertRaises(BlockedError):
            self.scan(hiltonmoss, "Verify you are human")
