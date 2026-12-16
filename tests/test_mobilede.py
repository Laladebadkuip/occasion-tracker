"""Offline parser test for mobile.de.

Fixtures are hand-built from the page shapes documented by open-source scrapers of the live site
(legacy window.__INITIAL_STATE__ with searchResults.items; Next.js RSC flight stream with
searchResults.listings; the reworked RSC page whose display fields live in component props).
Field values mirror listings seen on suchen.mobile.de/auto/lotus-elise.html.
"""
import json
import unittest
from unittest import mock

from sources import FetchError
from sources import mobilede as src

LEGACY_ITEM = {
    "id": 412345678, "make": "Lotus", "model": "Elise", "title": "Lotus Elise Sport 240 Final Edition Carbon-Paket",
    "shortTitle": "Lotus Elise", "subTitle": "Sport 240 Final Edition Carbon-Paket",
    "price": {"gross": "69.990 €", "grossAmount": 69990, "grossCurrency": "EUR"},
    "attr": {"cn": "DE", "z": "73441", "loc": "Bopfingen", "fr": "09/2021", "pw": "179 kW (243 PS)",
             "ft": "Benzin", "ml": "5.550 km", "tr": "Schaltgetriebe"},
    "previewImage": {"src": "https://img.classistatic.de/api/v1/mo-prod/images/73/7325172d?rule=mo-160w",
                     "srcSet": "https://img.classistatic.de/api/v1/mo-prod/images/73/7325172d?rule=mo-160w 160w, "
                               "https://img.classistatic.de/api/v1/mo-prod/images/73/7325172d?rule=mo-640w 640w, "
                               "https://img.classistatic.de/api/v1/mo-prod/images/73/7325172d?rule=mo-1024w 1024w"},
    "contactInfo": {"typeLocalized": "Händler", "name": "Autohaus am Ipf", "location": "73441 Bopfingen",
                    "country": "DE", "sellerType": "DEALER"},
    "relativeUrl": "/fahrzeuge/details.html?id=412345678&isSearchRequest=true",
}
PRIVATE_ITEM = {
    "id": "412345679", "make": "Lotus", "model": "Elise", "shortTitle": "Lotus Elise", "subTitle": "1.6 Club Racer",
    "price": {"gross": "38.990 €"}, "attr": {"fr": "03/2012", "ml": "54.000 km", "ft": "Benzin", "cn": "DE",
                                             "loc": "Nürnberg"},
    "contactInfo": {"typeLocalized": "Privatanbieter", "sellerType": "PRIVATE"},
}
AD_SLOT = {"type": "inlineAdvertising", "id": "ad-1"}
LEGACY_HTML = ("<html><head><title>Lotus Elise</title></head><body><script>window.__INITIAL_STATE__ = "
               + json.dumps({"search": {"srp": {"data": {"searchResults": {
                   "items": [LEGACY_ITEM, AD_SLOT, PRIVATE_ITEM], "numResultsTotal": 2, "numPages": 1,
                   "hasNextPage": False, "page": 1}}}}})
               + ";</script></body></html>")

RSC_ITEM = {"id": 498765432, "make": "Lotus", "model": "Elise", "shortTitle": "Lotus Elise", "subTitle": "1.6",
            "price": {"grs": {"amount": 29990, "localized": "€29,990"}},
            "attr": {"fr": "02/2012", "ml": "31,000 km", "pw": "100 kW (136 hp)", "ft": "Petrol", "tr": "Manual",
                     "cn": "NL", "loc": "Utrecht"},
            "images": [{"uri": "img.classistatic.de/api/v1/mo-prod/images/87/8773f553"}],
            "contact": {"name": "Sportscars NL", "enumType": "DEALER", "country": "NL"}}


def _flight_html(payload_text):
    chunk = json.dumps(payload_text)
    return f'<html><script>self.__next_f.push([1,{chunk}])</script></html>'


RSC_HTML = _flight_html('5:["$","div",null,{"searchResults":' + json.dumps(
    {"listings": [RSC_ITEM], "numResultsTotal": 1, "numPages": 1, "hasNextPage": False}) + "}]\n")

# Reworked page: listing data stripped, title/photo only as rendered props joined via slot testIds.
MIGRATED_ITEM = {"id": 455555555, "make": "Lotus", "model": "Elise", "price": {"grossAmount": 41500},
                 "attr": {"fr": "06/2008", "ml": "62.000 km", "cn": "DE"}, "contact": {"enumType": "PRIVATE"}}
MIGRATED_HTML = _flight_html(
    '5:{"searchResults":' + json.dumps({"listings": [MIGRATED_ITEM], "numResultsTotal": 1, "numPages": 1}) + "}\n"
    + '6:["$","a",null,{"testId":"base-result-listing-0","listingId":455555555,"children":['
    + '["$","h2",null,{"testId":"base-result-listing-0-title","title":"Lotus Elise 111S","shortTitle":"Lotus Elise",'
    + '"subTitle":"111S Touring"}],'
    + '["$","img",null,{"testId":"base-result-listing-0-image-large",'
    + '"src":"img.classistatic.de/api/v1/mo-prod/images/e1/e1f8d603"}]]}]\n')

BLOCK_HTML = "<html><head><title>Zugriff verweigert / Access denied</title></head><body>Akamai</body></html>"


class T(unittest.TestCase):
    def test_legacy(self):
        items, total, pages, has_next = src.parse_page(LEGACY_HTML)
        self.assertEqual((total, pages, has_next), (2, 1, False))
        self.assertEqual(len(items), 2, "advertising slot is skipped")
        l = items[0]
        self.assertEqual(l["id"], "mobilede:412345678")
        self.assertEqual(l["url"], "https://suchen.mobile.de/fahrzeuge/details.html?id=412345678")
        self.assertEqual(l["title"], "Lotus Elise")
        self.assertEqual(l["version"], "Sport 240 Final Edition Carbon-Paket")
        self.assertEqual((l["price"], l["year"], l["mileage"]), (69990, 2021, 5550))
        self.assertEqual((l["fuel"], l["gear"], l["power"]), ("Benzin", "Schaltgetriebe", "179 kW (243 PS)"))
        self.assertEqual((l["country"], l["city"], l["seller"]), ("DE", "Bopfingen", "Autohaus am Ipf"))
        self.assertTrue(l["image"].endswith("rule=mo-640w"))
        p = items[1]
        self.assertEqual((p["price"], p["year"], p["mileage"], p["seller"]), (38990, 2012, 54000, "Private seller"))
        self.assertIsNone(p["image"])

    def test_rsc(self):
        items, total, _, _ = src.parse_page(RSC_HTML)
        l = items[0]
        self.assertEqual((total, l["price"], l["mileage"], l["year"]), (1, 29990, 31000, 2012))
        self.assertEqual((l["country"], l["seller"], l["gear"]), ("NL", "Sportscars NL", "Manual"))
        self.assertEqual(l["image"], "https://img.classistatic.de/api/v1/mo-prod/images/87/8773f553?rule=mo-1024w")

    def test_migrated(self):
        items, _, _, _ = src.parse_page(MIGRATED_HTML)
        l = items[0]
        self.assertEqual((l["title"], l["version"], l["price"]), ("Lotus Elise", "111S Touring", 41500))
        self.assertTrue(l["image"].startswith("https://img.classistatic.de/") and "rule=" in l["image"])
        self.assertEqual(l["seller"], "Private seller")

    def test_block_and_layout(self):
        with self.assertRaises(FetchError):
            src.parse_page(BLOCK_HTML)
        with self.assertRaises(FetchError):
            src.parse_page("<html><body>nothing here</body></html>")

    def test_url(self):
        car = {"make": "Porsche", "model": "Cayenne",
               "filters": {"year_from": 2015, "price_to": 50000, "km_to": 100000, "fuel": ["B"], "gear": ["M"]}}
        url = src.build_search_url(car, ["DE"])
        self.assertTrue(url.startswith("https://suchen.mobile.de/fahrzeuge/search.html?"))
        for part in ("ms=20100;18;;", "sb=doc", "od=down", "pageNumber=1", "fr=2015:", "p=:50000",
                     "ml=:100000", "ft=PETROL", "tr=MANUAL_GEAR", "cn=DE"):
            self.assertIn(part, url)
        self.assertNotIn("cn=", src.build_search_url({"make": "BMW"}, ["DE", "AT"]))
        custom = src.build_search_url({"make": "x", "custom_url":
                                       "https://suchen.mobile.de/fahrzeuge/search.html?ms=137%3B18%3B%3B&sb=rel"}, [], 3)
        self.assertIn("pageNumber=3", custom)
        self.assertIn("sb=doc", custom)

    def test_ids(self):
        self.assertEqual(src.ids_from_page('<a href="/fahrzeuge/search.html?ms=15500%3B4%3B%3B">'), (15500, 4))
        self.assertEqual(src.ids_from_page('{\\"makeId\\":16800,\\"modelId\\":13}'), (16800, 13))
        self.assertIsNone(src.ids_from_page("<html></html>"))

    def test_unmapped_make(self):
        src._resolved.clear()
        with mock.patch.object(src, "http_get", return_value="<html></html>"), \
                mock.patch.object(src, "polite_sleep"):
            with self.assertRaises(FetchError) as ctx:
                src.build_search_url({"make": "Wiesmann", "model": "MF3"}, ["DE"])
        self.assertIn("not yet mapped", str(ctx.exception))

    def test_search_filters_model(self):
        """Make-only search (model id unknown) keeps only the requested model."""
        src._resolved.clear()
        other = dict(PRIVATE_ITEM, id="1", shortTitle="Lotus Exige", subTitle="S")
        page = LEGACY_HTML.replace(json.dumps(PRIVATE_ITEM), json.dumps(other))
        calls = []

        def fake_get(url, **kw):
            calls.append(url)
            return page if "search.html" in url else "<html></html>"
        with mock.patch.object(src, "http_get", side_effect=fake_get), mock.patch.object(src, "polite_sleep"), \
                mock.patch.object(src, "_warmed", True):
            res = src.search({"make": "Lotus", "model": "Elise"}, ["DE", "NL"], 1)
        self.assertEqual([l["id"] for l in res.listings], ["mobilede:412345678"])
        self.assertIn("ms=15500;;;", calls[-1])


if __name__ == "__main__":
    unittest.main()
