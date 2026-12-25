"""Offline tests for PKW.de, Petitesannonces.ch and CarJager. Fixtures mirror the real markup with made-up adverts."""
import datetime
import json
import unittest
from unittest.mock import patch

from sources import carjager, petitesannonces, pkw
from sources.base import LayoutError

ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}


class Base(unittest.TestCase):
    def run_search(self, module, *pages, car=ELISE, country=None, max_pages=5):
        with patch.object(module, "fetch", side_effect=list(pages)) as request, \
                patch.object(module, "polite_sleep", create=True):
            found = module.search(car, [country or module.COUNTRIES[0]], max_pages)
        self.urls = [c[0][0] for c in request.call_args_list]
        return found

    def never_asked(self, module, car=ELISE, country="IT"):
        self.assertEqual(self.run_search(module, car=car, country=country).listings, [])
        self.assertEqual(self.urls, [])


def pkw_car(number, name, price="25900"):
    return {"@type": "Car", "name": name, "vehicleConfiguration": "Cabrio 111", "color": "schwarz",
            "offers": {"@type": "Offer", "availability": "https://schema.org/InStock", "price": price,
                       "priceCurrency": "EUR"},
            "mileageFromOdometer": {"value": 69900}, "vehicleModelDate": "1999-05",
            "vehicleEngine": {"fuelType": "Benzin"}, "vehicleTransmission": "Schaltgetriebe",
            "image": [["https://images.pkw.net/a.jpg", "https://images.pkw.net/b.jpg"]],
            "url": f"https://suche.pkw.de/fahrzeuge/details/{number}", "vehicleIdentificationNumber": "X"}


def pkw_page(cars, total):
    offers = [{"availableAtOrFrom": {"name": "Bebra"}, "itemOffered": {"url": c["url"]}} for c in cars]
    data = {"@graph": [[{"@type": "ItemList", "itemListElement": cars},
                        {"@type": "Product", "offers": {"offers": offers}}]]}
    return (f'<h1>Lotus Elise Gebrauchtwagen: {total} Angebote</h1>'
            f'<script type="application/ld+json">{json.dumps(data)}</script>')


class PkwTest(Base):
    def test_adverts(self):
        cars = [pkw_car(1, "Lotus Elise 111"), pkw_car(2, "Lotus Exige S"), pkw_car(3, "Lotus Elise R", "")]
        found = self.run_search(pkw, pkw_page(cars, 4))
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"pkw:1", "pkw:3"})
        r = rows["pkw:1"]
        self.assertEqual((r["price"], r["year"], r["mileage"], r["city"], r["country"], r["fuel"], r["version"]),
                         (25900, 1999, 69900, "Bebra", "DE", "Benzin", "Cabrio 111"))
        self.assertEqual((r["image"], r["url"]), ("https://images.pkw.net/a.jpg",
                                                  "https://suche.pkw.de/fahrzeuge/details/1"))
        self.assertIsNone(rows["pkw:3"]["price"])
        self.assertEqual((found.total, found.complete), (4, False))
        self.assertEqual(self.urls, ["https://www.pkw.de/autokatalog/lotus/elise"])
        self.assertTrue(self.run_search(pkw, pkw_page(cars, 3)).complete)

    def test_empty_changed_and_not_asked(self):
        found = self.run_search(pkw, pkw_page([], 0))
        self.assertEqual((found.listings, found.complete), ([], True))
        with self.assertRaises(LayoutError):
            self.run_search(pkw, "<h1>new design</h1>")
        self.never_asked(pkw)
        self.never_asked(pkw, {"make": "", "model": ""}, "DE")


def pa_row(number, title, price="28'700.-"):
    return (f'<div class="ele"><div class="elf elsi"><a href="/a/{number}"><img src="/i/1/{number}.jpg"></a></div>'
            f'<div class="elc"><div class="elm elcm bls"><a href="/a/{number}">{title}</a></div>'
            '<div class="ela elcy">2001</div><div class="ela elck">47\'500</div>'
            f'<div class="ela elsp">{price}</div><div class="ela elsl">Fahy&nbsp;(JU)</div>'
            '<div class="ela elss">18.12</div></div></div>')


def pa_page(rows, total=None, links=""):
    total = len(rows) if total is None else total
    return f'<span>Annonces <b>1 - {len(rows)}</b> sur <b>{total}</b> trouvée</span>{"".join(rows)}{links}'


class PetitesAnnoncesTest(Base):
    def test_adverts(self):
        rows = [pa_row(1, "Lotus Elise S2"), pa_row(2, "Lotus Exige"), pa_row(3, "Cherche Lotus Elise"),
                pa_row(4, "Lotus Elise vendue"), pa_row(5, "Elise 111S", "-"), pa_row(6, "Lotus Elise", "111.-")]
        found = self.run_search(petitesannonces, pa_page(rows))
        got = {r["id"].split(":")[1]: r for r in found.listings}
        self.assertEqual(set(got), {"1", "5", "6"})
        r = got["1"]
        self.assertEqual((r["price"], r["currency"], r["year"], r["mileage"], r["city"], r["country"]),
                         (28700, "CHF", 2001, 47500, "Fahy", "CH"))
        self.assertEqual((r["url"], r["image"]), ("https://www.petitesannonces.ch/a/1",
                                                  "https://www.petitesannonces.ch/i/1/1.jpg"))
        self.assertEqual((got["5"]["price"], got["6"]["price"]), (None, None))
        self.assertTrue(found.complete)

    def test_date_without_year(self):
        stamp = petitesannonces.listed("30.12", datetime.date(2026, 12, 25))
        self.assertEqual(datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).year, 2025)

    def test_pages(self):
        link = '<a href="?tid=140338&cy=7&p=2">2</a>'
        first = pa_page([pa_row(1, "Lotus Elise")], 2, link)
        found = self.run_search(petitesannonces, first, pa_page([pa_row(2, "Lotus Elise")], 2))
        self.assertEqual((len(found.listings), found.complete), (2, True))
        self.assertEqual(self.urls[1], "https://www.petitesannonces.ch/recherche/?tid=140338&cy=7&p=2")
        self.assertFalse(self.run_search(petitesannonces, first, max_pages=1).complete)

    def test_empty_changed_and_not_asked(self):
        self.assertEqual(self.run_search(petitesannonces, "<p>Aucune annonce</p>").listings, [])
        with self.assertRaises(LayoutError):
            self.run_search(petitesannonces, "<p>new design</p>")
        self.never_asked(petitesannonces)
        self.never_asked(petitesannonces, {"make": "Porsche", "model": "911"}, "CH")


def cj_hit(number, **extra):
    hit = {"uuid": f"CJVYT000000000000{number}", "brand": "lotus", "model": "elise", "version": "Cup",
           "transmission": "MANUAL", "year": 2004, "mileage": 35321, "price": 54751, "isPriceHidden": False,
           "sold": False, "vertical": "HandleByCarJager", "shellColor": {"nameEn": "Blue"},
           "optionalData": {"fuel": "GASOLINE"}, "detailedPrice": {"displayPrice": 55000},
           "photos": {"exteriors": ["images/production/a"]}}
    hit.update(extra)
    return hit


def cj_page(hits, pages=1):
    data = json.dumps({"results": {"hits": hits, "count": len(hits), "page": 1, "nbPages": pages}},
                      separators=(",", ":"))
    cards = "".join(f'<h2><a href="/en/buy/collection-car/lotus-elise-{h["uuid"]}.html">'
                    '<span>Lotus Elise Cup</span><span>2004</span></a></h2>' for h in hits)
    return f"{cards}<script>self.__next_f.push([1,{json.dumps(data)}])</script>"


class CarJagerTest(Base):
    def test_adverts(self):
        hits = [cj_hit(1), cj_hit(2, sold=True), cj_hit(3, model="exige"), cj_hit(4, vertical="Auction"),
                cj_hit(5, price=None, detailedPrice=None)]
        found = self.run_search(carjager, cj_page(hits))
        got = {r["id"][-1]: r for r in found.listings}
        self.assertEqual(set(got), {"1", "5"})
        r = got["1"]
        self.assertEqual((r["title"], r["price"], r["year"], r["mileage"], r["fuel"], r["gear"], r["country"]),
                         ("Lotus Elise Cup", 55000, 2004, 35321, "Petrol", "Manual", "FR"))
        self.assertTrue(r["url"].startswith("https://www.carjager.com/en/buy/collection-car/"))
        self.assertTrue(r["image"].endswith("images/production/a?tx=f_auto,q_auto,w_640"))
        self.assertIsNone(got["5"]["price"])
        self.assertTrue(found.complete)
        self.assertEqual(self.urls, ["https://www.carjager.com/en/buy/lotus/elise.html"])

    def test_pages(self):
        pages = [cj_page([cj_hit(1)], 2), cj_page([cj_hit(2)], 2)]
        found = self.run_search(carjager, *pages)
        self.assertEqual((len(found.listings), found.complete), (2, True))
        self.assertTrue(self.urls[1].endswith("elise.html?page=2"))
        self.assertFalse(self.run_search(carjager, pages[0], max_pages=1).complete)

    def test_all_sold_empty_changed_and_not_asked(self):
        for page in (cj_page([cj_hit(1, sold=True)]), cj_page([])):
            found = self.run_search(carjager, page)
            self.assertEqual((found.listings, found.complete), ([], True))
        with self.assertRaises(LayoutError):
            self.run_search(carjager, "<p>new design</p>")
        self.never_asked(carjager)


if __name__ == "__main__":
    unittest.main()
