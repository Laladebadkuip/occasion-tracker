"""Offline tests for the 2dehands source (and the shared Adevinta helper)."""
import json
import unittest
import urllib.parse
from unittest import mock

from sources import _adevinta, twodehands as src
from tests._adevinta_fixture import listing


class T(unittest.TestCase):
    def test_parse(self):
        items, total = src.parse_page({"listings": [listing()], "totalResultCount": 38})
        self.assertEqual(total, 38)
        l = items[0]
        self.assertEqual(l["id"], "twodehands:m2468214351")
        self.assertEqual(l["url"], "https://www.2dehands.be/v/auto-s/lotus/m2468214351-lotus-elise-1-8i-16v")
        self.assertEqual(l["price"], 20990)
        self.assertEqual(l["year"], 2001)
        self.assertEqual(l["mileage"], 74500)
        self.assertEqual(l["fuel"], "Benzine")
        self.assertEqual(l["gear"], "Handgeschakeld")
        self.assertEqual((l["country"], l["city"]), ("BE", "Aalst"))
        self.assertTrue(l["image"].startswith("https://images.2dehands.com/") and l["image"].endswith("$_83.jpg"))

    def test_missing_fields(self):
        items, _ = src.parse_page({"listings": [{"itemId": "m1", "title": "Lotus", "priceInfo": {"priceCents": 0}}]})
        l = items[0]
        self.assertIsNone(l["price"]); self.assertIsNone(l["year"]); self.assertIsNone(l["image"])
        self.assertEqual(l["url"], "https://link.2dehands.be/m1")

    def test_url(self):
        url = src.build_search_url({"make": "Lotus", "model": "Elise",
                                    "filters": {"price_to": 50000, "year_from": 2001, "gear": ["M"], "fuel": ["B"]}})
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertTrue(url.startswith("https://www.2dehands.be/lrp/api/search?"))
        self.assertEqual(q["l1CategoryId"], ["91"])
        self.assertEqual(q["l2CategoryIds[]"], ["127"])
        self.assertEqual(set(q["attributesById[]"]), {"10817", "473", "535"})
        self.assertIn("PriceCents:null:5000000", q["attributeRanges[]"])
        self.assertIn("constructionYear:2001:null", q["attributeRanges[]"])
        self.assertEqual((q["sortBy"], q["sortOrder"]), (["SORT_INDEX"], ["DECREASING"]))
        self.assertEqual(q["attributesByKey[]"], ["Language:all-languages"])

    def test_search_resolves_model_from_facets(self):
        facets = [{"key": "model", "type": "AttributeGroupFacet", "attributeGroup": [
            {"attributeValueKey": "Golf", "attributeValueId": 999, "attributeValueLabel": "Golf"}]}]
        pages = [json.dumps({"listings": [], "totalResultCount": 0, "facets": facets}),
                 json.dumps({"listings": [listing(title="Volkswagen Golf GTI", model="Golf")], "totalResultCount": 1})]
        calls = []
        def fake(url, **kw):
            calls.append(url)
            return pages[len(calls) - 1]
        _adevinta._model_cache.clear()
        with mock.patch.object(_adevinta, "http_get", fake), mock.patch.object(_adevinta, "polite_sleep"):
            res = src.search({"make": "Volkswagen", "model": "Golf", "filters": {}}, ["BE"], 3)
        self.assertIn("attributesById%5B%5D=999", calls[1])
        self.assertEqual(len(res.listings), 1)
        self.assertTrue(res.complete)

    def test_unknown_make_uses_text_and_filters(self):
        page = json.dumps({"listings": [listing(), listing(item="m2", title="Caterham Seven 1.6", model="")],
                           "totalResultCount": 2})
        with mock.patch.object(_adevinta, "http_get", lambda url, **kw: page) as _:
            res = src.search({"make": "Lotus Cars", "model": "", "filters": {}}, ["BE"], 1)
        self.assertEqual(res.listings, [])  # "lotus cars" is not in either title
        with mock.patch.object(_adevinta, "http_get", lambda url, **kw: page):
            res = src.search({"make": "Caterham", "model": "Seven", "filters": {}}, ["BE"], 1)
        self.assertEqual([l["id"] for l in res.listings], ["twodehands:m2"])

    def test_block(self):
        with self.assertRaises(_adevinta.FetchError):
            _adevinta.parse_json("<html>captcha</html>", "2dehands")


if __name__ == "__main__":
    unittest.main()
