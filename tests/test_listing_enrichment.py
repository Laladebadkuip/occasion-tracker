import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import collect
import elise_text
import exterior
import server
import sources
from sources import autouncle
from sources.base import make_listing, FetchError


class EnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server, "DB_PATH", str(self.data / "tracker.db")))
        self.enterContext(patch.dict(sources.SOURCES, {"autouncle": autouncle}, clear=True))
        server.init_db()
        self.con = self.enterContext(closing(server.db()))
        self.cfg = {"interval": "hour", "cars": [dict(id=1, make="Lotus", model="Elise",
                    countries=["NL"], sources=[], filters={"km_to": 10})]}
        collect.sync_cars(self.con, self.cfg)
        self.ad = make_listing("autouncle", "33", "https://www.autouncle.fr/fr/d/33", "Lotus Elise 111R",
                               30000, year=2006, country="FR", image="https://example.com/1.jpg")

    def snapshot(self):
        collect.export(self.con, self.data, self.cfg)
        return json.loads((self.data / "state.json").read_text())["listings"]["1"][0]

    def test_ad_page_improves_estimate_and_replaces_photo_without_storing_prose(self):
        server._store(self.con, 1, "autouncle", [self.ad], 1)
        self.con.execute("UPDATE listings SET color='Red',color_estimated=1,color_checked=1")
        first = self.snapshot()
        self.assertEqual((first["bhp"], first["bhp_estimated"], first["color_estimated"]), (189, True, True))
        page = """<h1>Lotus Elise 111R</h1><dt>Exterior colour</dt><dd>Azure Blue</dd>
                  <div itemprop="description">RHD with 201 bhp. Personal message</div>"""
        with patch.object(elise_text, "_read", return_value=page):
            elise_text.refresh_hints(self.con, 1)
        server._store(self.con, 1, "autouncle", [self.ad], 2)
        second = self.snapshot()
        self.assertEqual((second["bhp"], second["bhp_estimated"], second["drive"]), (201, False, "RHD"))
        self.assertEqual((second["color"], second["color_estimated"]), ("Blue", False))
        self.assertNotIn("Personal message", str(second))

    def test_photo_cache_invalidated_on_new_image(self):
        server._store(self.con, 1, "autouncle", [self.ad], 1)
        self.con.execute("UPDATE listings SET color='Red',color_estimated=1,color_checked=1")
        server._store(self.con, 1, "autouncle", [dict(self.ad, image="https://example.com/2.jpg")], 2)
        row = self.con.execute("SELECT color, color_estimated, color_checked FROM listings").fetchone()
        self.assertEqual(tuple(row), (None, 0, None))

    def test_no_success_timestamp_for_failed_search(self):
        server.set_setting(self.con, "last_refresh", 1234)
        with patch.object(autouncle, "search", side_effect=FetchError("unavailable")) as search:
            with self.assertRaises(RuntimeError):
                server.refresh_all(force_full=True)
        car, countries, pages = search.call_args.args
        self.assertEqual(car["filters"], {})
        self.assertEqual(set(countries), set(autouncle.COUNTRIES))
        self.assertEqual(pages, server.FULL_PAGES)
        self.assertEqual(server.get_setting(self.con, "last_refresh"), "1234")

    def test_color_even_when_power_already_known(self):
        ad = dict(self.ad, power="141 kW", title="Lotus Elise S2 111R")
        server._store(self.con, 1, "autouncle", [ad], 1)
        page = "<span>Couleur extérieure :</span> Old English White <span>Couleur intérieure :</span> Green"
        with patch.object(elise_text, "_read", return_value=page) as read:
            elise_text.refresh_hints(self.con, 1)
            elise_text.refresh_hints(self.con, 1)
            read.assert_called_once()
        self.assertEqual(self.snapshot()["color"], "White")

    def test_vehicle_fields_and_localized_specs(self):
        page = """<script type="application/ld+json">{"@type":"Car", "color":"Bleu clair",
            "vehicleInteriorColor":"Red","vehicleEngine":{"enginePower":{"value":141,"unitCode":"KWT"}}}</script>"""
        evidence = {}
        elise_text.page_hint(page, "paruvendu", evidence)
        self.assertEqual(evidence, {"color": "Blue", "color_rank": exterior.DETAIL, "detail_bhp": 189})
        evidence = {}
        elise_text.page_hint("<li>Außenfarbe <span>Schwarz</span></li><li>Leistung <span>136 PS</span></li>",
                             "kleinanzeigen", evidence)
        self.assertEqual(evidence, {"color": "Black", "color_rank": exterior.DETAIL, "detail_bhp": 134})

    def test_more_localized_detail_formats_are_bound_to_the_vehicle(self):
        for source, page, expected in [
            ("autouncle", "<li>Außenfarbe Star light black</li>", "Black"),
            ("autouncle", "<li>Außenfarbe Stormgrey</li>", "Gray"),
            ("classicdriver", "<li><b>Exterior brand colour</b><p>Noir</p></li>", "Black"),
            ("autowereld", "<table><tr><th>Oorspronkelijke kleur</th><td>Nightfall Blue</td></tr></table>", "Blue"),
            ("marktplaats", "<div><span>Kleur</span></div><div><span>Geel</span></div>", "Yellow"),
            ("seller", "<p>Mot du vendeur / Description</p><p>Présentée dans une élégante configuration noire.</p>", "Black"),
            ("seller", "<meta itemprop='color' content='Verde'>", "Green"),
            ("seller", "<section><h2>Intérieur</h2><dt>Couleur</dt><dd>Rouge</dd></section>", None),
            ("seller", "<div class='related-products'><span itemprop='color'>Red</span></div>", None),
            ("seller", '<script type="application/ld+json">{"@type":"Car","additionalProperty":'
                       '[{"name":"Interior Colour","value":"Yellow"},{"name":"Color de la carrocería",'
                       '"value":"Azul"}]}</script>', "Blue"),
            ("carandclassic", "<h1>Lotus Elise</h1><h2>Advert Details</h2><p>Colour: Grey</p>"
                              "<h2>Similar</h2><p>Colour: Red</p>", "Gray"),
            ("carandclassic", "<h1>Elise</h1><h2>Similar</h2><h3>Advert Details</h3><p>Colour: Red</p>", None),
            ("carandclassic", "<h1>Lotus Elise</h1><h2>Description</h2><p>Silver with blue interior.</p>"
                              "<h2>Advert Details</h2><p>Colour: Grey</p>", "Silver"),
            ("carandclassic", "<h1>Lotus Elise</h1><h2>Description</h2><p>Une élégante teinte New Aluminium / "
                              "Titanium Silver, associée à un intérieur en cuir rouge bordeaux.</p>"
                              "<h2>Advert Details</h2><p>Colour: Grey</p>", "Silver"),
        ]:
            with self.subTest(source=source, page=page):
                evidence = {}
                elise_text.page_hint(page, source, evidence)
                self.assertEqual(evidence.get("color"), expected)

    def test_supplement_only_fills_the_exact_ad_and_preserves_inventory_dates(self):
        import supplement
        from sources import carandclassic
        ad = make_listing("carandclassic", "C123", "https://www.carandclassic.com/car/C123",
                          "Lotus Elise", 25000, country="GB", year=1998)
        server._store(self.con, 1, "carandclassic", [ad], 20)
        self.con.execute("UPDATE listings SET color='Blue', color_estimated=1")
        row = dict(self.con.execute("SELECT * FROM listings").fetchone())
        doc = "<h1>1998 Lotus Elise</h1><h2>Advert Details</h2><p>Colour: Grey</p>"
        feed, state = {}, {"listings": {"1": [row]}}
        with patch.dict(sources.SOURCES, {"carandclassic": carandclassic}), patch.object(
                elise_text, "_read", return_value=doc) as read:
            supplement.refresh_paint(feed, {}, state, 100)
            again = {}
            supplement.refresh_paint(again, feed, state, 101)
            read.assert_called_once_with(ad["url"])
            self.assertEqual(again, feed)
        item = feed["1"]["paint"][ad["id"]]
        def apply():
            (self.data / supplement.FILE).write_text(json.dumps(feed))
            supplement.apply_paint(self.con, 1, self.data, 105)
            return tuple(self.con.execute("SELECT color,color_estimated,last_seen FROM listings").fetchone())
        for bad in ({"url": ad["url"]+"-other"}, {"first_seen": 21}, {"at": 110}, {"color": "bogus"}):
            with patch.dict(item, bad):
                self.assertEqual(apply(), ("Blue", 1, 20))
        self.assertEqual(apply(), ("Gray", 0, 20))
        self.con.execute("UPDATE listings SET color='Green',color_rank=?", (exterior.DETAIL,))
        self.assertEqual(apply(), ("Green", 0, 20))

    def test_existing_color_corrected_and_not_overwritten_by_later_scans(self):
        ad = dict(self.ad, power="141 kW", color="Blue")
        server._store(self.con, 1, "autouncle", [ad], 1)
        with patch.object(elise_text, "_read", return_value="<dt>Couleur</dt><dd>Gris Metal</dd>") as read:
            elise_text.refresh_hints(self.con, 1)
            server._store(self.con, 1, "autouncle", [dict(ad, price=25000)], 2)
            elise_text.refresh_hints(self.con, 1)
            read.assert_called_once()
        self.assertEqual(self.snapshot()["color"], "Gray")
        self.assertNotIn("color_rank", self.snapshot())
        self.con.execute("UPDATE listings SET specs_checked=1")
        with patch.object(elise_text, "_read", return_value="<dt>Couleur</dt><dd>Noir</dd>"):
            elise_text.refresh_hints(self.con, 1)
        server._store(self.con, 1, "autouncle", [dict(ad, title="Lotus Elise S2", image="new.jpg")], 3)
        with patch.object(elise_text, "_read", side_effect=OSError("unavailable")):
            elise_text.refresh_hints(self.con, 1)
        self.assertEqual(self.snapshot()["color"], "Black")
        server._store(self.con, 1, "autouncle", [dict(ad, url=ad["url"] + "-different")], 4)
        self.assertEqual(self.snapshot()["color"], "Blue")

    def test_vehicle_paint_only_and_manufacturer_value_first(self):
        for page, expected in (
            ("<aside><dt>Colour</dt><dd>Red</dd></aside><dt>Upholstery colour</dt><dd>Black</dd>", None),
            ("<dt>Colour</dt><dd>Gray</dd><dt><span>Manufacturer colour</span></dt><dd>Arctic Silver</dd>", "Silver"),
            ("<p>Couleur extérieure : Old English White</p><p>Couleur intérieure : Noir</p>", "White"),
            ('<div class="related-listings"><dt>Kleur</dt><dd>Rood</dd></div><p>Kleur</p><p>Blauw</p>', "Blue"),
            ('<script type="application/ld+json">[{"@type":"Product","color":"Gold"},'
             '{"@type":"Car","color":"Zilver of Grijs","description":"Storm Titanium with red leather interior"}]</script>', "Gray"),
            ('<script id="__NEXT_DATA__">{"props":{"pageProps":{"related":[{"bodyColor":"Red"}],'
             '"listingDetails":{"vehicle":{"upholsteryColor":"Brown","bodyColor":"Gray",'
             '"bodyColorOriginal":"Nautilus Blue"}}}}}</script>', "Blue"),
        ):
            with self.subTest(page=page):
                evidence = {}
                elise_text.page_hint(page, "autoscout24", evidence)
                self.assertEqual(evidence.get("color"), expected)

    def test_original_seller_can_correct_aggregator_but_headline_cannot(self):
        page = ('<dt>Colour</dt><dd>White</dd>{"car":{"id":"33","displayableAdvert":'
                '{"url":"https://www.autoscout24.nl/aanbod/lotus-elise-33"}}}')
        for original, expected in (("<h1>Lotus Elise Blue</h1>", "White"),
                                   ("<p>Exterior color: Yellow</p>", "Yellow")):
            with patch.object(elise_text, "_read", side_effect=[page, original]):
                evidence = {}
                elise_text.fetch_hint(self.ad["url"], "autouncle", evidence)
                self.assertEqual(evidence["color"], expected)

    def test_specific_paint_in_seller_text_and_contrasting_stripes(self):
        cases = [
            ("<dt>Colour</dt><dd>Red</dd><dt>Manufacturer colour</dt><dd>Gris</dd>",
             "Une élégante teinte New Aluminium / Titanium Silver, associée à un intérieur en cuir rouge bordeaux.", "Silver"),
            ("<dt>Kleur</dt><dd>Zilver of Grijs</dd>",
             "RHD Lotus Elise Mk1 111s in Storm Titanium with red leather interior.", "Gray"),
            ("<dt>Colour</dt><dd>Blue</dd>", "Includes an optional factory hardtop in Storm Titanium.", "Blue"),
            ("<dt>Colour</dt><dd>Grey</dd>", "Colore esterno: Grigio opaco con doppia banda sportiva rossa", "Gray"),
            ("", "Lotus Elise S, Solar Yellow Metallic, ich biete meinen Lotus an.", "Yellow"),
        ]
        for specs, description, expected in cases:
            with self.subTest(description=description):
                evidence = {}
                elise_text.page_hint(specs + f'<div itemprop="description">{description}</div>', "autoscout24", evidence)
                self.assertEqual(evidence.get("color"), expected)

    def test_advertised_description_beats_url_and_headline(self):
        item = make_listing("autoscout24", "1", "", "Elise Green", 30000, url_color="Red",
                            description="Finished in Ardent Yellow with a black soft top")
        self.assertEqual((item["color"], item["color_rank"]), ("Yellow", exterior.DESCRIPTION))

    def test_two_tone_spec_blocks_weaker_tags_and_can_be_corrected(self):
        ad = make_listing("autouncle", "33", self.ad["url"], "Red Elise", 30000, year=2006,
                          color="Red / White", image=self.ad["image"])
        server._store(self.con, 1, "autouncle", [ad], 1)
        with patch.object(exterior, "_photo_results", return_value=[]) as read:
            exterior.refresh_photos(self.con, 1)
            self.assertFalse(read.called and read.call_args.args[0])
        self.assertEqual(self.snapshot()["color"], "")
        with patch.object(elise_text, "_read", return_value="<dt>Colour</dt><dd>Yellow</dd>"):
            elise_text.refresh_hints(self.con, 1)
        self.assertEqual(self.snapshot()["color"], "Yellow")
        self.con.execute("UPDATE listings SET specs_checked=1")
        with patch.object(elise_text, "_read", return_value="<dt>Colour</dt><dd>Black / Gold</dd>"):
            elise_text.refresh_hints(self.con, 1)
        self.assertEqual(self.snapshot()["color"], "")

    def test_match_only_consistent_direct_values(self):
        ad = dict(source="one", active=1, country="NL", price=32100, year=2002, mileage=54321,
                  currency="EUR", color="Green", bhp=120)
        other = dict(ad, source="two", color=None, bhp=None)
        for conflict in (dict(ad, source="three", bhp=189), dict(ad, source="three", color="Red"), ad):
            server.complete_matches([ad, other, conflict])
            self.assertIsNone(other["color"])
            self.assertIsNone(other["bhp"])
        for different in (dict(ad, active=0), dict(ad, year=2004), dict(ad, price=33100),
                          dict(ad, bhp_estimated=True, color_estimated=True)):
            server.complete_matches([different, other])
            self.assertIsNone(other["color"])
            self.assertIsNone(other["bhp"])
        server.complete_matches([ad, other])
        self.assertEqual((other["color"], other["bhp"]), ("Green", 120))
        self.assertTrue(other["color_estimated"] and other["bhp_estimated"])
        # An estimated series is no evidence, a stated one is.
        for estimated in (False, True):
            first = dict(ad, series="S3")
            second = dict(ad, source="two", color=None, series="S2", series_estimated=estimated)
            server.complete_matches([first, second])
            self.assertEqual(second["color"], "Green" if estimated else None)

    def test_autoscout_paint_position_and_precedence(self):
        from sources import autoscout24
        path = "/offers/lotus-elise-type-49-gold-leaf-gasoline-red-cat_ma44mo1833-5b2b29ad-7840-4c63-a36d-27004a93bb3d"
        raw = {"url": path, "vehicle": {"make": "Lotus", "model": "Elise", "variant": "Gold Leaf"}}
        self.assertEqual(autoscout24.parse_listing(raw)["color"], "Red")
        raw["vehicle"]["color"] = "Silber"
        self.assertEqual(autoscout24.parse_listing(raw)["color"], "Silver")
        for url in ("https://www.autoscout24.com" + path.replace("-red-", "-"),
                    "https://example.org" + path, "https://www.autoscout24.com/offers/elise?color=blue"):
            self.assertEqual(autoscout24.offer_paint(url), "")

    def test_blocked_country_retains_last_observation(self):
        server._store(self.con, 1, "autouncle", [self.ad, dict(self.ad, country="NL", id="second")], 1)
        car = server.car_dict(self.con.execute("SELECT * FROM cars").fetchone())
        result = sources.SearchResult([], None, False, unavailable_countries=("FR",))
        with (patch.object(autouncle, "search", return_value=result), patch.object(elise_text, "refresh_hints"),
              patch.object(server.exterior, "refresh_photos")):
            server.refresh_car(self.con, car, full=True)
        self.assertEqual(dict(self.con.execute("SELECT country,active FROM listings")), {"FR": 1, "NL": 0})
