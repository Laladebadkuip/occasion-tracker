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
                fetch.assert_called_once_with(ad["url"], "autouncle")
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
