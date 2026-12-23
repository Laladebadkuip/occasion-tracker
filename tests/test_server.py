"""End-to-end API test with a fake source (no network)."""
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
_tmp = tempfile.mkdtemp()
os.environ["OT_DB"] = os.path.join(_tmp, "test.db")

import server  # noqa: E402
import sources  # noqa: E402
from sources.base import SearchResult, make_listing, FetchError  # noqa: E402

PRICES = {"a": 30000, "b": 35000, "c": 20000}
CALLS = []


def fake_search(car, countries, max_pages):
    CALLS.append(list(countries))
    out = [make_listing("fake", k, f"https://example.test/{k}", "Lotus Elise", p, year=2010, mileage=40000,
                        country=countries[0], currency="GBP" if k == "c" else "EUR") for k, p in PRICES.items()]
    return SearchResult(out, len(out), True)


def broken_search(car, countries, max_pages):
    raise FetchError("Broken site blocked the request (HTTP 403).")


fake = types.SimpleNamespace(KEY="fake", NAME="Fake", COUNTRIES=["NL", "BE", "GB"], KIND="marketplace",
                             NOTES="test", search=fake_search)
broken = types.SimpleNamespace(KEY="broken", NAME="Broken", COUNTRIES=["NL"], KIND="classic", NOTES="test",
                               search=broken_search)
sources.SOURCES.clear()
sources.SOURCES.update({"fake": fake, "broken": broken})


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server(0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def call(self, path, method="GET", body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def wait_idle(self):
        time.sleep(0.2)
        for _ in range(100):
            if not self.call("state")["refreshing"]:
                return
            time.sleep(0.05)

    def test_flow(self):
        cid = self.call("cars", "POST", {"make": "Lotus", "model": "Elise", "countries": ["NL"]})["id"]
        self.wait_idle()
        listings = self.call(f"cars/{cid}/listings")["listings"]
        self.assertEqual(len(listings), 3)
        c = [x for x in listings if x["id"] == "fake:c"][0]
        self.assertEqual(c["currency"], "GBP")
        self.assertEqual(c["price_eur"], round(20000 * 1.17))

        st = [x for x in self.call("state")["cars"] if x["id"] == cid][0]
        self.assertFalse(st["has_error"])  # one site blocked, the other fine: not alarming
        broken_status = [s for s in st["source_status"] if s["key"] == "broken"][0]
        self.assertIn("403", broken_status["error"])
        self.assertEqual(broken_status["state"], "blocked")
        self.assertLessEqual(len(broken_status["message"]), 60)
        fake_status = [s for s in st["source_status"] if s["key"] == "fake"][0]
        self.assertEqual(fake_status["state"], "ok")
        self.assertEqual(st["status_summary"], {"ok": 1, "empty": 0, "blocked": 1, "broken": 0})
        self.assertEqual(st["active"], 3)

        # price drop -> 2 history points, snapshot exists
        PRICES["a"] = 28000
        self.call("refresh", "POST", {"car_id": cid, "full": True})
        self.wait_idle()
        hist = self.call(f"cars/{cid}/listings/{urllib.request.quote('fake:a', safe='')}/history")["prices"]
        self.assertEqual([p["price"] for p in hist], [30000, 28000])
        snaps = self.call(f"cars/{cid}/history")["snapshots"]
        self.assertGreaterEqual(len(snaps), 2)
        self.assertEqual(snaps[-1]["min"], 23400)

        def previous():
            return next(r for r in self.call(f"cars/{cid}/listings")["listings"] if r["id"] == "fake:a")["previous_price"]

        self.assertEqual(previous(), 30000)
        PRICES["a"] = 29000  # rises from 28k, still below the initial price
        self.call("refresh", "POST", {"car_id": cid, "full": True})
        self.wait_idle()
        self.assertEqual(previous(), 28000)
        PRICES["a"] = 28000

        # listing removed from site -> marked sold after a full successful scan
        del PRICES["b"]
        self.call("refresh", "POST", {"car_id": cid, "full": True})
        self.wait_idle()
        self.assertEqual(len(self.call(f"cars/{cid}/listings")["listings"]), 2)
        self.assertEqual(len(self.call(f"cars/{cid}/listings?show=all")["listings"]), 3)
        PRICES["b"] = 35000

        # Every supported country is collected. Legacy view edits never rescan.
        self.assertIn(["NL", "BE", "GB"], CALLS)
        CALLS.clear()
        body = {"make": "Lotus", "model": "Elise", "countries": ["NL"], "sources": ["broken"],
                "filters": {"price_to": 30000}}
        self.assertFalse(self.call(f"cars/{cid}", "PUT", body)["refreshing"])
        self.assertEqual(CALLS, [])
        self.call("refresh", "POST", {"car_id": cid, "full": True})
        self.wait_idle()
        self.assertIn(["NL", "BE", "GB"], CALLS)
        prices = sorted(x["price"] for x in self.call(f"cars/{cid}/listings")["listings"])
        self.assertEqual(prices, [20000, 28000, 35000])

        # delete
        self.call(f"cars/{cid}", "DELETE")
        self.assertFalse([x for x in self.call("state")["cars"] if x["id"] == cid])

    def test_static(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as r:
            self.assertIn(b"Occasion Tracker", r.read())


if __name__ == "__main__":
    unittest.main()


class StoreTest(unittest.TestCase):
    def test_scan_without_details_keeps_them(self):
        server.init_db()
        con = server.db()
        self.addCleanup(con.close)

        def store(now, title="Lotus Elise", url="https://example.test/a", **fields):
            server._store(con, 999, "fake", [dict(make_listing("fake", "a", url, title, 100), **fields)], now)
            return tuple(con.execute("SELECT mileage, year, fuel, gear FROM listings WHERE car_id=999").fetchone())

        found = (74030, 2004, "Petrol", "Manual")
        self.assertEqual(store(1, mileage=74030, year=2004, fuel="Petrol", gear="Manual"), found)
        con.execute("UPDATE listings SET series_hint='S2' WHERE car_id=999")
        self.assertEqual(store(2), found)
        self.assertEqual(store(3, mileage=74000, mileage_from_title=True), found)  # a rounded title figure
        self.assertEqual(con.execute("SELECT series_hint FROM listings WHERE car_id=999").fetchone()[0], "S2")  # unchanged
        self.assertEqual(store(4, mileage=75000)[0], 75000)
        self.assertEqual(store(5, title="Lotus Elise S2"), (None, None, "", ""))


class StatusTest(unittest.TestCase):
    def test_source_state(self):
        ss = server.source_state
        self.assertEqual(ss(False, {})[0], "off")
        self.assertEqual(ss(True, {"last_run": 1, "last_error": None, "count": 0})[0], "empty")
        self.assertEqual(ss(True, {"last_run": 1, "last_error": None, "count": 4})[0], "ok")
        self.assertEqual(ss(True, {"last_run": 1, "last_error": "x", "state": "broken"})[0], "broken")
        self.assertEqual(ss(True, {"last_run": 1, "last_error": "Blocked by X (HTTP 403)"})[0], "blocked")
        self.assertEqual(ss(True, {"last_run": 1, "last_error": "X returned HTTP 404"})[0], "broken")

    def test_classify(self):
        from sources.base import BlockedError, LayoutError, classify_error
        self.assertEqual(classify_error(BlockedError("x")), "blocked")
        self.assertEqual(classify_error(LayoutError("HTTP 403")), "broken")
        self.assertEqual(classify_error(FetchError("Site showed a bot check")), "blocked")

    def test_default_sources(self):
        saved = dict(sources.SOURCES)
        try:
            sources.SOURCES["off"] = types.SimpleNamespace(KEY="off", NAME="Off", COUNTRIES=["NL"], DEFAULT_ON=False,
                                                           search=fake_search)
            self.assertNotIn("off", sources.default_keys())
            self.assertIn("fake", sources.default_keys())
            self.assertEqual(server.clean_car({"make": "Lotus"})["sources"], json.dumps(list(sources.SOURCES)))
            d = [x for x in sources.describe() if x["key"] == "off"][0]
            self.assertFalse(d["default_on"])
        finally:
            sources.SOURCES.clear()
            sources.SOURCES.update(saved)
