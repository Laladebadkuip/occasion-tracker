"""Offline parser test. The JSON-LD shape (ItemList > ListItem > Product+Vehicle) is copied from a real
AutoUncle search page saved in the autouncle-scraper project's fixtures; the values are from listings
seen on autouncle.co.uk's Lotus Elise page. The UK mileage unitCode ("SMI") is an assumption."""
import json
import unittest

from sources import autouncle as src


def vehicle(host, locale, id_, slug, name, price, cur, year, km, unit, country, power):
    return {"@type": "ListItem", "position": 1, "item": {
        "@type": ["Product", "Vehicle"], "@id": f"https://{host}/{locale}/d/{id_}-{slug}#product",
        "name": name, "color": "", "description": name,
        "offers": {"@type": "Offer", "price": price, "priceCurrency": cur,
                   "url": f"https://{host}/{locale}/d/{id_}-{slug}#offer",
                   "itemCondition": "https://schema.org/UsedCondition",
                   "availableAtOrFrom": {"@type": "Place", "address": {"@type": "PostalAddress",
                                                                       "addressCountry": country}}},
        "image": {"@type": "ImageObject", "url": f"https://images.autouncle.com/{country.lower()}/car_images/x_{id_}.webp",
                  "width": 360, "height": 188},
        "brand": {"@type": "Brand", "name": "Lotus"}, "model": "Elise", "vehicleModelDate": str(year),
        "vehicleTransmission": "Manual", "bodyType": "Convertible", "fuelType": "Petrol",
        "vehicleEngine": {"@type": "EngineSpecification", "enginePower": {
            "@type": "QuantitativeValue", "value": power, "unitText": "HP",
            "additionalProperty": {"@type": "PropertyValue", "name": "kilowatt", "value": round(power * 0.7355)}}},
        "mileageFromOdometer": {"@type": "QuantitativeValue", "value": km, "unitCode": unit}}}


def page(items, total):
    graph = [{"@type": "Organization", "name": "AutoUncle"},
             {"@type": ["WebPage", "CollectionPage", "SearchResultsPage"], "name": "Lotus Elise"},
             {"@type": "ItemList", "numberOfItems": total, "itemListElement": items}]
    return ('<html><head><script type="application/ld+json">' + json.dumps({"@context": "https://schema.org",
                                                                            "@graph": graph}) + "</script></head></html>")


UK = page([vehicle("www.autouncle.co.uk", "en-gb", 43994364, "used-2008-lotus-elise-218-bhp", "Used (2008) Lotus Elise 218 HP",
                   24990, "GBP", 2008, 60100, "SMI", "GB", 218),
           vehicle("www.autouncle.co.uk", "en-gb", 43365996, "used-2004-lotus-elise", "Used (2004) Lotus Elise",
                   13450, "GBP", 2004, 53083, "SMI", "GB", 134)], 2)
NL = page([vehicle("www.autouncle.nl", "nl-nl", 14070659, "tweedehands-1999-lotus-elise-120-pk",
                   "Tweedehands (1999) Lotus Elise 120 PK", 23999, "EUR", 1999, 91865, "KMT", "NL", 120)], 1)


class T(unittest.TestCase):
    def test_seller_headline_is_bound_to_matching_ad(self):
        cards = """<h3><a data-testid="listing-item--details" href="/nl-nl/d/99">Elise</a></h3><p>S2</p>
        <h3><a data-testid="listing-item--details"
        href="/nl-nl/d/14070659-tweedehands-1999-lotus-elise-120-pk">Elise</a></h3><p>S1 LHD</p>"""
        items, _ = src.parse_page(NL + cards, "NL")
        self.assertEqual(items[0]["version"], "S1 LHD")
        exige = (NL + cards).replace("Elise", "Exige")
        self.assertEqual(src.parse_page(exige.replace("S1 LHD", "Sport 410"), "NL")[0][0]["version"], "Sport 410")
        self.assertNotEqual(src.parse_page(exige.replace("S1 LHD", "Nice car"), "NL")[0][0]["version"], "Nice car")

    def test_parse_uk(self):
        items, total = src.parse_page(UK, "GB")
        self.assertEqual(total, 2)
        a = items[0]
        self.assertEqual(a["id"], "autouncle:gb-43994364")
        self.assertEqual(a["url"], "https://www.autouncle.co.uk/en-gb/d/43994364-used-2008-lotus-elise-218-bhp")
        self.assertEqual((a["price"], a["currency"]), (24990, "GBP"))
        self.assertEqual(a["mileage"], 96722)  # 60,100 miles
        self.assertEqual(a["year"], 2008)
        self.assertEqual(a["title"], "Lotus Elise")
        self.assertEqual(a["version"], "218 HP")
        self.assertEqual(a["country"], "GB")
        self.assertTrue(a["image"].startswith("https://images.autouncle.com/"))

    def test_parse_nl_and_empty(self):
        items, total = src.parse_page(NL, "NL")
        self.assertEqual((items[0]["mileage"], items[0]["currency"]), (91865, "EUR"))
        self.assertEqual(src.parse_page('<script type="application/ld+json">{"@graph": []}</script>', "NL"), ([], 0))
        with self.assertRaises(src.FetchError):
            src.parse_page("<html>nothing</html>", "NL")

    def test_blocked_region_does_not_skip_other_markets(self):
        from unittest.mock import patch
        with patch.object(src, "http_get", side_effect=[src.BlockedError("DE"), NL]), patch.object(src, "polite_sleep"):
            result = src.search({"make": "Lotus", "model": "Elise"}, ["DE", "NL"])
        self.assertFalse(result.complete)
        self.assertEqual(result.unavailable_countries, ("DE",))
        self.assertEqual([ad["country"] for ad in result.listings], ["NL"])

    def test_search(self):
        pages = {"www.autouncle.co.uk": UK, "www.autouncle.nl": NL}
        orig_get, orig_sleep = src.http_get, src.polite_sleep
        src.http_get = lambda url, **kw: pages[url.split("/")[2]]
        src.polite_sleep = lambda *a: None
        try:
            res = src.search({"make": "Lotus", "model": "Elise"}, ["GB", "NL"], max_pages=3)
        finally:
            src.http_get, src.polite_sleep = orig_get, orig_sleep
        self.assertEqual(len(res.listings), 3)
        self.assertEqual(res.total, 3)
        self.assertTrue(res.complete)

    def test_url(self):
        self.assertEqual(src.build_search_url({"make": "lotus", "model": "elise"}, "GB", 2),
                         "https://www.autouncle.co.uk/en-gb/used-cars/Lotus/Elise?page=2")
        self.assertEqual(src.build_search_url({"make": "Land Rover", "model": "Defender"}, "FR"),
                         "https://www.autouncle.fr/fr/voitures-occasion/Land%20Rover/Defender")


if __name__ == "__main__":
    unittest.main()
