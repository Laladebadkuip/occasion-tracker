import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import collect
import server
import sources
import supplement
from sources import autouncle, mobilede, lotusforsale, carandclassic
from sources.base import BlockedError, SearchResult, make_listing


class SupplementTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.car = dict(id=10, make="Lotus", model="Elise", countries=["DE"],
                        sources=["mobilede", "autouncle", "lotusforsale"], filters={})
        self.at = int(time.time()) - 3600
        self.item = make_listing("autouncle", "de-12", "https://www.autouncle.de/de/d/12-car",
                                 "Lotus Elise", 30000, country="DE", year=1999)
        self.item["publisher"] = "mobilede"
        self.entry = dict(at=self.at, countries=["DE"], items=[self.item])

    def read(self):
        (self.root / supplement.FILE).write_text(json.dumps({"10": {"mobilede": self.entry}}))
        return supplement.read(self.root, self.car, time.time())

    def test_require_matching_card_and_provider(self):
        ld = {"@type": "ItemList", "itemListElement": [{"item": {
            "@id": self.item["url"], "name": "Lotus Elise", "offers": {"price": 30000}}}]}
        html = ('<script type="application/ld+json">' + json.dumps(ld) + '</script>'
                '<article><h3><a data-testid="listing-item--details" href="/de/d/12-car">Elise</a></h3>'
                '<a href="/de/das_wiedersehen/mobile/12/373" title="Elise bei mobile.de ansehen"></a></article>')
        def publisher(page):
            return autouncle.parse_page(page, "DE")[0][0].get("publisher")
        self.assertEqual(publisher(html), "mobilede")
        self.assertIsNone(publisher(html.replace("/mobile/12/", "/mobile/13/")))
        self.assertIsNone(publisher(html.replace("mobile.de", "example.com")))

    def test_stale_future_wrong_host_country_and_filters(self):
        self.assertEqual(self.read()["mobilede"][1], [self.item])
        self.car["filters"] = {"price_to": 20000}
        self.assertEqual(self.read()["mobilede"][1], [])
        for at in (0, self.at + 9999):
            with patch.dict(self.entry, at=at):
                self.assertEqual(self.read(), {})
        with patch.dict(self.item, url="https://www.autouncle.de.example.org"):
            self.assertEqual(self.read(), {})
        with patch.dict(self.item, publisher="other"):
            self.assertEqual(self.read(), {})
        self.car["countries"] = ["NL"]
        self.assertEqual(self.read(), {})

    @patch.object(supplement, "MODULES", (lotusforsale,))
    def test_uk_always_checked_and_failed_source_preserves_timestamp(self):
        self.car["sources"] = ["lotusforsale"]
        config = {"cars": [self.car]}
        with patch.object(lotusforsale, "search", return_value=SearchResult([])) as get:
            self.car["sources"] = []
            feed = supplement.build(config, {})
            self.assertEqual(feed["10"]["lotusforsale"]["countries"], ["GB"])
            get.side_effect = BlockedError("Unavailable")
            self.assertEqual(supplement.build(config, feed), feed)

    @patch.object(supplement, "MODULES", (mobilede,))
    def test_github_reads_checked_out_data_and_preserves_failed_results(self):
        import contextlib
        config = {"cars": [self.car]}
        path = self.root / "data"
        path.mkdir()
        (path / "config.json").write_text(json.dumps(config))
        with (contextlib.chdir(self.root),
              patch.dict(supplement.os.environ, GITHUB_STEP_SUMMARY="summary.md"),
              patch.object(supplement.subprocess, "check_output", side_effect=AssertionError),
              patch.object(autouncle, "search", return_value=SearchResult([self.item])) as get):
            supplement.main(["--github"])
            observation = supplement.read(path, self.car, time.time())["mobilede"]
            self.assertEqual(observation[1:], ([self.item], "GitHub"))
            get.side_effect = BlockedError("Unavailable")
            supplement.main(["--github"])
            self.assertEqual(supplement.read(path, self.car, time.time())["mobilede"], observation)
            summary = Path("summary.md").read_text(encoding="utf-8")
            self.assertIn("Checked 1 listing", summary)
            self.assertIn("no fresh data (BlockedError)", summary)
            self.car["sources"] = []
            (path / "config.json").write_text(json.dumps(config))
            supplement.main(["--github"])
            self.assertEqual(supplement.read(path, self.car, time.time())["mobilede"], observation)

    @patch.object(supplement, "MODULES", (mobilede,))
    def test_exige_is_searched_and_one_car_failing_keeps_the_other(self):
        exige = dict(self.car, id=11, model="Exige")
        config = {"cars": [self.car, exige]}
        with patch.object(autouncle, "search",
                          side_effect=[SearchResult([self.item]), SearchResult([], 0, True)]) as get:
            feed = supplement.build(config, {})
        self.assertEqual([c.args[0]["model"] for c in get.call_args_list], ["Elise", "Exige"])
        self.assertEqual((len(feed["10"]["mobilede"]["items"]), feed["11"]["mobilede"]["items"]), (1, []))
        with patch.object(autouncle, "search", side_effect=[SearchResult([self.item]), IndexError]):
            self.assertEqual(supplement.build(config, {}).keys(), {"10"})
        # An Elise search without attribution, or a partial Exige one, is no observation.
        with patch.object(autouncle, "search", return_value=SearchResult([])):
            self.assertEqual(supplement.build(config, {}), {})
        # A car edited from Elise to Exige must not inherit the Elise rows.
        self.car["model"] = "Exige"
        with patch.object(autouncle, "search", side_effect=BlockedError("Unavailable")):
            self.assertEqual(supplement.build({"cars": [self.car]}, feed), {})
        self.assertEqual(self.read(), {})

    def test_github_respects_interval_unless_forced(self):
        import contextlib
        path = self.root / "data"
        path.mkdir()
        noon = time.gmtime(12 * 3600)
        for interval, force, runs in (("manual", "false", False), ("manual", "", False), ("day", "false", False),
                                      ("hour", "false", True), ("manual", "true", True), ("day", "true", True)):
            (path / "config.json").write_text(json.dumps({"interval": interval, "cars": []}))
            with (self.subTest(interval=interval, force=force), contextlib.chdir(self.root),
                  patch.dict(supplement.os.environ, FORCE=force),
                  patch.object(supplement.time, "gmtime", return_value=noon),
                  patch.object(supplement, "build", return_value={}) as build):
                supplement.main(["--github"])
                self.assertEqual(build.called, runs)

    def test_cloud_refresh_after_country_change(self):
        self.car["sources"] = ["carandclassic"]
        cached = make_listing("carandclassic", "C11", "https://www.carandclassic.com/car/C11",
                              "Lotus Elise", 30000, country="DE")
        entry = dict(self.entry, items=[cached], via="GitHub")
        (self.root / supplement.FILE).write_text(json.dumps({"10": {"carandclassic": entry}}))
        with (patch.dict(sources.SOURCES, carandclassic=carandclassic),
              patch.object(server, "DB_PATH", str(self.root / "tracker.db")),
              patch.object(server.elise_text, "refresh_hints"),
              patch.object(carandclassic, "search", side_effect=[BlockedError("blocked"), SearchResult([], 0, True)])):
            server.init_db()
            con = server.db()
            self.addCleanup(con.close)
            collect.sync_cars(con, {"cars": [self.car]})
            server._store(con, 10, "carandclassic", [dict(cached, price=29000)], self.at + 60)
            con.execute("INSERT INTO car_sources(car_id,source,last_run) VALUES(10,'carandclassic',?)",
                        (self.at + 60,))
            self.car["countries"].append("GB")
            collect.sync_cars(con, {"cars": [self.car]})
            self.car["countries"].remove("GB")
            collect.sync_cars(con, {"cars": [self.car]})
            def row():
                return tuple(con.execute("SELECT active, price, last_seen FROM listings").fetchone())
            self.car["filters"] = {"price_from": 29500}
            server.refresh_car(con, self.car, full=False)
            self.assertEqual(row(), (1, 29000, self.at + 60))
            self.car["filters"] = {}
            server.refresh_car(con, self.car, full=True)
            self.assertEqual(row(), (1, 29000, self.at + 60))
            self.assertEqual(con.execute("SELECT last_run FROM car_sources").fetchone()[0], self.at + 60)
            server.refresh_car(con, self.car, full=True)
            server.refresh_car(con, self.car, full=False)
            self.assertEqual(row(), (0, 29000, self.at + 60))
            self.assertEqual(con.execute("SELECT count(*) FROM prices").fetchone()[0], 1)

    def test_repeated_import_preserves_exact_id_and_newer_price(self):
        self.read()
        live = dict(self.item, price=29000)
        with (patch.dict(sources.SOURCES, mobilede=mobilede, autouncle=autouncle, lotusforsale=lotusforsale),
              patch.object(server, "DB_PATH", str(self.root / "tracker.db")),
              patch.object(server.elise_text, "refresh_hints"),
              patch.object(mobilede, "search", side_effect=BlockedError("blocked")),
              patch.object(autouncle, "search", side_effect=[SearchResult([]), SearchResult([live]), SearchResult([])])):
            server.init_db()
            con = server.db()
            self.addCleanup(con.close)
            collect.sync_cars(con, {"cars": [self.car]})
            for _ in range(3):
                server.refresh_car(con, self.car, full=True)
            rows = con.execute("SELECT id,source,price FROM listings").fetchall()
            self.assertEqual([tuple(r) for r in rows], [("autouncle:de-12", "mobilede", 29000)])
            self.assertEqual([r[0] for r in con.execute("SELECT price FROM prices ORDER BY ts")], [30000, 29000])
            self.assertEqual(con.execute("SELECT via FROM car_sources WHERE source='mobilede'").fetchone()[0],
                             "AutoUncle")
