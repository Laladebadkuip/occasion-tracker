"""Offline tests for inventory cards. Only the matching card's written details are used."""
import unittest
from unittest.mock import patch

import classify
from sources import autotrack, autowereld, luxauto, paruvendu, uksportscars, youcar
from sources.base import LayoutError

CAR = {"make": "Lotus", "model": "Elise"}


class InventoryTest(unittest.TestCase):
    def read(self, site, html):
        with patch("sources._inventory.public_text", return_value=html):
            return site.search(CAR, site.COUNTRIES, 1).listings

    def test_youcar_series_and_missing_specs(self):
        def card(code, title, year):
            return f"""<div class="car box"><div class="car-prix">32.500 €</div>
            <h3><a href="/fr/buy/lotus-elise-{code}"><span>Lotus Elise</span><br>{title}</a></h3>
            <li class="car-annee">{year}</li><li class="car-km">km</li></div>"""
        a = card(123, "S1 111 MMC", 1998)
        b = card(456, "S2 111R", "")
        rows = self.read(youcar, a + b + a)
        self.assertEqual([classify.classify("Lotus", "Elise", r)["series"] for r in rows], ["S1", "S2"])
        self.assertEqual((rows[0]["price"], rows[0]["country"], rows[0]["mileage"]), (32500, "BE", None))
        self.assertIsNone(rows[1]["year"])

    def test_paruvendu_ignores_photo_count_and_warranty(self):
        rows = self.read(paruvendu, """<section id="listevignette"><article><span>16</span>
            <header>24 000 € Garantie 6 mois</header>
            <a href="/a/voiture-occasion/lotus/elise/123"><h3>Lotus Elise 1.8</h3>
            <p>1997 - 105 500 km - Manuelle - Essence</p><p>Troyes (10000)</p></a></article></section>""")
        r = rows[0]
        self.assertEqual((r["year"], r["mileage"], r["city"], r["price"]), (1997, 105500, "Troyes", 24000))
        result = classify.classify("Lotus", "Elise", r)
        self.assertEqual((result["series"], result["series_estimated"]), ("S1", True))

    def test_luxauto(self):
        rows = self.read(luxauto, """<div class="group/card"><h2><a href="/fr/voiture/lotus-elise-1999-123">Lotus Elise</a> -</h2>
            <a>31 000€</a><ul><li>1999</li><li>69 000km</li><li>Essence</li></ul></div>""")
        r = rows[0]
        self.assertEqual((r["id"], r["mileage"], r["price"]), ("luxauto:123", 69000, 31000))

    def test_uk_currency_miles_sold_and_external_links(self):
        def card(title, host=""):
            return f"""<div class="car"><h1><a href="{host}/view/lotus-elise-1/">Lotus Elise {title}</a></h1>
              <h2>£27,995</h2></div>"""
        html = '<div class="showroom">' + card("S1, 1998. 27k miles") + card("Sold") + card("S2", "https://example.org") + "</div>"
        rows = self.read(uksportscars, html)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["currency"], rows[0]["year"], rows[0]["mileage"]), ("GBP", 1998, 43452))

    def test_page_change_is_not_confirmed_empty(self):
        for mod in (youcar, paruvendu, luxauto, uksportscars):
            with self.assertRaises(LayoutError):
                self.read(mod, "<html>Unrecognised page</html>")
            with patch("sources._inventory.public_text") as request:
                self.assertFalse(mod.search({"make": "Lotus", "model": "Evora"}, mod.COUNTRIES, 1).listings)
                self.assertFalse(mod.search(CAR, ["DE"], 1).listings)
                request.assert_not_called()

    def test_autotrack_brand_search_excludes_other_models(self):
        def card(model, ad):
            return f"""<a href="/a/lotus-{model}-{ad}?from_srp=true" data-vehicle-id="{ad}">
                <h3 data-testid="vehicle-heading-naam">Lotus {model}</h3>
                <p data-testid="price-tag">€ 42.900</p><p data-testid="vehicle-tag-bouwjaar">2004</p>
                <p data-testid="vehicle-tag-kilometerstand">31.707 km</p></a>"""
        with patch.object(autotrack, "public_text", return_value=card("Evora", 1) + card("Elise", 2)):
            result = autotrack.search(CAR, ["NL"], 1)
        self.assertFalse(result.complete)
        self.assertEqual(len(result.listings), 1)
        row = result.listings[0]
        self.assertEqual((row["id"], row["price"], row["mileage"]), ("autotrack:2", 42900, 31707))
        with self.assertRaises(LayoutError):
            autotrack.parse_page('<script id="__NEXT_DATA__">{"props":{}}</script>')

    def test_autowereld_reads_rss_with_html_description(self):
        rss = """<rss><channel><item><title>Lotus Elise S1</title>
          <link>https://www.autowereld.nl/lotus/elise/car-2/details.html</link>
          <description><![CDATA[<img src="/car.jpg"><b>Vraagprijs</b>: € 29.995<br>
          <b>Bouwjaar</b>: 1997<br><b>Kilometerstand</b>: 98.000 km]]></description></item></channel></rss>"""
        with patch.object(autowereld, "public_text", return_value=rss):
            row = autowereld.search(CAR, ["NL"], 1).listings[0]
        self.assertEqual((row["price"], row["mileage"], row["year"]), (29995, 98000, 1997))
        self.assertEqual(row["image"], "https://www.autowereld.nl/car.jpg")

    def test_exige_uses_its_own_url_and_links(self):
        car = {"make": "Lotus", "model": "Exige"}
        cases = (
            (youcar, "https://www.youcar.be/fr/buy/lotus/exige",
             '''<div class="car box"><div class="car-prix">70.000 €</div>
             <h3><a href="/fr/buy/lotus-{m}-1">Lotus {M}</a></h3></div>'''),
            (luxauto, "https://www.luxauto.lu/fr/vente/voiture/lotus/exige",
             '''<div class="group/card"><h2><a href="/fr/voiture/lotus-{m}-1">Lotus {M}</a></h2><a>70 000€</a></div>'''),
            (paruvendu, "https://www.paruvendu.fr/a/voiture-occasion/lotus/exige/",
             '''<div id="listevignette"><article><header>70 000 €</header>
             <a href="/a/voiture-occasion/lotus/{m}/1"><h3>Lotus {M}</h3></a></article></div>'''),
            (uksportscars, "https://www.uksportscars.com/sales/lotus-exige-sales/",
             '''<div class="showroom"><div class="car"><h1><a href="/view/lotus-{m}-1/">Lotus {M}</a></h1>
             <h2>£70,000</h2></div></div>'''),
        )
        for mod, url, html in cases:
            with self.subTest(mod.KEY), patch("sources._inventory.public_text") as request:
                request.return_value = html.format(m="exige", M="Exige")
                self.assertEqual(len(mod.search(car, mod.COUNTRIES, 1).listings), 1)
                self.assertEqual(request.call_args.args[0], url)
                request.return_value = html.format(m="elise", M="Exige")  # link outside the Exige stock
                with self.assertRaises(LayoutError):
                    mod.search(car, mod.COUNTRIES, 1)

    def test_uk_exige_page_without_cars_for_sale_is_empty(self):
        sold = '<div class="showroom"><div class="car">Sold</div></div>'
        for html in ("<h1>Lotus Exige Sales</h1>", sold):
            with patch("sources._inventory.public_text", return_value=html):
                self.assertEqual(uksportscars.search({"make": "Lotus", "model": "Exige"}, ["GB"], 1).listings, [])

