"""Offline tests for the Marktplaats source."""
import json
import unittest
import urllib.parse
from unittest import mock

from sources import _adevinta, marktplaats as src
from tests._adevinta_fixture import listing


class T(unittest.TestCase):
    def test_parse(self):
        raw = listing(host="marktplaats", item="m2374958932", title="Lotus Exige 1.8-16V S2 2005",
                      cents=4100000, model="Exige", city="Sliedrecht", cc="NL")
        items, total = src.parse_page({"listings": [raw], "totalResultCount": 22})
        l = items[0]
        self.assertEqual(total, 22)
        self.assertEqual(l["id"], "marktplaats:m2374958932")
        self.assertTrue(l["url"].startswith("https://www.marktplaats.nl/v/auto-s/lotus/m2374958932"))
        self.assertEqual(l["price"], 41000)
        self.assertEqual((l["country"], l["city"], l["seller"]), ("NL", "Sliedrecht", "Autohandel Aalst"))

    def test_url(self):
        url = src.build_search_url({"make": "Mercedes", "model": "SL", "filters": {"km_to": 80000, "fuel": ["B", "D"]}})
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertTrue(url.startswith("https://www.marktplaats.nl/lrp/api/search?"))
        self.assertEqual(q["l2CategoryIds[]"], ["130"])
        self.assertEqual(q["query"], ["SL"])           # model id unknown offline -> free text
        self.assertNotIn("attributesById[]", q)        # two fuels -> left to apply_filters
        self.assertIn("mileage:null:80000", q["attributeRanges[]"])
        self.assertNotIn("attributesByKey[]", q)

    def test_search_pages(self):
        full = {"listings": [listing(item=f"m{i}") for i in range(100)], "totalResultCount": 150}
        rest = {"listings": [listing(item=f"m{i}") for i in range(100, 150)], "totalResultCount": 150}
        pages = iter([json.dumps(full), json.dumps(rest)])
        with mock.patch.object(_adevinta, "http_get", lambda url, **kw: next(pages)), \
                mock.patch.object(_adevinta, "polite_sleep"):
            res = src.search({"make": "Lotus", "model": "Elise", "filters": {}}, ["NL"], 5)
        self.assertEqual((len(res.listings), res.total, res.complete), (150, 150, True))


if __name__ == "__main__":
    unittest.main()
