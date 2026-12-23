import json
import os
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

import classify
import collect
import elise_text
import server
import sources
from sources import autouncle
from sources.base import make_listing


class AdTextTest(unittest.TestCase):
    def test_seller_specs_require_corroboration(self):
        car = """<h1>Lotus Elise</h1><dl><dt>First registration</dt><dd>05/1998</dd>
                 <dt>Power</dt><dd>88 kW (120 hp)</dd></dl>"""
        hint = lambda html: elise_text.page_hint(html, "autoscout24")
        self.assertEqual(hint(car), "S1")
        self.assertEqual(hint(car.replace("05/1998", "1998")), "")
        self.assertEqual(hint(car.replace("05/1998", "05/2001")), "")
        self.assertEqual(hint(car.replace("88 kW", "90 kW")), "")
        for conflict in ("S2", "111R", "135R"):
            result = classify.classify_elise("Lotus Elise", conflict, 1998, "", hint(car))
            # A conflicting variant leaves at most the estimate from the year, never a confirmed S1.
            self.assertTrue(result["series"] != "S1" or result["series_estimated"], conflict)
        self.assertEqual(elise_text.page_hint("<dt>Code fabrikant</dt><dd>S1</dd>", "classictrader"), "S1")

    def test_power_does_not_override_identified_sport_160(self):
        ad = '<h1>Lotus Elise 111 S</h1><div itemprop="description">Dieser Lotus Elise S1 Sport 160</div>'
        hint = elise_text.page_hint(ad, "autoscout24")
        for version, expected in (("111 S", "S1"), ("S2 111 S", "S2")):
            result = classify.classify_elise("Lotus Elise", version, 2000, "160 hp", hint)
            self.assertEqual(result["series"], expected)

    def test_original_seller_link_and_conflict(self):
        url = "https://www.autouncle.nl/nl-nl/d/123-lotus-elise"
        def link(ad_id, target):
            return json.dumps({"car": {"id": ad_id, "displayableAdvert": {"url": target}}},
                              separators=(",", ":"))
        target = "https://www.autoscout24.nl/aanbod/lotus-elise-123"
        page = "<h1>Lotus Elise</h1><p>S1</p>" + link("99", target + "4") + link("123", target)
        with patch("elise_text._read", side_effect=[page, "<h1>Lotus Elise S2</h1>"]) as read:
            hint = elise_text.fetch_hint(url, "autouncle")
            read.assert_called_with(target)
            self.assertEqual(classify.classify_elise("Elise", "", 1999, "", hint)["series"], "S2")
        for bad in ("http://www.autoscout24.nl/aanbod/123", "https://example.test/aanbod/123",
                    "https://www.autoscout24.nl@other.test/aanbod/123", "https://www.autoscout24.nl/img/1"):
            self.assertIsNone(elise_text._original_ad(link("123", bad), url))

    def test_gaspedaal_redirect(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from unittest.mock import MagicMock
        url = "https://www.gaspedaal.nl/api/proxy/redirect/vehicle/1"
        target = "https://www.autoscout24.nl/aanbod/lotus-elise-1"
        response = MagicMock()
        response.headers.get_content_type.return_value = "text/html"
        response.read.return_value = b"<h1>Lotus Elise S1</h1>"
        with patch("urllib.request.build_opener") as opener:
            redirect = HTTPError(url, 302, "", {"Location": target}, BytesIO())
            opener.return_value.open.side_effect = [redirect, response]
            self.assertEqual(elise_text.fetch_hint(url, "gaspedaal"), "S1")
            self.assertEqual(opener.return_value.open.call_args.args[0].full_url, target)

    def test_autouncle_subtitle(self):
        for subtitle, expected in (("S2 111 occasion", "S2"), ("111S MK1", "S1"), ("120 ch", None)):
            html = f"<h1>Lotus Elise 2000</h1><p>{subtitle}</p><h2>More Elise S1</h2>"
            hint = elise_text.page_hint(html, "autouncle")
            self.assertEqual(classify.classify_elise("Lotus Elise", "", 2000, "", hint)["series"], expected)

    def test_description_and_unrelated_text(self):
        html = """<h1>Lotus Elise</h1><img alt="Elise S1" src="S1.jpg">
                  <aside>Other Lotus Elise S1</aside>
                  <script type="application/ld+json">
                  {"@type":"ItemList","itemListElement":[{"@type":"Car","name":"Elise S1"}]}</script>"""
        self.assertEqual(elise_text.page_hint(html, "autoscout24"), "")
        desc = '<div class="SellerNotesSection_content__x">This is a Series 2.</div>'
        hint = elise_text.page_hint(html + desc, "autoscout24")
        self.assertEqual(classify.classify_elise("Elise S1", "", 1999, "", hint)["series"], "S2")
        product = """<script type="application/ld+json">{"@type":"Vehicle",
                     "description":"<p>1998 Lotus Elise S1</p> Lotus Elise S2 Bilstein dampers fitted.
                     Jaguar E-type MK2, Austin Healey MK3."}</script>""".replace("\n", " ")
        self.assertEqual(elise_text.page_hint(html + product, "pistonheads"), "S1")
        self.assertEqual(classify.description_tags("si passò ai dischi con ammortizzatori Mk2"), set())
        self.assertEqual(classify.description_tags("Een mooie Lotus Elise S1 in het blauw."), {"S1"})
        self.assertFalse(classify.series_tags("si tratta di una Elise 1.8"))

    @patch.dict(sources.SOURCES, {"autouncle": autouncle})
    @patch("elise_text.fetch_hint", return_value="S2")
    def test_cache_and_export(self, fetch):
        self.assertFalse(elise_text._allowed("autouncle", "https://example.test/lotus"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, "DB_PATH", os.path.join(tmp, "test.db")):
            server.init_db()
            with closing(server.db()) as con:
                cfg = dict(interval="hour", cars=[dict(id=1, make="Lotus", model="Elise",
                           countries=["FR"], sources=["autouncle"])])
                collect.sync_cars(con, cfg)
                ad = make_listing("autouncle", "1", "https://www.autouncle.fr/fr/d/1", "Lotus Elise S1",
                                  20000, year=2000, image="ignored.jpg")
                server._store(con, 1, "autouncle", [ad], 1)
                elise_text.refresh_hints(con, 1)
                server._store(con, 1, "autouncle", [dict(ad, price=18000)], 2)
                elise_text.refresh_hints(con, 1)
                fetch.assert_called_once_with(ad["url"], "autouncle", {})
                collect.export(con, tmp, cfg)
                with open(os.path.join(tmp, "state.json")) as f:
                    row = json.load(f)["listings"]["1"][0]
                self.assertEqual(row["series"], "S2")
                self.assertNotIn("photo_checked", row)
                server._store(con, 1, "autouncle", [dict(ad, title="Lotus Elise")], 3)
                fetch.side_effect = OSError("listing unavailable")
                elise_text.refresh_hints(con, 1)
                row = dict(con.execute("SELECT * FROM listings").fetchone())
                self.assertIsNone(classify.classify("Lotus", "Elise", row)["series"])
