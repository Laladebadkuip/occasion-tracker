from contextlib import closing
import os
import tempfile
import unittest
from unittest.mock import patch

import collect
import server
import sources
from sources import allonwhite, hofmanns


class SourceExpansionTest(unittest.TestCase):
    @patch.dict(sources.SOURCES, {"allonwhite": allonwhite, "hofmanns": hofmanns})
    def test_expanding_watchlist_preserves_active_ads(self):
        car = dict(id=1, make="Lotus", model="Elise", countries=["GB"], sources=["allonwhite"])
        cfg = {"cars": [car]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, "DB_PATH", os.path.join(tmp, "test.db")):
            server.init_db()
            with closing(server.db()) as con:
                collect.sync_cars(con, cfg)
                con.execute("INSERT INTO listings(car_id,id,source) VALUES(1,'example','allonwhite')")
                car["sources"].append("hofmanns")
                self.assertEqual(collect.sync_cars(con, cfg), ([], False))
                self.assertEqual(con.execute("SELECT active FROM listings").fetchone()[0], 1)
                car["filters"] = {"price_to": 10000}
                collect.sync_cars(con, cfg)
                self.assertEqual(con.execute("SELECT active FROM listings").fetchone()[0], 1)
                car["model"] = "Exige"
                self.assertEqual(collect.sync_cars(con, cfg), ([1], False))
                self.assertEqual(con.execute("SELECT active FROM listings").fetchone()[0], 0)
