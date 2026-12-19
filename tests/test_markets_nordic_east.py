"""Offline tests for the OLX Motors sites, Bilbasen, DBA and DoneDeal. Fixtures are trimmed copies of real markup/data."""
import base64
import json
import unittest
from unittest.mock import patch

from sources import autovit, bilbasen, dba, donedeal, otomoto, standvirtual
from sources._site import LayoutError

LOTUS = {"make": "Lotus", "model": ""}
EXIGE = {"make": "Lotus", "model": "Exige"}
ELISE = {"make": "Lotus", "model": "Elise"}


def param(**kw):
    return [{"key": k, "displayValue": v[0], "value": v[1]} for k, v in kw.items()]


EXIGE_NODE = {
    "id": "6150637930", "title": "Lotus Exige S", "createdAt": "2026-11-24T15:38:17Z",
    "shortDescription": "3.5 / V6 / Manual / Import Japonia / Idealny Stan / FV 23% /",
    "url": "https://www.otomoto.pl/osobowe/oferta/lotus-exige-ID6IfrTA.html",
    "location": {"city": {"name": "Białystok"}},
    "thumbnail": {"x1": "https://ireland.apollo.olxcdn.com/v1/files/kdjb6hg5a45t1-OTOMOTOPL/image;s=320x240",
                  "x2": "https://ireland.apollo.olxcdn.com/v1/files/kdjb6hg5a45t1-OTOMOTOPL/image;s=640x480"},
    "price": {"amount": {"units": 369000, "value": "369000", "currencyCode": "PLN"}},
    "parameters": param(make=("Lotus", "lotus"), fuel_type=("Benzyna", "petrol"), gearbox=("Manualna", "manual"),
                        mileage=("18463 km", "18463"), engine_power=("350 KM", "350"), model=("Exige", "exige"),
                        version=("S", "ver-s"), year=("2014", "2014")),
    "seller": {"__typename": "ProfessionalSeller"}, "sellerLink": {"name": "Auto Import S.C."}}
EMIRA_NODE = {
    "id": "6151676847", "title": "Lotus Emira", "createdAt": "2026-12-13T19:26:37Z", "shortDescription": "Bez wypadek",
    "url": "https://www.otomoto.pl/osobowe/oferta/lotus-emira-ID6IjOaj.html", "location": {"city": {"name": "Łódź"}},
    "thumbnail": {"x2": "https://ireland.apollo.olxcdn.com/v1/files/ot77mdkmtkrr2-OTOMOTOPL/image;s=640x480"},
    "price": {"amount": {"units": 499000, "value": "499000", "currencyCode": "PLN"}},
    "parameters": param(make=("Lotus", "lotus"), model=("Emira", "emira"), year=("2024", "2024")),
    "seller": {"__typename": "PrivateSeller"}, "sellerLink": {"name": None}}


def olx_page(edges, total=None, offset=0):
    search = {"advertSearch": {"totalCount": len(edges) if total is None else total, "edges": [{"node": n} for n in edges],
                               "pageInfo": {"pageSize": 32, "currentOffset": offset}}}
    state = {"1": {"data": json.dumps({"filters": {}})}, "2": {"data": json.dumps(search)}}
    data = {"props": {"pageProps": {"urqlState": state}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


class OlxMotorsTest(unittest.TestCase):
    def test_all_fields_and_dropped_cards(self):
        with patch("sources._olxmotors.fetch", return_value=olx_page([EXIGE_NODE, EMIRA_NODE])):
            res = otomoto.search(EXIGE, ["PL"], 1)
        self.assertTrue(res.complete)
        self.assertEqual(len(res.listings), 1)
        r = res.listings[0]
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"]),
                         ("otomoto:6150637930", 369000, "PLN", 18463, 2014))
        self.assertEqual((r["version"], r["fuel"], r["gear"], r["power"], r["city"], r["country"], r["seller"]),
                         ("S", "Petrol", "Manual", "350 hp", "Białystok", "PL", "Auto Import S.C."))
        self.assertTrue(r["image"].endswith("s=640x480"))
        self.assertEqual(r["url"], "https://www.otomoto.pl/osobowe/oferta/lotus-exige-ID6IfrTA.html")
        self.assertIsNotNone(r["listed_at"])

    def test_private_seller_has_no_name_and_missing_fields_stay_empty(self):
        with patch("sources._olxmotors.fetch", return_value=olx_page([EMIRA_NODE])):
            r = standvirtual.search(LOTUS, ["PT"], 1).listings[0]
        self.assertEqual((r["seller"], r["mileage"], r["power"], r["country"]), ("", None, "", "PT"))

    def test_empty_model_page_is_not_a_layout_error(self):
        for site, code in ((otomoto, "PL"), (standvirtual, "PT"), (autovit, "RO")):
            with patch("sources._olxmotors.fetch", return_value=olx_page([], total=0)):
                res = site.search(ELISE, [code], 1)
            self.assertEqual((res.listings, res.complete, res.total), ([], True, 0))

    def test_following_pages_until_the_last(self):
        pages = [olx_page([EXIGE_NODE], total=40, offset=0), olx_page([dict(EXIGE_NODE, id="2")], total=40, offset=32)]
        with patch("sources._olxmotors.fetch", side_effect=pages) as get, patch("sources._olxmotors.polite_sleep"):
            res = otomoto.search(EXIGE, ["PL"], 5)
        self.assertEqual(len(res.listings), 2)
        self.assertTrue(res.complete)
        self.assertTrue(get.call_args.args[0].endswith("/osobowe/lotus/exige?page=2"))
        with patch("sources._olxmotors.fetch", return_value=olx_page([EXIGE_NODE], total=40)):
            self.assertFalse(otomoto.search(EXIGE, ["PL"], 1).complete)

    def test_unrecognised_page_and_other_country(self):
        with patch("sources._olxmotors.fetch", return_value="<html>changed</html>"):
            with self.assertRaises(LayoutError):
                autovit.search(LOTUS, ["RO"], 1)
        with patch("sources._olxmotors.fetch") as get:
            self.assertEqual(otomoto.search(LOTUS, ["DE"], 1).listings, [])
            get.assert_not_called()


BIL = {
    "externalId": 7048795, "uri": "https://www.bilbasen.dk/brugt/bil/lotus/europa/20-twin-cam-2d/7048795",
    "media": [{"mediaType": "Picture", "url": "https://billeder.bilbasen.dk/bilinfo/390af964.jpeg?class=S640X640"},
              {"mediaType": "DealerLogo", "url": "https://billeder.bilbasen.dk/bilinfo/ed4b2324.jpg"}],
    "price": {"price": 279995, "displayPrice": "279.995 kr", "unit": "kr", "priceType": "Retail"},
    "make": "Lotus", "model": "Europa", "variant": "2,0 Twin Cam 2d", "description": "Lotus Europa – 1969",
    "location": {"city": "Silkeborg", "zipCode": 8600}, "sellerType": "Forhandler", "saleType": "Detailsalg",
    "properties": {"firstregistrationdate": {"displayTextShort": "10/1969"}, "mileage": {"displayTextShort": "67.000 km"},
                   "hk": {"displayTextShort": "130 hk"}, "geartype": {"displayTextShort": "Manuelt gear"},
                   "fueltype": {"displayTextShort": "Benzin"}}}


def bil_page(listings, next_page=False, hits=None):
    data = {"listings": listings, "hits": len(listings) if hits is None else hits,
            "pagination": {"next": {"number": 2}} if next_page else {}}
    page = {"props": {"pageProps": {"dehydratedState": {"queries": [{"state": {"data": data}}, {"state": {"data": {}}}]}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(page)}</script>'


class BilbasenTest(unittest.TestCase):
    def test_card_fields_and_skipped_adverts(self):
        trade = dict(BIL, externalId=2, price=dict(BIL["price"], priceType="WithoutTax"))
        leasing = dict(BIL, externalId=3, saleType="Leasing")
        other = dict(BIL, externalId=4, model="Emira")
        with patch("sources.bilbasen.fetch", return_value=bil_page([BIL, trade, leasing, other])):
            res = bilbasen.search({"make": "Lotus", "model": "Europa"}, ["DK"], 1)
        self.assertEqual(len(res.listings), 1)
        r = res.listings[0]
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"], r["power"], r["fuel"], r["gear"]),
                         ("bilbasen:7048795", 279995, "DKK", 67000, 1969, "130 hk", "Benzin", "Manuelt gear"))
        self.assertEqual((r["city"], r["version"], r["seller"], r["country"]), ("Silkeborg", "2,0 Twin Cam 2d", "", "DK"))
        self.assertTrue(r["image"].endswith("S640X640"))
        self.assertTrue(res.complete)

    def test_pages_and_empty(self):
        with patch("sources.bilbasen.fetch", side_effect=[bil_page([BIL], True), bil_page([], hits=1)]) as get, \
                patch("sources.bilbasen.polite_sleep"):
            self.assertEqual(len(bilbasen.search(LOTUS, ["DK"], 3).listings), 1)
        self.assertTrue(get.call_args.args[0].endswith("/brugt/bil/lotus?page=2"))
        with patch("sources.bilbasen.fetch", return_value=bil_page([], hits=0)):
            self.assertEqual(bilbasen.search(ELISE, ["DK"], 1).listings, [])

    def test_unrecognised_and_country(self):
        with patch("sources.bilbasen.fetch", return_value="<html></html>"):
            with self.assertRaises(LayoutError):
                bilbasen.search(LOTUS, ["DK"], 1)
        with patch("sources.bilbasen.fetch") as get:
            self.assertEqual(bilbasen.search(LOTUS, ["SE"], 1).listings, [])
            get.assert_not_called()


DOC = {"type": "motor", "id": "26594774", "heading": "Lotus Europa", "location": "Silkeborg", "timestamp": 1794212853000,
       "image": {"url": "https://images.dbastatic.dk/dynamic/default/item/26594774/6ab0f164"},
       "canonical_url": "https://www.dba.dk/mobility/item/26594774",
       "price": {"amount": 279995, "currency_code": "DKK", "price_unit": "kr."}, "organisation_name": "Ramsdal Biler ApS",
       "year": 1969, "mileage": 67000, "mileage_unit": "KILOMETER", "make": "Lotus", "model": "Europa",
       "model_specification": "2,0 Twin Cam  2D", "transmission": "Manuelt", "fuel": "Benzin"}


def dba_page(docs, last=1):
    state = {"queries": [{"state": {"data": {"experiments": {}}}},
                         {"state": {"data": {"docs": docs, "metadata": {"num_results": len(docs), "paging": {"last": last}}}}}]}
    return f'<script type="application/json" data-react-query-state>{base64.b64encode(json.dumps(state).encode()).decode()}</script>'


class DbaTest(unittest.TestCase):
    def test_card_and_filtering(self):
        with patch("sources.dba.fetch", return_value=dba_page([DOC, dict(DOC, id="2", model="Exige")])):
            res = dba.search({"make": "Lotus", "model": "Europa"}, ["DK"], 1)
        self.assertEqual(len(res.listings), 1)
        r = res.listings[0]
        self.assertEqual((r["id"], r["price"], r["mileage"], r["year"], r["seller"], r["version"], r["gear"]),
                         ("dba:26594774", 279995, 67000, 1969, "Ramsdal Biler ApS", "2,0 Twin Cam 2D", "Manuelt"))
        self.assertEqual((r["city"], r["currency"]), ("Silkeborg", "DKK"))
        self.assertEqual(int(r["listed_at"]), 1794212853)
        self.assertTrue(res.complete)

    def test_empty_unrecognised_and_country(self):
        with patch("sources.dba.fetch", return_value=dba_page([], last=0)):
            self.assertEqual(dba.search(ELISE, ["DK"], 1).listings, [])
        with patch("sources.dba.fetch", return_value="<html>x</html>"):
            with self.assertRaises(LayoutError):
                dba.search(ELISE, ["DK"], 1)
        with patch("sources.dba.fetch") as get:
            self.assertEqual(dba.search(ELISE, ["NO"], 1).listings, [])
            get.assert_not_called()


AD_IE = {"id": 43269316, "title": "Lotus Emira 3.5 V6 FIRST EDITION", "publishDate": 1797251083968, "county": "Dublin",
         "countyTown": "Dublin 15", "friendlyUrl": "https://www.donedeal.ie/cars-for-sale/lotus-emira-3-5-v6-first-edition/43269316",
         "metaInfo": ["2023", "3.5 Petrol", "8,000 km"], "mileageInKm": 8000,
         "priceInfo": {"price": "€129,900", "priceOnRequest": False, "priceInEuro": 129900},
         "gallery": {"coverImage": {"medium": "https://media.donedeal.ie/m", "large": "https://media.donedeal.ie/l"}},
         "dealer": {"id": 106, "name": "Blanchardstown 4X4"}}
AD_NI = {"id": 42000001, "title": "Lotus Emira 3.5 v6 400 first edition 2dr auto", "county": "Antrim", "publishDate": 1797251083968,
         "friendlyUrl": "https://www.donedeal.ie/cars-for-sale/lotus-emira-3-5-v6-400/42000001",
         "metaInfo": ["2023", "3.5 Petrol", "24,784 km"], "mileageInKm": 24784,
         "priceInfo": {"price": "£59,450", "priceOnRequest": False, "priceInEuro": 70900}, "gallery": {}}


def dd_page(ads, total, page=1, pages=1, next_from=30):
    paging = {"currentPage": page, "totalPages": pages, "totalResults": total, "nextFrom": next_from}
    props = {"paging": paging, **({"ads": ads} if ads else {})}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": props}})}</script>'


class DoneDealTest(unittest.TestCase):
    def test_ireland_and_northern_ireland(self):
        emira = {"make": "Lotus", "model": "Emira"}
        with patch("sources.donedeal.fetch", return_value=dd_page([AD_IE, AD_NI], 2)):
            rows = {r["id"]: r for r in donedeal.search(emira, ["IE", "GB"], 1).listings}
        ie, ni = rows["donedeal:43269316"], rows["donedeal:42000001"]
        self.assertEqual((ie["price"], ie["currency"], ie["country"], ie["year"], ie["mileage"], ie["fuel"], ie["seller"]),
                         (129900, "EUR", "IE", 2023, 8000, "Petrol", "Blanchardstown 4X4"))
        self.assertEqual((ie["version"], ie["city"], ie["image"]), ("3.5 V6 FIRST EDITION", "Dublin 15", "https://media.donedeal.ie/l"))
        self.assertEqual((ni["currency"], ni["country"], ni["price"], ni["seller"], ni["city"]), ("GBP", "GB", 59450, "", "Antrim"))
        with patch("sources.donedeal.fetch", return_value=dd_page([AD_IE, AD_NI], 2)):
            only = donedeal.search(emira, ["GB"], 1).listings
        self.assertEqual([r["country"] for r in only], ["GB"])

    def test_other_model_dropped_empty_and_paging(self):
        with patch("sources.donedeal.fetch", return_value=dd_page([AD_IE], 1)):
            self.assertEqual(donedeal.search(ELISE, ["IE"], 1).listings, [])
        with patch("sources.donedeal.fetch", return_value=dd_page(None, 0, page=0, pages=0, next_from=0)):
            res = donedeal.search(ELISE, ["IE"], 1)
        self.assertEqual((res.listings, res.complete), ([], True))
        pages = [dd_page([AD_IE], 31, 1, 2), dd_page([dict(AD_IE, id=5)], 31, 2, 2, 60)]
        with patch("sources.donedeal.fetch", side_effect=pages) as get, patch("sources.donedeal.polite_sleep"):
            res = donedeal.search({"make": "Lotus", "model": "Emira"}, ["IE"], 4)
        self.assertEqual(len(res.listings), 2)
        self.assertTrue(get.call_args.args[0].endswith("/cars/Lotus/Emira?start=30"))

    def test_unrecognised_and_country(self):
        with patch("sources.donedeal.fetch", return_value="<html>x</html>"):
            with self.assertRaises(LayoutError):
                donedeal.search(ELISE, ["IE"], 1)
        with patch("sources.donedeal.fetch") as get:
            self.assertEqual(donedeal.search(ELISE, ["DE"], 1).listings, [])
            get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
