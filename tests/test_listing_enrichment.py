import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import collect
import elise_text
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
