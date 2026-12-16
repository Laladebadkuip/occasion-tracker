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
        self.assertTrue(st["has_error"])
        broken_status = [s for s in st["source_status"] if s["key"] == "broken"][0]
        self.assertIn("403", broken_status["error"])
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

        # listing removed from site -> marked sold after a full successful scan
        del PRICES["b"]
        self.call("refresh", "POST", {"car_id": cid, "full": True})
        self.wait_idle()
        self.assertEqual(len(self.call(f"cars/{cid}/listings")["listings"]), 2)
        self.assertEqual(len(self.call(f"cars/{cid}/listings?show=all")["listings"]), 3)
        PRICES["b"] = 35000

        # country toggle: broaden to BE + GB; fake source gets both
        car = [x for x in self.call("state")["cars"] if x["id"] == cid][0]
        CALLS.clear()
        body = {k: car[k] for k in ("make", "model", "label", "sources", "filters")}
        body["countries"] = ["NL", "BE", "GB"]
        self.assertTrue(self.call(f"cars/{cid}", "PUT", body)["refreshing"])
        self.wait_idle()
        self.assertIn(["NL", "BE", "GB"], CALLS)
        self.assertEqual(len(self.call(f"cars/{cid}/listings")["listings"]), 3)

        # filters: price_to excludes the 35000 one
        body["filters"] = {"price_to": 30000}
        self.call(f"cars/{cid}", "PUT", body)
        self.wait_idle()
        prices = sorted(x["price"] for x in self.call(f"cars/{cid}/listings")["listings"])
        self.assertEqual(prices, [20000, 28000])

        # delete
        self.call(f"cars/{cid}", "DELETE")
        self.assertFalse([x for x in self.call("state")["cars"] if x["id"] == cid])

    def test_static(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as r:
            self.assertIn(b"Occasion Tracker", r.read())


if __name__ == "__main__":
    unittest.main()
