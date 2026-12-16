"""Offline parser test. Item shape copied from a live /en/api/search/cars answer (Dec 2026); the Lotus
values are from the live /en/cars/lotus/elise page."""
import json
import unittest
from unittest import mock

from sources import classicdriver as src


def item(nid, alias, title, year, country, price, mileage=None, unit="kilometer", seller="Dealer GmbH"):
    return {"nid": nid, "alias": alias, "seller_id": 1, "seller_type": "Dealer", "seller_name": seller, "uid": 1,
            "type": "car", "img": f"https://www.classicdriver.com/sites/default/files/users/1/cars/{nid}.jpg",
            "has_video": False, "country": country, "price": price, "editor_choice": False, "sold": False,
            "past_item": None, "mileage": {"quantity": mileage, "unit": unit} if mileage else None,
            "make": 177, "model": 1, "manufactured_year": year,
            "analytics": {"make": "Lotus", "model": "Elise", "country": country, "listing_type": "Other"},
            "title": title}


SEARCH = {"count": 4, "items": [
    item(1137858, "car/lotus/elise/2017/1137858", "2017 Lotus Elise  - Elise S3 220", 2017, "FR",
         [{"type": "fixed", "string": "Listing price", "amount": 48900, "currency": "EUR"}], 60345),
    item(1091266, "car/lotus/elise/1998/1091266", "1998 Lotus Elise  - 1998 Lotus Elise", 1998, "GB",
         [{"type": "fixed", "string": "Listing price", "amount": 29950, "currency": "GBP"}], 27000, "mile"),
    item(1087927, "car/lotus/elise/1998/1087927", "1998 Lotus Elise  - Trofeo, Monaco white, 1998", 1998, "IT",
         [{"type": "on_request", "string": "Price on request", "amount": None, "currency": None}]),
    item(1000001, "car/lotus/elise/2004/1000001", "2004 Lotus Elise  - 111R", 2004, "US",
         [{"type": "fixed", "string": "Listing price", "amount": 39000, "currency": "USD"}]),
]}
MAKES = {"items": [{"id": 209, "label": "Porsche", "alias": "porsche", "count": 1634, "model_count": 68},
                   {"id": 177, "label": "Lotus", "alias": "lotus", "count": 88, "model_count": 28}]}
MODELS = {"items": [{"id": 13565, "label": "Elise", "alias": "elise", "count": 6},
                    {"id": 1487, "label": "Elise S1", "alias": "elise-s1", "count": 3},
                    {"id": 1765, "label": "Exige", "alias": "exige", "count": 4},
                    {"id": 5002, "label": "Elan", "alias": "elan", "count": 9}]}


def fake_get(url, **kw):
    if "/options/makes" in url:
        return json.dumps(MAKES)
    if "/options/models" in url:
        return json.dumps(MODELS)
    return json.dumps(SEARCH)


class T(unittest.TestCase):
    def test_parse(self):
        items, count, n = src.parse_page(SEARCH)
        self.assertEqual((count, n), (4, 4))
        a = items[0]
        self.assertEqual(a["id"], "classicdriver:1137858")
        self.assertEqual(a["url"], "https://www.classicdriver.com/en/car/lotus/elise/2017/1137858")
        self.assertEqual((a["title"], a["version"]), ("Lotus Elise", "Elise S3 220"))
        self.assertEqual((a["price"], a["currency"], a["year"], a["mileage"], a["country"]),
                         (48900, "EUR", 2017, 60345, "FR"))
        self.assertEqual((items[1]["currency"], items[1]["mileage"]), ("GBP", 43452))
        self.assertIsNone(items[2]["price"])

    def test_search(self):
        src._cache.clear()
        with mock.patch.object(src, "http_get", side_effect=fake_get) as g, mock.patch.object(src, "polite_sleep"):
            res = src.search({"make": "Lotus", "model": "Elise", "filters": {"price_to": 50000}},
                             ["FR", "GB", "DE", "NL"], max_pages=2)
        self.assertEqual([l["id"] for l in res.listings], ["classicdriver:1137858", "classicdriver:1091266"])
        last = g.call_args_list[-1].args[0]
        self.assertIn("make=177", last)
        self.assertNotIn("model=", last)  # Elise and Elise S1 both match: filter on title instead
        self.assertIn("sort=ds_created&sort_order=desc", last)
        self.assertIn("price_max=50000", last)
        self.assertTrue(res.complete)

    def test_resolve_unique_model(self):
        src._cache.clear()
        with mock.patch.object(src, "http_get", side_effect=fake_get), mock.patch.object(src, "polite_sleep"):
            self.assertEqual(src.resolve_ids({"make": "Lotus", "model": "Exige"}), (177, 1765))
            self.assertEqual(src.resolve_ids({"make": "Lotus", "model": "Elise"}), (177, None))


if __name__ == "__main__":
    unittest.main()
